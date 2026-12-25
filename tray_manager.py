from __future__ import annotations

import plistlib
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Callable, List, Optional

from PySide6.QtCore import QObject, QPoint, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QMenu,
    QSlider,
    QSystemTrayIcon,
    QWidget,
    QWidgetAction,
)

from config import (
    APP_DIR,
    IS_FROZEN,
    IS_MACOS,
    IS_WINDOWS,
    RESOURCE_DIR,
    SIZE_PRESETS,
    THEMES,
    WidgetConfig,
    save_config,
)
from data_collector import find_agy_executable

if IS_WINDOWS:
    import ctypes
    import winreg
else:
    ctypes = None  # type: ignore[assignment]
    winreg = None  # type: ignore[assignment]

_HWND_TOPMOST = -1
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOACTIVATE = 0x0010


def _ensure_menu_topmost(menu: QMenu) -> None:
    """确保右键菜单与二级子菜单始终高于永远置顶的主窗口。"""
    if not IS_WINDOWS or ctypes is None:
        return
    try:
        hwnd = int(menu.winId())
        if hwnd:
            ctypes.windll.user32.SetWindowPos(
                ctypes.c_void_p(hwnd),
                ctypes.c_void_p(_HWND_TOPMOST),
                0,
                0,
                0,
                0,
                _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE,
            )
    except Exception:
        pass

AUTOSTART_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"
AUTOSTART_VALUE_NAME = "AITokenCalendarWidget"
MACOS_LAUNCH_AGENT_LABEL = "com.aitokencalendar.widget"
MACOS_LAUNCH_AGENT_PLIST = (
    Path.home() / "Library" / "LaunchAgents" / f"{MACOS_LAUNCH_AGENT_LABEL}.plist"
)
ICON_ICO_PATH = RESOURCE_DIR / "assets" / "app_icon.ico"
ICON_PNG_PATH = RESOURCE_DIR / "assets" / "app_icon.png"


def _get_macos_program_arguments() -> List[str]:
    if IS_FROZEN:
        return [str(Path(sys.executable).resolve())]
    return [str(Path(sys.executable).resolve()), str((APP_DIR / "main.py").resolve())]


def is_autostart_enabled() -> bool:
    if IS_WINDOWS and winreg is not None:
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_READ
            ) as key:
                val, _ = winreg.QueryValueEx(key, AUTOSTART_VALUE_NAME)
                return bool(val)
        except OSError:
            return False
    if IS_MACOS:
        return MACOS_LAUNCH_AGENT_PLIST.is_file()
    return False


def get_autostart_command() -> str:
    if IS_WINDOWS:
        if IS_FROZEN:
            return f'"{Path(sys.executable).resolve()}"'
        vbs_path = APP_DIR / "启动小组件.vbs"
        venv_pythonw = APP_DIR / ".venv" / "Scripts" / "pythonw.exe"
        if vbs_path.is_file() and venv_pythonw.is_file():
            return f'wscript.exe "{vbs_path}"'
        exe_path = Path(sys.executable).resolve()
        pythonw = exe_path.with_name("pythonw.exe")
        runner = pythonw if pythonw.is_file() else exe_path
        main_py = (APP_DIR / "main.py").resolve()
        return f'"{runner}" "{main_py}"'
    return " ".join(shlex.quote(arg) for arg in _get_macos_program_arguments())


def set_autostart_enabled(enabled: bool) -> None:
    if IS_WINDOWS and winreg is not None:
        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, AUTOSTART_REG_PATH, 0, winreg.KEY_SET_VALUE
            ) as key:
                if enabled:
                    winreg.SetValueEx(
                        key,
                        AUTOSTART_VALUE_NAME,
                        0,
                        winreg.REG_SZ,
                        get_autostart_command(),
                    )
                else:
                    try:
                        winreg.DeleteValue(key, AUTOSTART_VALUE_NAME)
                    except FileNotFoundError:
                        pass
        except OSError:
            pass
        return

    if IS_MACOS:
        try:
            if enabled:
                MACOS_LAUNCH_AGENT_PLIST.parent.mkdir(parents=True, exist_ok=True)
                payload = {
                    "Label": MACOS_LAUNCH_AGENT_LABEL,
                    "ProgramArguments": _get_macos_program_arguments(),
                    "WorkingDirectory": str(APP_DIR),
                    "RunAtLoad": True,
                    "KeepAlive": False,
                }
                with open(MACOS_LAUNCH_AGENT_PLIST, "wb") as fp:
                    plistlib.dump(payload, fp)
            else:
                if MACOS_LAUNCH_AGENT_PLIST.exists():
                    MACOS_LAUNCH_AGENT_PLIST.unlink()
        except OSError:
            pass


