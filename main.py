from __future__ import annotations

import ctypes
import sys
import tempfile
from pathlib import Path
from typing import Any
from PySide6.QtCore import QObject, Qt, QThread, QTimer, Signal
from PySide6.QtWidgets import QApplication

from config import IS_WINDOWS, load_config, save_config
from data_collector import DashboardSnapshot, DataCollector
from tray_manager import TrayManager, load_app_icon
from widget_ui import TokenCalendarWidget


class LocalRefreshWorker(QThread):
    """独立轻量线程：每 5 秒增量扫描 Antigravity 与 Codex 本地日志（毫秒级，不阻塞网络）。"""

    finished_snapshot = Signal(object)

    def __init__(self, collector: DataCollector, force_sqlite: bool = False) -> None:
        super().__init__()
        self.collector = collector
        self.force_sqlite = force_sqlite

    def run(self) -> None:
        snap = self.collector.collect(include_agy_cli=False, force_sqlite=self.force_sqlite)
        self.finished_snapshot.emit(snap)


class AgyQuotaWorker(QThread):
    """独立网络线程：静默拉取 `agy usage --json`（带自动重试），完成后立即推送最新快照。"""

    finished_result = Signal(object, bool)

    def __init__(self, collector: DataCollector) -> None:
        super().__init__()
        self.collector = collector

    def run(self) -> None:
        ok = self.collector.refresh_agy_quotas()
        snap = self.collector.collect(include_agy_cli=False)
        self.finished_result.emit(snap, ok)


class WidgetController(QObject):
    def __init__(self, app: QApplication) -> None:
        super().__init__()
        self.app = app
        self.cfg = load_config()
        self.collector = DataCollector()
        self.widget = TokenCalendarWidget(self.cfg)

        self._local_worker: LocalRefreshWorker | None = None
        self._agy_worker: AgyQuotaWorker | None = None
        self._pending_agy_refresh: bool = False
        self._pending_manual = False
        self._retry_needed = False
        self._shutting_down: bool = False

        self.widget.tab_changed.connect(self._on_tab_changed)
        self.widget.position_changed.connect(self._on_position_changed)

        self.tray = TrayManager(
            cfg=self.cfg,
            on_show_front=self._show_widget_briefly,
            on_refresh=self._manual_refresh_all,
            on_topmost_toggled=self.widget.set_always_on_top,
            on_size_changed=self.widget.set_size_preset,
            on_theme_changed=self.widget.set_theme,
            on_opacity_changed=self.widget.set_opacity,
            on_lock_toggled=self._on_lock_toggled,
            on_click_through_toggled=self.widget.set_click_through,
            on_reset_pos=self.widget.reset_to_top_right,
            on_quit=self._quit,
            parent=self,
        )
        self.widget.context_menu_requested.connect(self.tray.popup_at)

        # 1. 本地增量刷新定时器（默认每 5 秒：Token 日历 + Codex 额度实时更新）
        self._local_timer = QTimer(self)
        self._local_timer.setInterval(max(3, self.cfg.local_refresh_sec) * 1000)
        self._local_timer.timeout.connect(self.trigger_local_refresh)
        self._local_timer.start()

        # 2. Antigravity 官方 CLI 额度保底刷新定时器（默认每 45 秒）
        self._quota_timer = QTimer(self)
        self._quota_timer.setInterval(max(20, self.cfg.quota_refresh_sec) * 1000)
        self._quota_timer.timeout.connect(self.trigger_agy_refresh)
        self._quota_timer.start()

        # 3. 事件防抖定时器：检测到 Antigravity 新对话消耗后 2 秒立刻拉取最新额度
        self._agy_debounce = QTimer(self)
        self._agy_debounce.setSingleShot(True)
        self._agy_debounce.setInterval(2000)
        self._agy_debounce.timeout.connect(self.trigger_agy_refresh)

        # 4. 网络波动快速重试定时器（15 秒后重试）
        self._agy_retry_timer = QTimer(self)
        self._agy_retry_timer.setSingleShot(True)
        self._agy_retry_timer.setInterval(15000)
        self._agy_retry_timer.timeout.connect(self.trigger_agy_refresh)

        # 仅延迟标题提示，托盘和悬浮详情始终反映实际同步状态。
        self._notice_timer = QTimer(self)
        self._notice_timer.setSingleShot(True)
        self._notice_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._notice_timer.setInterval(10_000)
        self._notice_timer.timeout.connect(self._show_sync_notice)

        self.widget.show()
        # 启动后双线齐发：本地数据秒出，同时异步拉取 agy 额度
        self.trigger_local_refresh()
        self.trigger_agy_refresh()

    def _manual_refresh_all(self) -> None:
        self.trigger_local_refresh(force_sqlite=True)
        self.trigger_agy_refresh(manual=True)

    def trigger_local_refresh(self, force_sqlite: bool = False) -> None:
        if self._shutting_down or self._local_worker is not None:
            return
        worker = LocalRefreshWorker(self.collector, force_sqlite=force_sqlite)
        worker.finished_snapshot.connect(self._on_local_snapshot)
        worker.finished.connect(lambda w=worker: self._on_local_finished(w))
        self._local_worker = worker
        worker.start()

    def _show_sync_notice(self) -> None:
        self._notice_timer.stop()
        self.widget.set_sync_notice("正在重新同步…" if self._retry_needed else "正在同步额度…")

    def trigger_agy_refresh(self, *, manual: bool = False) -> None:
        if self._shutting_down:
            return
        if self._agy_worker is not None:
            # 不丢弃请求：标记待补跑，等当前请求完成后立刻再拉一次最新额度
            self._pending_agy_refresh = True
            if manual:
                self._pending_manual = True
                self._show_sync_notice()
            return
        self._pending_agy_refresh = False
        self.widget.set_syncing(True)
        self.tray.set_syncing(True)
        if manual or self._retry_needed:
            self._show_sync_notice()
        else:
            self.widget.set_sync_notice("")
            self._notice_timer.start()
        worker = AgyQuotaWorker(self.collector)
        worker.finished_result.connect(self._on_agy_result)
        worker.finished.connect(lambda w=worker: self._on_agy_finished(w))
        self._agy_worker = worker
        worker.start()

    def _on_local_snapshot(self, snap: DashboardSnapshot) -> None:
        self.widget.update_snapshot(snap)
        # 检测到 Antigravity 新对话消耗或刚过重置时间点，2 秒防抖后自动刷新 4 环
        if snap.ag_activity_changed and not self._agy_debounce.isActive():
            self._agy_debounce.start()

    def _on_local_finished(self, worker: LocalRefreshWorker) -> None:
        if self._local_worker is worker:
            self._local_worker = None
        worker.deleteLater()

    def _on_agy_result(self, snap: DashboardSnapshot, ok: bool) -> None:
        self.widget.update_snapshot(snap)
        # 首次失败由采集器静默重试，两次均失败后才提示下一轮重试。
        self._retry_needed = not ok and snap.agy_needs_retry
        if self._retry_needed:
            self._agy_retry_timer.start()
        else:
            self._agy_retry_timer.stop()

    def _on_agy_finished(self, worker: AgyQuotaWorker) -> None:
        self._notice_timer.stop()
        if self._agy_worker is worker:
            self._agy_worker = None
        worker.deleteLater()
        if not self._shutting_down and self._pending_agy_refresh:
            manual = self._pending_manual
            self._pending_manual = False
            self.trigger_agy_refresh(manual=manual)
        else:
            self.widget.set_sync_notice("")
            self.widget.set_syncing(False)
            self.tray.set_syncing(False)

    def _show_widget_briefly(self) -> None:
        self.widget.flash_to_front()

    def _on_tab_changed(self, tab_id: str) -> None:
        self.cfg.active_tab = tab_id
        save_config(self.cfg)

    def _on_position_changed(self, x: int, y: int) -> None:
        self.cfg.x, self.cfg.y = x, y
        save_config(self.cfg)

    def _on_lock_toggled(self, locked: bool) -> None:
        self.cfg.locked = locked
        self.widget.set_locked(locked)
        save_config(self.cfg)

    def _quit(self) -> None:
        if self._shutting_down:
            return
        self._shutting_down = True
        self._local_timer.stop()
        self._quota_timer.stop()
        self._agy_debounce.stop()
        self._notice_timer.stop()
        self._agy_retry_timer.stop()
        save_config(self.cfg)
        self.tray.tray.hide()
        self.widget.close()
        self.collector.abort()
        for worker in (self._local_worker, self._agy_worker):
            if worker is not None and worker.isRunning():
                worker.wait(1500)
        self.app.quit()


def acquire_single_instance_lock() -> Any:
    """跨平台单实例保护（Windows 使用命名 Mutex，macOS/Linux 使用 fcntl 文件锁）。"""
    if IS_WINDOWS:
        mutex_name = "Global\\AITokenCalendarWidget_SingleInstance"
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.CreateMutexW(None, False, mutex_name)
        last_err = kernel32.GetLastError()
        if last_err == 183:  # ERROR_ALREADY_EXISTS
            return None
        return handle

    try:
        import fcntl

        lock_path = Path(tempfile.gettempdir()) / "ai_token_calendar_widget.lock"
        lock_fp = open(lock_path, "w", encoding="utf-8")
        fcntl.flock(lock_fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return lock_fp
    except OSError:
        return None
    except Exception:
        return True


def main() -> int:
    instance_lock = acquire_single_instance_lock()
    if instance_lock is None:
        return 0

    if IS_WINDOWS:
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "AITokenCalendar.DesktopWidget"
            )
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("AI Token 日历小组件")
    app.setWindowIcon(load_app_icon())

    controller = WidgetController(app)
    app._controller = controller  # type: ignore[attr-defined]
    app._instance_lock = instance_lock  # type: ignore[attr-defined]
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