def load_app_icon() -> QIcon:
    """按平台优先加载高清图标（Windows 优先 ICO，macOS 优先 PNG），缺失时使用矢量兜底。"""
    candidates = [ICON_PNG_PATH, ICON_ICO_PATH] if IS_MACOS else [ICON_ICO_PATH, ICON_PNG_PATH]
    for path in candidates:
        if path.is_file():
            icon = QIcon(str(path))
            if not icon.isNull():
                return icon

    pix = QPixmap(64, 64)
    pix.fill(Qt.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.setBrush(QColor("#21143b"))
    p.setPen(QColor("#c4b5fd"))
    p.drawRoundedRect(4, 4, 56, 56, 14, 14)
    p.setPen(Qt.NoPen)
    for x, y, col in [
        (14, 14, "#8b5cf6"),
        (34, 14, "#0ea5e9"),
        (14, 34, "#f97316"),
        (34, 34, "#ec4899"),
    ]:
        p.setBrush(QColor(col))
        p.drawRoundedRect(x, y, 16, 16, 4, 4)
    p.end()
    return QIcon(pix)


class TrayManager(QObject):
    """管理系统托盘图标（右键仅保留退出运行）与小组件右键设置菜单。"""

    def __init__(
        self,
        cfg: WidgetConfig,
        on_show_front: Callable[[], None],
        on_refresh: Callable[[], None],
        on_topmost_toggled: Callable[[bool], None],
        on_size_changed: Callable[[str], None],
        on_theme_changed: Callable[[str], None],
        on_opacity_changed: Callable[[int], None],
        on_lock_toggled: Callable[[bool], None],
        on_click_through_toggled: Callable[[bool], None],
        on_reset_pos: Callable[[], None],
        on_quit: Callable[[], None],
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.cfg = cfg
        self.on_show_front = on_show_front
        self.on_refresh = on_refresh
        self.on_topmost_toggled = on_topmost_toggled
        self.on_size_changed = on_size_changed
        self.on_theme_changed = on_theme_changed
        self.on_opacity_changed = on_opacity_changed
        self.on_lock_toggled = on_lock_toggled
        self.on_click_through_toggled = on_click_through_toggled
        self.on_reset_pos = on_reset_pos
        self.on_quit = on_quit

        self.icon = load_app_icon()
        self.tray = QSystemTrayIcon(self.icon, self)
        self.tray.setToolTip("AI Token 日历小组件（左键显示，右键快捷操作与设置）")
        self._is_syncing: bool = False

        # 小组件右键使用的完整设置菜单（同时作为托盘「更多设置」子菜单复用，解决亮色锁定态或 macOS 菜单栏操作需求）
        self.menu = QMenu("更多设置")
        self.menu.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.menu.aboutToShow.connect(self._sync_menu_states)
        self.menu.aboutToShow.connect(lambda m=self.menu: QTimer.singleShot(0, lambda: _ensure_menu_topmost(m)))

        self._theme_actions: dict[str, QAction] = {}
        self._size_actions: dict[str, QAction] = {}
        self._opacity_menu: Optional[QMenu] = None
        self._opacity_slider: Optional[QSlider] = None
        self._opacity_value_label: Optional[QLabel] = None
        self._act_topmost: Optional[QAction] = None
        self._act_refresh: Optional[QAction] = None
        self._act_lock: Optional[QAction] = None
        self._act_click_through: Optional[QAction] = None
        self._act_auto: Optional[QAction] = None

        self._init_menu_items()

        # 右下角系统托盘（及 macOS 顶部菜单栏）快捷救援菜单
        self.tray_menu = QMenu()
        self.tray_menu.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        self.tray_menu.aboutToShow.connect(self._sync_tray_menu_states)
        self.tray_menu.aboutToShow.connect(
            lambda m=self.tray_menu: QTimer.singleShot(0, lambda: _ensure_menu_topmost(m))
        )

        act_tray_front = QAction("显示小组件", self.tray_menu)
        act_tray_front.triggered.connect(self.on_show_front)
        self.tray_menu.addAction(act_tray_front)

        self._act_tray_refresh = QAction("立即刷新数据与额度", self.tray_menu)
        self._act_tray_refresh.triggered.connect(self.on_refresh)
        self.tray_menu.addAction(self._act_tray_refresh)

        self.tray_menu.addSeparator()

        self._act_tray_disable_ct = QAction("取消整窗鼠标穿透", self.tray_menu)
        self._act_tray_disable_ct.triggered.connect(lambda: self._toggle_click_through(False))
        self.tray_menu.addAction(self._act_tray_disable_ct)

        self._act_tray_unlock = QAction("解锁位置", self.tray_menu)
        self._act_tray_unlock.triggered.connect(lambda: self._toggle_lock(False))
        self.tray_menu.addAction(self._act_tray_unlock)

        act_tray_reset = QAction("重置到右上角默认位置", self.tray_menu)
        act_tray_reset.triggered.connect(self.on_reset_pos)
        self.tray_menu.addAction(act_tray_reset)

        self.tray_menu.addMenu(self.menu)
        self._act_tray_sep = self.tray_menu.addSeparator()

        act_tray_quit = QAction("退出运行", self.tray_menu)
        act_tray_quit.triggered.connect(self.on_quit)
        self.tray_menu.addAction(act_tray_quit)

        self._sync_menu_states()
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _init_menu_items(self) -> None:
        self._act_topmost = QAction("永远置顶展示", self.menu, checkable=True)
        self._act_topmost.toggled.connect(self._toggle_topmost)
        self.menu.addAction(self._act_topmost)

        act_front = QAction("显示小组件", self.menu)
        act_front.triggered.connect(self.on_show_front)
        self.menu.addAction(act_front)

        act_refresh = QAction("立即刷新数据与额度", self.menu)
        act_refresh.triggered.connect(self.on_refresh)
        self.menu.addAction(act_refresh)
        self._act_refresh = act_refresh

        self.menu.addSeparator()

        # 统一「主题」菜单：先列（亮）系，分隔线后列（暗）系
        theme_menu = self.menu.addMenu("主题")
        theme_menu.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        theme_menu.aboutToShow.connect(
            lambda m=theme_menu: QTimer.singleShot(0, lambda: _ensure_menu_topmost(m))
        )
        theme_group = QActionGroup(theme_menu)
        theme_group.setExclusive(True)
        light_keys = [k for k, v in THEMES.items() if not v["is_dark"]]
        dark_keys = [k for k, v in THEMES.items() if v["is_dark"]]

        for key in light_keys:
            act = QAction(str(THEMES[key]["name"]), theme_menu, checkable=True)
            act.triggered.connect(lambda checked, k=key: checked and self._select_theme(k))
            theme_group.addAction(act)
            theme_menu.addAction(act)
            self._theme_actions[key] = act

        theme_menu.addSeparator()

        for key in dark_keys:
            act = QAction(str(THEMES[key]["name"]), theme_menu, checkable=True)
            act.triggered.connect(lambda checked, k=key: checked and self._select_theme(k))
            theme_group.addAction(act)
            theme_menu.addAction(act)
            self._theme_actions[key] = act

        # 组件尺寸三档切换
        size_menu = self.menu.addMenu("组件尺寸")
        size_menu.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        size_menu.aboutToShow.connect(
            lambda m=size_menu: QTimer.singleShot(0, lambda: _ensure_menu_topmost(m))
        )
        size_group = QActionGroup(size_menu)
        size_group.setExclusive(True)
        for key, (label, _, _) in SIZE_PRESETS.items():
            act = QAction(label, size_menu, checkable=True)
            act.triggered.connect(lambda checked, k=key: checked and self._select_size(k))
            size_group.addAction(act)
            size_menu.addAction(act)
            self._size_actions[key] = act

        # 透明度实时滑动条菜单（25% ~ 100%，实时生效 + 一键恢复 100%）
        opacity_menu = self.menu.addMenu(f"透明度（{self.cfg.opacity}%）")
        opacity_menu.setWindowFlag(Qt.WindowStaysOnTopHint, True)
        opacity_menu.aboutToShow.connect(
            lambda m=opacity_menu: QTimer.singleShot(0, lambda: _ensure_menu_topmost(m))
        )
        self._opacity_menu = opacity_menu

        slider_holder = QWidget(opacity_menu)
        slider_layout = QHBoxLayout(slider_holder)
        slider_layout.setContentsMargins(12, 8, 12, 8)
        slider_layout.setSpacing(10)

        slider = QSlider(Qt.Horizontal, slider_holder)
        slider.setRange(25, 100)
        slider.setSingleStep(1)
        slider.setPageStep(5)
        slider.setFixedWidth(148)
        slider.setValue(self.cfg.opacity)
        slider.setStyleSheet(
            """
            QSlider::groove:horizontal {
                height: 5px;
                border-radius: 2px;
                background: rgba(148, 163, 184, 0.35);
            }
            QSlider::sub-page:horizontal {
                height: 5px;
                border-radius: 2px;
                background: #8b5cf6;
            }
            QSlider::handle:horizontal {
                width: 14px;
                height: 14px;
                margin: -5px 0;
                border-radius: 7px;
                background: #f8fafc;
                border: 2px solid #7c3aed;
            }
            QSlider::handle:horizontal:hover {
                background: #ffffff;
                border: 2px solid #a78bfa;
            }
            """
        )

        val_label = QLabel(f"{self.cfg.opacity}%", slider_holder)
        val_label.setFixedWidth(38)
        val_label.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        val_label.setStyleSheet("font-weight: 600; font-family: Consolas, Menlo, monospace;")

        slider.valueChanged.connect(self._on_opacity_slider_changed)
        slider.sliderReleased.connect(self._on_opacity_slider_released)

        slider_layout.addWidget(slider)
        slider_layout.addWidget(val_label)
        self._opacity_slider = slider
        self._opacity_value_label = val_label

        slider_action = QWidgetAction(opacity_menu)
        slider_action.setDefaultWidget(slider_holder)
        opacity_menu.addAction(slider_action)

        opacity_menu.addSeparator()
        act_opacity_reset = QAction("恢复 100%（默认）", opacity_menu)
        act_opacity_reset.triggered.connect(lambda: self._apply_opacity_and_save(100))
        opacity_menu.addAction(act_opacity_reset)

        self._act_lock = QAction("锁定位置（防误拖 · 空白区穿透）", self.menu, checkable=True)
        self._act_lock.toggled.connect(self._toggle_lock)
        self.menu.addAction(self._act_lock)

        self._act_click_through = QAction("整窗鼠标穿透（保留悬停详情）", self.menu, checkable=True)
        self._act_click_through.toggled.connect(self._toggle_click_through)
        self.menu.addAction(self._act_click_through)

        act_reset = QAction("重置到右上角默认位置", self.menu)
        act_reset.triggered.connect(self.on_reset_pos)
        self.menu.addAction(act_reset)

        self.menu.addSeparator()

        act_agy = QAction("配置 / 登录 Antigravity CLI（同步实时额度）", self.menu)
        act_agy.triggered.connect(self._launch_agy_setup)
        self.menu.addAction(act_agy)

        self._act_auto = QAction("开机自动启动", self.menu, checkable=True)
        self._act_auto.toggled.connect(set_autostart_enabled)
        self.menu.addAction(self._act_auto)

        self.menu.addSeparator()

        act_quit = QAction("退出运行", self.menu)
        act_quit.triggered.connect(self.on_quit)
        self.menu.addAction(act_quit)

    def set_syncing(self, syncing: bool) -> None:
        self._is_syncing = bool(syncing)
        label = "正在同步实时额度…" if self._is_syncing else "立即刷新数据与额度"
        if self._act_refresh is not None:
            self._act_refresh.setText(label)
        if hasattr(self, "_act_tray_refresh") and self._act_tray_refresh is not None:
            self._act_tray_refresh.setText(label)

    def _sync_menu_states(self) -> None:
        if self._act_topmost is not None:
            self._act_topmost.blockSignals(True)
            self._act_topmost.setChecked(self.cfg.always_on_top)
            self._act_topmost.blockSignals(False)
        for k, act in self._theme_actions.items():
            act.setChecked(self.cfg.theme == k)
        for k, act in self._size_actions.items():
            act.setChecked(self.cfg.size_preset == k)
        if self._opacity_menu is not None:
            self._opacity_menu.setTitle(f"透明度（{self.cfg.opacity}%）")
        if self._opacity_slider is not None:
            self._opacity_slider.blockSignals(True)
            self._opacity_slider.setValue(self.cfg.opacity)
            self._opacity_slider.blockSignals(False)
        if self._opacity_value_label is not None:
            self._opacity_value_label.setText(f"{self.cfg.opacity}%")
        if self._act_lock is not None:
            self._act_lock.blockSignals(True)
            self._act_lock.setChecked(self.cfg.locked)
            self._act_lock.blockSignals(False)
        if self._act_click_through is not None:
            self._act_click_through.blockSignals(True)
            self._act_click_through.setChecked(self.cfg.click_through)
            self._act_click_through.blockSignals(False)
        if self._act_auto is not None:
            self._act_auto.blockSignals(True)
            self._act_auto.setChecked(is_autostart_enabled())
            self._act_auto.blockSignals(False)
        self._sync_tray_menu_states()

    def _sync_tray_menu_states(self) -> None:
        is_ct = bool(self.cfg.click_through)
        is_locked = bool(self.cfg.locked)
        if hasattr(self, "_act_tray_disable_ct"):
            self._act_tray_disable_ct.setVisible(is_ct)
        if hasattr(self, "_act_tray_unlock"):
            self._act_tray_unlock.setVisible(is_locked)
        if is_ct:
            self.tray.setToolTip("AI Token 日历小组件（当前整窗穿透中，右键可取消穿透或修改设置）")
        elif is_locked:
            self.tray.setToolTip("AI Token 日历小组件（位置已锁定，右键可解锁或打开更多设置）")
        else:
            self.tray.setToolTip("AI Token 日历小组件（左键显示，右键快捷操作与设置）")

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.on_show_front()

    def popup_at(self, global_pos: QPoint) -> None:
        self._sync_menu_states()
        self.menu.exec(global_pos)

    def _toggle_topmost(self, checked: bool) -> None:
        self.cfg.always_on_top = checked
        save_config(self.cfg)
        self.on_topmost_toggled(checked)

    def _select_size(self, key: str) -> None:
        self.on_size_changed(key)
        save_config(self.cfg)

    def _select_theme(self, key: str) -> None:
        self.cfg.theme = key
        save_config(self.cfg)
        self.on_theme_changed(key)

    def _on_opacity_slider_changed(self, value: int) -> None:
        clamped = max(25, min(100, int(value)))
        self.cfg.opacity = clamped
        if self._opacity_value_label is not None:
            self._opacity_value_label.setText(f"{clamped}%")
        if self._opacity_menu is not None:
            self._opacity_menu.setTitle(f"透明度（{clamped}%）")
        self.on_opacity_changed(clamped)
        # 点击滑轨跳转（非拖拽）时也要立即持久化
        if self._opacity_slider is None or not self._opacity_slider.isSliderDown():
            save_config(self.cfg)

    def _on_opacity_slider_released(self) -> None:
        save_config(self.cfg)

    def _apply_opacity_and_save(self, value: int) -> None:
        clamped = max(25, min(100, int(value)))
        if self._opacity_slider is not None:
            self._opacity_slider.setValue(clamped)
        else:
            self._on_opacity_slider_changed(clamped)
        save_config(self.cfg)

    def _toggle_lock(self, checked: bool) -> None:
        self.cfg.locked = checked
        save_config(self.cfg)
        self._sync_menu_states()
        self.on_lock_toggled(checked)

    def _toggle_click_through(self, checked: bool) -> None:
        self.cfg.click_through = bool(checked)
        save_config(self.cfg)
        self._sync_menu_states()
        self.on_click_through_toggled(bool(checked))

    def _launch_agy_setup(self) -> None:
        agy_exe = find_agy_executable()
        if IS_WINDOWS:
            if agy_exe:
                cmd = f'& "{agy_exe}" login; & "{agy_exe}" usage; Read-Host "完成后按回车关闭"'
            else:
                cmd = (
                    "Write-Host '正在安装 Antigravity 官方 CLI (agy)...' -ForegroundColor Cyan; "
                    "irm https://antigravity.google/cli/install.ps1 | iex; "
                    "Write-Host '安装完成后开始登录以同步额度...' -ForegroundColor Green; "
                    "& \"$env:LOCALAPPDATA\\agy\\bin\\agy.exe\" login; "
                    "& \"$env:LOCALAPPDATA\\agy\\bin\\agy.exe\" usage; "
                    "Read-Host '全部完成后按回车关闭，小组件会自动同步额度'"
                )
            subprocess.Popen(
                ["powershell.exe", "-NoExit", "-ExecutionPolicy", "Bypass", "-Command", cmd],
                creationflags=getattr(subprocess, "CREATE_NEW_CONSOLE", 0),
            )
            return

        if IS_MACOS:
            if agy_exe:
                shell_cmd = (
                    f"{shlex.quote(agy_exe)} login && {shlex.quote(agy_exe)} usage; "
                    "echo ''; read -p '完成后按回车关闭...'"
                )
            else:
                shell_cmd = (
                    "echo '正在安装 Antigravity 官方 CLI (agy)...' && "
                    "curl -fsSL https://antigravity.google/cli/install.sh | bash && "
                    "agy login && agy usage; "
                    "echo ''; read -p '全部完成后按回车关闭，小组件会自动同步额度...'"
                )
            escaped = shell_cmd.replace("\\", "\\\\").replace('"', '\\"')
            apple_script = (
                'tell application "Terminal"\n'
                "  activate\n"
                f'  do script "{escaped}"\n'
                "end tell"
            )
            subprocess.Popen(["osascript", "-e", apple_script])
