from __future__ import annotations

import ctypes
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import (
    QCloseEvent,
    QColor,
    QCursor,
    QFont,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
)
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from config import IS_MACOS, IS_WINDOWS, SIZE_PRESETS, TABS, THEMES, WidgetConfig
from data_collector import DashboardSnapshot, QuotaItem
from formatters import build_calendar_weeks, compute_heat_level, format_tokens_cn

# Win32 SetWindowPos / 扩展样式常量（保证 Windows 置顶与整窗鼠标穿透即时可靠生效）
_HWND_TOPMOST = -1
_HWND_NOTOPMOST = -2
_HWND_BOTTOM = 1
_SWP_NOSIZE = 0x0001
_SWP_NOMOVE = 0x0002
_SWP_NOACTIVATE = 0x0010
_SWP_FRAMECHANGED = 0x0020
_SWP_SHOWWINDOW = 0x0040
_GWL_EXSTYLE = -20
_WS_EX_TRANSPARENT = 0x00000020
_WS_EX_LAYERED = 0x00080000
_VK_LBUTTON = 0x01
_VK_RBUTTON = 0x02
_GA_ROOT = 2


class _WinPoint(ctypes.Structure):
    _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]


def clamp_rect_to_screens(
    x: int,
    y: int,
    w: int,
    h: int,
    screen_rects: List[QRect],
    fallback_rect: QRect,
    keep_fully_inside: bool = True,
    min_visible: int = 80,
) -> Tuple[int, int]:
    """将窗口坐标适配到所属屏幕（原生保留副屏位置；仅当拔掉副屏彻底脱屏时自动救回可见屏幕）。"""
    valid_screens = [r for r in screen_rects if r.isValid() and not r.isEmpty()]
    if not valid_screens:
        if fallback_rect.isValid() and not fallback_rect.isEmpty():
            valid_screens = [fallback_rect]
        else:
            return x, y

    target_rect = QRect(x, y, w, h)
    center = QPoint(x + w // 2, y + h // 2)
    chosen: Optional[QRect] = None

    for sr in valid_screens:
        if sr.contains(center):
            chosen = sr
            break

    if chosen is None:
        best_area = 0
        for sr in valid_screens:
            inter = target_rect.intersected(sr)
            if not inter.isEmpty():
                area = inter.width() * inter.height()
                if area > best_area:
                    best_area = area
                    chosen = sr

    if chosen is None:
        fb = fallback_rect if (fallback_rect.isValid() and not fallback_rect.isEmpty()) else valid_screens[0]
        nx = max(fb.left() + 8, min(fb.left() + fb.width() - w - 12, x))
        ny = max(fb.top() + 8, min(fb.top() + fb.height() - h - 12, y))
        return nx, ny

    s_left = chosen.left()
    s_top = chosen.top()
    s_right = s_left + chosen.width()
    s_bottom = s_top + chosen.height()

    if keep_fully_inside:
        nx = max(s_left, min(max(s_left, s_right - w), x))
        ny = max(s_top, min(max(s_top, s_bottom - h), y))
    else:
        vis_x = min(w, max(48, min_visible))
        vis_y = min(h, max(36, min_visible))
        nx = max(s_left - w + vis_x, min(s_right - vis_x, x))
        ny = max(s_top, min(s_bottom - vis_y, y))
    return nx, ny


def _win32_set_z_order(widget: QWidget, hwnd_insert_after: int, show: bool = False) -> None:
    if not IS_WINDOWS:
        return
    try:
        hwnd = int(widget.winId())
        if not hwnd:
            return
        flags = _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE
        if show:
            flags |= _SWP_SHOWWINDOW
        ctypes.windll.user32.SetWindowPos(
            ctypes.c_void_p(hwnd),
            ctypes.c_void_p(hwnd_insert_after),
            0,
            0,
            0,
            0,
            flags,
        )
    except Exception:
        pass


def _win32_set_click_through(widget: QWidget, enabled: bool) -> None:
    """在 Windows 上动态切换 WS_EX_TRANSPARENT，实现无闪烁整窗鼠标点击穿透。"""
    if not IS_WINDOWS:
        return
    try:
        hwnd = int(widget.winId())
        if not hwnd:
            return
        user32 = ctypes.windll.user32
        get_style = getattr(user32, "GetWindowLongPtrW", user32.GetWindowLongW)
        set_style = getattr(user32, "SetWindowLongPtrW", user32.SetWindowLongW)
        get_style.argtypes = [ctypes.c_void_p, ctypes.c_int]
        get_style.restype = ctypes.c_ssize_t
        set_style.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
        set_style.restype = ctypes.c_ssize_t

        ex_style = int(get_style(ctypes.c_void_p(hwnd), _GWL_EXSTYLE))
        if enabled:
            new_style = ex_style | _WS_EX_LAYERED | _WS_EX_TRANSPARENT
        else:
            new_style = ex_style & ~_WS_EX_TRANSPARENT
        if new_style != ex_style:
            set_style(ctypes.c_void_p(hwnd), _GWL_EXSTYLE, new_style)
            user32.SetWindowPos(
                ctypes.c_void_p(hwnd),
                None,
                0,
                0,
                0,
                0,
                _SWP_NOMOVE | _SWP_NOSIZE | _SWP_NOACTIVATE | _SWP_FRAMECHANGED,
            )
    except Exception:
        pass


def _is_mouse_button_down_globally() -> bool:
    if QApplication.mouseButtons() != Qt.NoButton:
        return True
    if IS_WINDOWS:
        try:
            user32 = ctypes.windll.user32
            return bool(
                (user32.GetAsyncKeyState(_VK_LBUTTON) & 0x8000)
                or (user32.GetAsyncKeyState(_VK_RBUTTON) & 0x8000)
            )
        except Exception:
            pass
    return False


class FloatingTooltip(QWidget):
    """独立透明浮层 Tooltip，始终高于置顶主窗口且自动避让屏幕边缘。"""

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.ToolTip
            | Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.WindowTransparentForInput,
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(13, 10, 13, 10)
        self._label = QLabel()
        self._label.setTextFormat(Qt.RichText)
        self._label.setWordWrap(False)
        tooltip_font = (
            "'PingFang SC', 'Hiragino Sans GB', -apple-system"
            if IS_MACOS
            else "'Microsoft YaHei UI', 'Segoe UI'"
        )
        self._label.setStyleSheet(
            f"color: #ede9fe; font-family: {tooltip_font}; font-size: 12px;"
        )
        layout.addWidget(self._label)
        self._bg_color = QColor(24, 18, 40, 246)
        self._border_color = QColor(196, 181, 253, 130)

    def set_theme_accent(self, theme_key: str, accent_hex: str) -> None:
        if theme_key == "light_iris":
            self._bg_color = QColor(24, 18, 40, 246)
            self._border_color = QColor(196, 181, 253, 130)
        else:
            self._bg_color = QColor(18, 20, 28, 244)
            c = QColor(accent_hex)
            c.setAlpha(155)
            self._border_color = c
        if self.isVisible():
            self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        path = QPainterPath()
        path.addRoundedRect(rect, 10, 10)
        p.fillPath(path, self._bg_color)
        p.setPen(QPen(self._border_color, 1.0))
        p.drawPath(path)

    def show_html(self, html: str, global_pos: QPoint) -> None:
        self._label.setText(html)
        self.adjustSize()

        screen = QApplication.screenAt(global_pos) or QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else QRectF(0, 0, 1920, 1080).toRect()

        pad = 16
        x = global_pos.x() + pad
        y = global_pos.y() + pad
        if x + self.width() > geo.right() - 8:
            x = global_pos.x() - self.width() - pad
        if y + self.height() > geo.bottom() - 8:
            y = global_pos.y() - self.height() - pad
        x = max(geo.left() + 8, x)
        y = max(geo.top() + 8, y)

        self.move(x, y)
        if not self.isVisible():
            self.show()
        _win32_set_z_order(self, _HWND_TOPMOST, show=True)


class TokenCalendarWidget(QWidget):
    """桌面悬浮小组件（支持亮色纯透明与暗色半透卡片主题、等比缩放与 Win32 永远置顶）。"""

    tab_changed = Signal(str)
    position_changed = Signal(int, int)
    context_menu_requested = Signal(QPoint)

    def __init__(self, cfg: WidgetConfig) -> None:
        super().__init__()
        self.cfg = cfg
        self.snapshot = DashboardSnapshot()

        self._weeks, self._month_labels = build_calendar_weeks()
        self._cell_rects: List[Tuple[QRectF, str]] = []
        self._tab_rects: Dict[str, QRectF] = {}
        self._ring_rects: List[Tuple[QRectF, str]] = []

        self._hover_date: Optional[str] = None
        self._hover_ring: Optional[str] = None
        self._hover_tab: Optional[str] = None
        self._drag_offset: Optional[QPoint] = None
        self._is_syncing: bool = False
        self._sync_notice = ""

        self._tooltip = FloatingTooltip()
        self._sync_tooltip_theme()

        self._topmost_guard = QTimer(self)
        self._topmost_guard.setInterval(1500)
        self._topmost_guard.timeout.connect(self._enforce_topmost_if_enabled)

        # 整窗点击穿透模式下的轻量悬停追踪定时器（65ms，仅穿透开启时运行）
        self._hover_poll_timer = QTimer(self)
        self._hover_poll_timer.setInterval(65)
        self._hover_poll_timer.timeout.connect(self._poll_hover_when_click_through)

        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setMouseTracking(True)
        self.resize(cfg.width, cfg.height)
        self.set_opacity(cfg.opacity)
        self.set_always_on_top(cfg.always_on_top, initial=True)
        self.set_click_through(cfg.click_through, initial=True)
        self._apply_initial_position()

    def _scale(self) -> float:
        return self.width() / 668.0

    def _theme(self) -> Dict[str, Any]:
        return THEMES.get(self.cfg.theme, THEMES["light_iris"])

    def _sync_tooltip_theme(self) -> None:
        th = self._theme()
        accent = th["all_scale"][2] if th["is_dark"] else th["all_scale"][1]
        self._tooltip.set_theme_accent(self.cfg.theme, accent)

    def set_theme(self, theme_key: str) -> None:
        if theme_key in THEMES:
            self.cfg.theme = theme_key
            self._sync_tooltip_theme()
            self.update()

    def set_opacity(self, percent: int) -> None:
        clamped = max(25, min(100, int(percent)))
        self.cfg.opacity = clamped
        self.setWindowOpacity(clamped / 100.0)

    def set_syncing(self, syncing: bool) -> None:
        flag = bool(syncing)
        if self._is_syncing != flag:
            self._is_syncing = flag
            self.update()

    def set_sync_notice(self, text: str) -> None:
        if self._sync_notice != text:
            self._sync_notice = text
            self.update()

    def set_locked(self, locked: bool) -> None:
        self.cfg.locked = bool(locked)
        if self.cfg.locked:
            self._drag_offset = None
        # 锁定状态切换透明空白区穿透（alpha=0 vs alpha=1），立刻重绘生效
        self.update()

    def set_click_through(self, enabled: bool, initial: bool = False) -> None:
        self.cfg.click_through = bool(enabled)
        if self.cfg.click_through:
            self._drag_offset = None
            self._hover_tab = None

        if IS_WINDOWS:
            _win32_set_click_through(self, self.cfg.click_through)
        else:
            pos_before = self.pos()
            was_visible = self.isVisible()
            self.setWindowFlag(Qt.WindowTransparentForInput, self.cfg.click_through)
            self.setAttribute(Qt.WA_TranslucentBackground, True)
            if was_visible or not initial:
                if not initial:
                    self.move(pos_before)
                self.show()
                if not self.cfg.always_on_top:
                    self.lower()

        if self.cfg.click_through:
            self._hover_poll_timer.start()
        else:
            self._hover_poll_timer.stop()
            self._tooltip.hide()

        self.update()

    def set_always_on_top(self, enabled: bool, initial: bool = False) -> None:
        self.cfg.always_on_top = bool(enabled)
        # macOS 上 Qt.Tool 面板在应用失焦时会自动隐藏，因此 macOS 使用 Qt.Window 保持桌面常驻
        flags = Qt.FramelessWindowHint | (Qt.Window if IS_MACOS else Qt.Tool)
        if self.cfg.always_on_top:
            flags |= Qt.WindowStaysOnTopHint
        else:
            flags |= Qt.WindowStaysOnBottomHint
        if not IS_WINDOWS and self.cfg.click_through:
            flags |= Qt.WindowTransparentForInput

        pos_before = self.pos()
        was_visible = self.isVisible()
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground, True)

        if was_visible or not initial:
            if not initial:
                self.move(pos_before)
            self.show()
            if self.cfg.always_on_top:
                _win32_set_z_order(self, _HWND_TOPMOST, show=True)
                self.raise_()
            else:
                _win32_set_z_order(self, _HWND_NOTOPMOST, show=True)
                _win32_set_z_order(self, _HWND_BOTTOM, show=True)
                if not IS_WINDOWS:
                    self.lower()
            if IS_WINDOWS and self.cfg.click_through:
                _win32_set_click_through(self, True)

        if IS_WINDOWS and self.cfg.always_on_top:
            self._topmost_guard.start()
        else:
            self._topmost_guard.stop()

    def _enforce_topmost_if_enabled(self) -> None:
        if (
            self.cfg.always_on_top
            and self.isVisible()
            and self._drag_offset is None
            and QApplication.activePopupWidget() is None
        ):
            _win32_set_z_order(self, _HWND_TOPMOST, show=False)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if self.cfg.always_on_top:
            _win32_set_z_order(self, _HWND_TOPMOST, show=False)
        else:
            _win32_set_z_order(self, _HWND_NOTOPMOST, show=False)
            _win32_set_z_order(self, _HWND_BOTTOM, show=False)
        if IS_WINDOWS and self.cfg.click_through:
            _win32_set_click_through(self, True)

    def closeEvent(self, event: QCloseEvent) -> None:  # noqa: N802
        self._topmost_guard.stop()
        self._hover_poll_timer.stop()
        self._tooltip.close()
        super().closeEvent(event)

    def _all_available_screen_rects(self) -> Tuple[List[QRect], QRect]:
        screens = QApplication.screens()
        rects = [s.availableGeometry() for s in screens if s is not None]
        primary = QApplication.primaryScreen()
        fb = primary.availableGeometry() if primary else (rects[0] if rects else QRect(0, 0, 1920, 1080))
        return rects, fb

    def ensure_on_visible_screen(self, keep_fully_inside: bool = True) -> None:
        rects, fb = self._all_available_screen_rects()
        nx, ny = clamp_rect_to_screens(
            self.x(),
            self.y(),
            self.width(),
            self.height(),
            rects,
            fb,
            keep_fully_inside=keep_fully_inside,
        )
        if (nx, ny) != (self.x(), self.y()):
            self.move(nx, ny)
            self.cfg.x, self.cfg.y = nx, ny
            self.position_changed.emit(nx, ny)

    def flash_to_front(self) -> None:
        """托盘点击「显示小组件」时：若脱屏先自动救回可见屏，并临时浮到当前窗口上方供查看。"""
        self.ensure_on_visible_screen(keep_fully_inside=True)
        if self.cfg.always_on_top:
            self.show()
            _win32_set_z_order(self, _HWND_TOPMOST, show=True)
            self.raise_()
            return

        # 非永远置顶模式下临时移除置底限制并唤醒到最前，用户点回其他窗口时自然退回后台
        flags = Qt.FramelessWindowHint | (Qt.Window if IS_MACOS else Qt.Tool)
        if not IS_WINDOWS and self.cfg.click_through:
            flags |= Qt.WindowTransparentForInput
        pos_before = self.pos()
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.move(pos_before)
        self.show()
        if IS_WINDOWS:
            _win32_set_z_order(self, _HWND_TOPMOST, show=True)
            if self.cfg.click_through:
                _win32_set_click_through(self, True)
            QTimer.singleShot(120, lambda: _win32_set_z_order(self, _HWND_NOTOPMOST, show=False))
        self.raise_()
        self.activateWindow()

    def set_size_preset(self, preset_key: str) -> None:
        if preset_key not in SIZE_PRESETS:
            return
        _, new_w, new_h = SIZE_PRESETS[preset_key]
        old_right = self.x() + self.width()
        old_y = self.y()

        self.cfg.size_preset = preset_key
        self.cfg.width = new_w
        self.cfg.height = new_h
        self.resize(new_w, new_h)

        rects, fb = self._all_available_screen_rects()
        new_x, new_y = clamp_rect_to_screens(
            old_right - new_w,
            old_y,
            new_w,
            new_h,
            rects,
            fb,
            keep_fully_inside=True,
        )

        self.move(new_x, new_y)
        self.cfg.x, self.cfg.y = new_x, new_y
        self.position_changed.emit(new_x, new_y)
        self.update()

    def _apply_initial_position(self) -> None:
        if self.cfg.x is not None and self.cfg.y is not None:
            rects, fb = self._all_available_screen_rects()
            x, y = clamp_rect_to_screens(
                int(self.cfg.x),
                int(self.cfg.y),
                self.width(),
                self.height(),
                rects,
                fb,
                keep_fully_inside=True,
            )
            self.move(x, y)
            self.cfg.x, self.cfg.y = x, y
        else:
            self.reset_to_top_right()

    def reset_to_top_right(self) -> None:
        screen = QApplication.primaryScreen()
        if not screen:
            self.move(100, 20)
            return
        geo = screen.availableGeometry()
        x = geo.left() + geo.width() - self.width() - 14
        y = geo.top() + 10
        self.move(x, y)
        self.cfg.x, self.cfg.y = x, y
        self.position_changed.emit(x, y)

    def update_snapshot(self, snapshot: DashboardSnapshot) -> None:
        self.snapshot = snapshot
        self._weeks, self._month_labels = build_calendar_weeks()
        self.update()

    def _visible_ring_keys(self) -> List[str]:
        keys: List[str] = []
        if self.snapshot.has_antigravity:
            keys.extend(["gem_5h", "gem_wk", "cla_5h", "cla_wk"])
        if self.snapshot.has_codex:
            keys.extend(["gpt_5h", "gpt_wk"])
        return keys

    def _visible_tabs(self) -> List[Tuple[str, str]]:
        has_ag = self.snapshot.has_antigravity
        has_cx = self.snapshot.has_codex
        if has_ag and has_cx:
            return list(TABS)
        if has_ag:
            return [("all", "全部"), ("gem", "Gemini"), ("cla", "Claude")]
        if has_cx:
            return [("gpt", "ChatGPT")]
        return [("all", "全部")]

    def _effective_active_tab(self) -> str:
        visible_ids = [tid for tid, _ in self._visible_tabs()]
        if self.cfg.active_tab in visible_ids:
            return self.cfg.active_tab
        return visible_ids[0] if visible_ids else "all"

    def _current_heat_colors(self) -> List[QColor]:
        th = self._theme()
        empty = QColor(*th["empty_cell_rgba"])
        tab = self._effective_active_tab()
        if tab == "all":
            scale = th["all_scale"]
        else:
            scale = th["model_heat_scales"][tab]
        return [empty] + [QColor(c) for c in scale]

    def _current_tab_bg(self, tab_id: str) -> QColor:
        th = self._theme()
        if tab_id == "all":
            return QColor(th["all_tab_bg"])
        return QColor(th["model_tab_bg"][tab_id])

    def _make_font(
        self,
        base_size_px: float,
        bold: bool = False,
        mono: bool = False,
    ) -> QFont:
        if IS_MACOS:
            family = "Menlo" if mono else "PingFang SC"
        else:
            family = "Consolas" if mono else "Microsoft YaHei UI"
        font = QFont(family)
        font.setPixelSize(max(10, int(round(base_size_px * self._scale()))))
        font.setWeight(QFont.Bold if bold else QFont.Medium)
        font.setHintingPreference(QFont.PreferNoHinting)
        return font

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        w = float(self.width())
        h = float(self.height())
        sc = self._scale()
        th = self._theme()

        # 背景绘制：
        # - 锁定位置时（无论亮色/暗色），所有透明空白区域严格保持 alpha=0 自动穿透底层点击
        # - 未锁定时，在透明区填充极微弱 alpha=1 以便任意空白处都能轻松抓取拖动
        bg_color = QColor(*th["card_bg_rgba"])
        if th["is_dark"]:
            if not self.cfg.locked:
                p.fillRect(QRectF(0, 0, w, h), QColor(0, 0, 0, 1))
            if bg_color.alpha() > 1 or not self.cfg.locked:
                card_rect = QRectF(1.0, 1.0, w - 2.0, h - 2.0)
                path = QPainterPath()
                path.addRoundedRect(card_rect, 14.0 * sc, 14.0 * sc)
                p.fillPath(path, bg_color)
                if th["card_border_rgba"]:
                    p.setPen(QPen(QColor(*th["card_border_rgba"]), 1.1))
                    p.setBrush(Qt.NoBrush)
                    p.drawPath(path)
        else:
            if not self.cfg.locked:
                p.fillRect(QRectF(0, 0, w, h), bg_color)

        pad_x = (14.0 if th["is_dark"] else 11.0) * sc
        cur_y = (8.0 if th["is_dark"] else 6.0) * sc

        # 1. 顶部 6 环单行平铺
        ring_area_h = 46.0 * sc
        self._paint_quota_rings(p, QRectF(pad_x, cur_y, w - pad_x * 2, ring_area_h))
        cur_y += ring_area_h + 5.0 * sc

        # 2. 虚线分隔
        dash_pen = QPen(QColor(*th["divider_rgba"]), max(1.0, 1.0 * sc), Qt.DashLine)
        p.setPen(dash_pen)
        p.drawLine(QPointF(pad_x, cur_y), QPointF(w - pad_x, cur_y))
        cur_y += 7.0 * sc

        # 3. 标题 + 4 Tab 行
        tab_bar_h = 25.0 * sc
        self._paint_header_and_tabs(p, QRectF(pad_x, cur_y, w - pad_x * 2, tab_bar_h))
        cur_y += tab_bar_h + 5.0 * sc

        # 4. 53 周热力日历图 + 底部累计与图例
        footer_h = 21.0 * sc
        bottom_margin = (8.0 if th["is_dark"] else 5.0) * sc
        heatmap_h = max(78.0, h - cur_y - footer_h - bottom_margin - 6.0 * sc)
        total_sum, active_days, grid_bottom = self._paint_heatmap(
            p, QRectF(pad_x, cur_y, w - pad_x * 2, heatmap_h)
        )
        footer_y = min(h - footer_h - bottom_margin, grid_bottom + 7.0 * sc)

        self._paint_footer(
            p,
            QRectF(pad_x, footer_y, w - pad_x * 2, footer_h),
            total_sum,
            active_days,
        )

    def _paint_quota_rings(self, p: QPainter, area: QRectF) -> None:
        self._ring_rects.clear()
        sc = self._scale()
        th = self._theme()
        ring_colors = th["ring_colors"]
        order = self._visible_ring_keys()
        if not order:
            p.setPen(QColor(th["text_muted"]))
            p.setFont(self._make_font(11.0, bold=False))
            p.drawText(
                area,
                Qt.AlignCenter,
                "未检测到本机 Antigravity 或 Codex 记录（安装使用后自动同步）",
            )
            return

        count = len(order)
        if count <= 2:
            # 仅单平台 2 环时保持舒适间距居中排版，不拉得过散
            col_w = min(area.width() / 2.0, 210.0 * sc)
            start_x = area.left() + (area.width() - col_w * count) / 2.0
        else:
            col_w = area.width() / float(count)
            start_x = area.left()

        ring_d = 30.0 * sc
        stroke_w = 3.6 * sc

        for idx, key in enumerate(order):
            cell = QRectF(start_x + idx * col_w, area.top(), col_w - 2.0 * sc, area.height())
            self._ring_rects.append((cell, key))

            item = self.snapshot.quotas.get(
                key, QuotaItem(key=key, label=key, percent=None, reset_text="--")
            )
            ring_x = cell.left() + 1.0 * sc
            ring_y = cell.top() + (cell.height() - ring_d) / 2.0
            ring_rect = QRectF(ring_x, ring_y, ring_d, ring_d)

            # 底层轨道圆
            track_pen = QPen(QColor(*th["ring_track_rgba"]), stroke_w, Qt.SolidLine, Qt.RoundCap)
            p.setPen(track_pen)
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(ring_rect)

            # 进度弧
            ring_color = QColor(ring_colors[key])
            if item.percent is not None:
                prog_pen = QPen(ring_color, stroke_w, Qt.SolidLine, Qt.RoundCap)
                p.setPen(prog_pen)
                span = -int(round(item.percent / 100.0 * 360 * 16))
                p.drawArc(ring_rect, 90 * 16, span)
            else:
                faded = QColor(ring_color)
                faded.setAlpha(115 if th["is_dark"] else 80)
                p.setPen(QPen(faded, stroke_w, Qt.DotLine, Qt.RoundCap))
                p.drawEllipse(ring_rect)

            # 右侧 3 行文字（第 3 行重置时间点自动适配宽度，确保如「下周三 16:22 重置」绝不截断）
            tx = ring_x + ring_d + 5.0 * sc
            tw = max(40.0 * sc, cell.right() - tx)

            p.setPen(QColor(th["text_secondary"]))
            p.setFont(self._make_font(10.3, bold=True))
            p.drawText(
                QRectF(tx, cell.top() + 0.5 * sc, tw, 14.5 * sc),
                Qt.AlignLeft | Qt.AlignVCenter,
                item.label,
            )

            pct_text = f"{item.percent}%" if item.percent is not None else "--"
            p.setPen(QColor(th["text_primary"]))
            p.setFont(self._make_font(12.0, bold=True, mono=True))
            p.drawText(
                QRectF(tx, cell.top() + 15.0 * sc, tw, 15.5 * sc),
                Qt.AlignLeft | Qt.AlignVCenter,
                pct_text,
            )

            p.setPen(QColor(th["text_muted"]))
            reset_font = self._make_font(9.0, bold=False)
            while True:
                p.setFont(reset_font)
                if p.fontMetrics().horizontalAdvance(item.reset_text) <= tw or reset_font.pixelSize() <= 9:
                    break
                reset_font.setPixelSize(reset_font.pixelSize() - 1)
            p.drawText(
                QRectF(tx, cell.top() + 31.0 * sc, tw + 2.0, 14.5 * sc),
                Qt.AlignLeft | Qt.AlignVCenter,
                item.reset_text,
            )

    def _paint_header_and_tabs(self, p: QPainter, area: QRectF) -> None:
        self._tab_rects.clear()
        sc = self._scale()
        th = self._theme()

        p.setPen(QColor(th["text_secondary"]))
        title_font = self._make_font(11.5, bold=True)
        p.setFont(title_font)
        title_text = "近一年 Token 日历"
        p.drawText(
            QRectF(area.left(), area.top(), 210.0 * sc, area.height()),
            Qt.AlignLeft | Qt.AlignVCenter,
            title_text,
        )
        if self._sync_notice:
            title_w = p.fontMetrics().horizontalAdvance(title_text)
            p.setPen(QColor(th["text_muted"]))
            p.setFont(self._make_font(9.5, bold=False))
            p.drawText(
                QRectF(area.left() + title_w + 6.0 * sc, area.top(), 110.0 * sc, area.height()),
                Qt.AlignLeft | Qt.AlignVCenter,
                f"· {self._sync_notice}",
            )

        p.setFont(self._make_font(11.0, bold=True))
        fm = p.fontMetrics()
        visible_tabs = self._visible_tabs()
        active_tab = self._effective_active_tab()
        tab_widths: List[Tuple[str, str, float]] = []
        total_w = 6.0 * sc
        for tid, label in visible_tabs:
            tw = fm.horizontalAdvance(label) + 18.0 * sc
            tab_widths.append((tid, label, tw))
            total_w += tw + 2.0 * sc
        total_w += 2.0 * sc

        pill_rect = QRectF(
            area.right() - total_w,
            area.top() + 1.0 * sc,
            total_w,
            area.height() - 2.0 * sc,
        )
        p.setPen(QPen(QColor(*th["tab_border_rgba"]), 1.0))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(pill_rect, 6.0 * sc, 6.0 * sc)

        x = pill_rect.left() + 3.0 * sc
        for tid, label, tw in tab_widths:
            r = QRectF(x, pill_rect.top() + 2.5 * sc, tw, pill_rect.height() - 5.0 * sc)
            self._tab_rects[tid] = r
            is_active = active_tab == tid
            is_hover = self._hover_tab == tid

            if is_active:
                p.setPen(Qt.NoPen)
                p.setBrush(self._current_tab_bg(tid))
                p.drawRoundedRect(r, 4.5 * sc, 4.5 * sc)
                p.setPen(QColor("#ffffff"))
            else:
                if is_hover:
                    p.setPen(Qt.NoPen)
                    p.setBrush(QColor(*th["tab_hover_rgba"]))
                    p.drawRoundedRect(r, 4.5 * sc, 4.5 * sc)
                p.setPen(QColor(th["text_secondary"]))

            p.drawText(r, Qt.AlignCenter, label)
            x += tw + 2.0 * sc

    def _visible_day_keys(self) -> List[str]:
        keys: List[str] = []
        for week in self._weeks:
            for dt in week:
                if dt is not None:
                    keys.append(dt.strftime("%Y-%m-%d"))
        return keys

    def _compute_visible_calendar_stats(self) -> Tuple[int, int]:
        tab = self._effective_active_tab()
        daily = self.snapshot.daily
        total_sum = 0
        active_days = 0
        for key in self._visible_day_keys():
            du = daily.get(key)
            if du is not None:
                val = du.value_for_tab(tab)
                if val > 0:
                    total_sum += val
                    active_days += 1
        return total_sum, active_days

    def _paint_heatmap(self, p: QPainter, area: QRectF) -> Tuple[int, int, float]:
        self._cell_rects.clear()
        sc = self._scale()
        th = self._theme()
        tab = self._effective_active_tab()
        daily = self.snapshot.daily

        active_vals: List[int] = []
        total_sum = 0
        for key in self._visible_day_keys():
            du = daily.get(key)
            if du is None:
                continue
            val = du.value_for_tab(tab)
            if val > 0:
                active_vals.append(val)
                total_sum += val
        active_days = len(active_vals)
        if not active_vals:
            scale_ref = 1
        elif len(active_vals) >= 10:
            active_vals.sort()
            # 用 95 分位数做 4 级参考上限，防止个别极端峰值压暗整个半年的热力层次
            scale_ref = max(1, active_vals[int(len(active_vals) * 0.95)])
        else:
            scale_ref = max(active_vals)

        colors = self._current_heat_colors()
        left_pad = 19.0 * sc
        top_pad = 16.0 * sc
        num_weeks = max(1, len(self._weeks))

        avail_w = area.width() - left_pad
        avail_h = area.height() - top_pad
        step = min(avail_w / num_weeks, avail_h / 7.0)
        gap = max(2.0, step * 0.20)
        cell_size = max(5.5, step - gap)

        grid_left = area.left() + left_pad
        grid_top = area.top() + top_pad

        # 月份标签
        m_color = QColor(th["text_secondary"])
        m_color.setAlpha(225)
        p.setPen(m_color)
        p.setFont(self._make_font(10.0, bold=True))
        for wi, label in self._month_labels:
            mx = grid_left + wi * step
            p.drawText(
                QRectF(mx, area.top(), 36.0 * sc, top_pad - 2.0 * sc),
                Qt.AlignLeft | Qt.AlignVCenter,
                label,
            )

        # 左侧星期标签
        d_color = QColor(th["text_muted"] if th["is_dark"] else th["text_secondary"])
        d_color.setAlpha(210)
        p.setPen(d_color)
        p.setFont(self._make_font(10.0, bold=True))
        for row, d_label in [(1, "一"), (3, "三"), (5, "五")]:
            ry = grid_top + row * step
            p.drawText(
                QRectF(area.left(), ry - 1.0, left_pad - 3.0 * sc, cell_size + 2.0),
                Qt.AlignLeft | Qt.AlignVCenter,
                d_label,
            )

        radius = max(2.2, cell_size * 0.24)
        hover_draw: Optional[Tuple[QRectF, QColor]] = None
        for wi, week in enumerate(self._weeks):
            for dow, dt in enumerate(week):
                if dt is None:
                    continue
                key = dt.strftime("%Y-%m-%d")
                du = daily.get(key)
                val = du.value_for_tab(tab) if du else 0
                lvl = compute_heat_level(val, scale_ref)

                x = grid_left + wi * step
                y = grid_top + dow * step
                rect = QRectF(x, y, cell_size, cell_size)
                self._cell_rects.append((rect, key))

                if key == self._hover_date:
                    hover_draw = (rect, colors[lvl])
                else:
                    p.setPen(Qt.NoPen)
                    p.setBrush(colors[lvl])
                    p.drawRoundedRect(rect, radius, radius)

        if hover_draw:
            hrect, hcolor = hover_draw
            grow = 1.6 * sc
            big = hrect.adjusted(-grow, -grow, grow, grow)
            p.setPen(QPen(QColor(th["hover_border"]), 1.3 * sc))
            p.setBrush(hcolor)
            p.drawRoundedRect(big, radius * 1.15, radius * 1.15)

        grid_bottom = grid_top + 6 * step + cell_size
        return total_sum, active_days, grid_bottom

    def _paint_footer(
        self,
        p: QPainter,
        area: QRectF,
        total_sum: int,
        active_days: int,
    ) -> None:
        sc = self._scale()
        th = self._theme()
        total_txt = format_tokens_cn(total_sum, prefer_yi=True)
        p.setPen(QColor(th["text_secondary"]))
        p.setFont(self._make_font(11.0, bold=True))
        p.drawText(
            QRectF(area.left(), area.top(), area.width() * 0.65, area.height()),
            Qt.AlignLeft | Qt.AlignVCenter,
            f"累计 {total_txt} · 活跃 {active_days} 天",
        )

        colors = self._current_heat_colors()
        box = 9.5 * sc
        gap = 3.2 * sc
        p.setFont(self._make_font(10.5, bold=False))
        fm = p.fontMetrics()
        w_duo = fm.horizontalAdvance("多")
        w_shao = fm.horizontalAdvance("少")

        rx = area.right() - w_duo
        p.drawText(QRectF(rx, area.top(), w_duo, area.height()), Qt.AlignCenter, "多")
        rx -= 5.0 * sc
        for col in reversed(colors):
            rx -= box
            by = area.top() + (area.height() - box) / 2.0
            p.setPen(Qt.NoPen)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(rx, by, box, box), 2.2 * sc, 2.2 * sc)
            rx -= gap
        rx -= w_shao + 2.0 * sc
        p.setPen(QColor(th["text_muted"] if th["is_dark"] else th["text_secondary"]))
        p.drawText(QRectF(rx, area.top(), w_shao, area.height()), Qt.AlignCenter, "少")

    def _build_day_tooltip_html(self, day_key: str) -> str:
        du = self.snapshot.daily.get(day_key)
        tab = self._effective_active_tab()
        tab_names = {"gem": "Gemini", "cla": "Claude", "gpt": "ChatGPT"}
        tab_colors = {"gem": "#7dd3fc", "cla": "#fdba74", "gpt": "#f9a8d4"}

        if tab in tab_names:
            m_name = tab_names[tab]
            m_color = tab_colors[tab]
            val = du.value_for_tab(tab) if du else 0
            if not du or val <= 0:
                extra_total = (
                    f"<div style='color:#94a3b8;margin-top:2px;'>全平台合计：{format_tokens_cn(du.total)}</div>"
                    if (du and du.total > 0)
                    else ""
                )
                return (
                    f"<div style='font-weight:700;color:#ddd6fe;margin-bottom:3px;'>{day_key}</div>"
                    f"<div style='color:#d4c8e8;'>当日无 {m_name} Token 消耗</div>"
                    f"{extra_total}"
                )

            md = du.model_details.get(tab)
            detail_parts: List[str] = []
            if md and (md.input_tokens + md.cache_tokens + md.output_tokens) > 0:
                detail_parts.append(
                    f"<div style='color:#ede9fe;'>输入：{format_tokens_cn(md.input_tokens)} · 输出：{format_tokens_cn(md.output_tokens)}</div>"
                )
                detail_parts.append(
                    f"<div style='color:#ede9fe;'>缓存读取：{format_tokens_cn(md.cache_tokens)}</div>"
                )
            if tab == "gpt" and du.archived_threads > 0:
                arch_tok = du.archived_tokens or max(
                    0, val - ((md.input_tokens + md.cache_tokens + md.output_tokens) if md else 0)
                )
                if arch_tok > 0:
                    detail_parts.append(
                        f"<div style='color:#cbd5e1;'>历史归档：{format_tokens_cn(arch_tok)}（明细日志已清理）</div>"
                    )

            footer_parts: List[str] = []
            if md and md.calls > 0:
                footer_parts.append(f"模型调用：{md.calls} 次")
            if tab == "gpt" and du.archived_threads > 0:
                footer_parts.append(f"归档会话：{du.archived_threads} 个")
            if du.total > val:
                footer_parts.append(f"全平台合计：{format_tokens_cn(du.total)}")
            footer_line = (
                f"<div style='color:#d4c8e8;margin-top:3px;'>{' · '.join(footer_parts)}</div>"
                if footer_parts
                else ""
            )
            return (
                f"<div style='font-weight:700;color:#ddd6fe;margin-bottom:4px;'>{day_key}</div>"
                f"<div style='color:{m_color};font-weight:700;'>{m_name}：{format_tokens_cn(val)} ({val:,})</div>"
                f"{''.join(detail_parts)}"
                f"{footer_line}"
            )

        if not du or du.total <= 0:
            return (
                f"<div style='font-weight:700;color:#ddd6fe;margin-bottom:3px;'>{day_key}</div>"
                f"<div style='color:#d4c8e8;'>当日无 Token 消耗</div>"
            )
        has_detail = (du.input_tokens + du.cache_tokens + du.output_tokens) > 0
        detail_blocks: List[str] = []
        if has_detail:
            detail_blocks.append(
                f"<div style='color:#ede9fe;'>输入：{format_tokens_cn(du.input_tokens)} · 输出：{format_tokens_cn(du.output_tokens)}</div>"
                f"<div style='color:#ede9fe;'>缓存读取：{format_tokens_cn(du.cache_tokens)}</div>"
            )
        if du.archived_threads > 0:
            arch_tok = du.archived_tokens or max(
                0, du.total - (du.input_tokens + du.cache_tokens + du.output_tokens)
            )
            if has_detail and arch_tok > 0:
                detail_blocks.append(
                    f"<div style='color:#cbd5e1;'>历史归档：{format_tokens_cn(arch_tok)}（无输入/输出拆分）</div>"
                )
            elif not has_detail:
                detail_blocks.append(
                    "<div style='color:#cbd5e1;'>历史归档汇总（明细日志已由 Codex 清理）</div>"
                )

        footer_parts = []
        if du.calls > 0:
            footer_parts.append(f"模型调用：{du.calls} 次")
        if du.archived_threads > 0:
            footer_parts.append(f"归档会话：{du.archived_threads} 个")
        footer_line = (
            f"<div style='color:#d4c8e8;margin-top:3px;'>{' · '.join(footer_parts)}</div>"
            if footer_parts
            else ""
        )

        model_lines: List[str] = []
        if self.snapshot.has_antigravity or du.gem > 0 or du.cla > 0:
            model_lines.append(
                f"<div><span style='color:#7dd3fc;'>Gemini：</span>{format_tokens_cn(du.gem)}</div>"
            )
            model_lines.append(
                f"<div><span style='color:#fdba74;'>Claude：</span>{format_tokens_cn(du.cla)}</div>"
            )
        if self.snapshot.has_codex or du.gpt > 0:
            model_lines.append(
                f"<div><span style='color:#f9a8d4;'>ChatGPT：</span>{format_tokens_cn(du.gpt)}</div>"
            )
        models_block = (
            "<hr style='border:none;border-top:1px solid rgba(196,181,253,0.28);margin:4px 0;'/>"
            + "".join(model_lines)
            if model_lines
            else ""
        )

        return (
            f"<div style='font-weight:700;color:#ddd6fe;margin-bottom:4px;'>{day_key}</div>"
            f"<div style='color:#c4b5fd;font-weight:700;'>总计：{format_tokens_cn(du.total)} ({du.total:,})</div>"
            f"{''.join(detail_blocks)}"
            f"{models_block}"
            f"{footer_line}"
        )

    def _build_ring_tooltip_html(self, ring_key: str) -> str:
        item = self.snapshot.quotas.get(ring_key)
        if not item:
            return ""
        extra = ""
        if item.percent is None and ring_key.startswith(("gem_", "cla_")):
            extra = "<div style='color:#fde68a;margin-top:3px;'>提示：右键小组件或托盘可一键安装/登录 agy CLI 启用实时额度</div>"
        sync_line = (
            "正在后台同步最新额度…"
            if self._is_syncing
            else f"上次刷新：{self.snapshot.updated_at or '--'}"
        )
        return (
            f"<div style='font-weight:700;color:#ddd6fe;margin-bottom:3px;'>{item.label}（{item.source}）</div>"
            f"<div>{item.detail or item.reset_text}</div>"
            f"{extra}"
            f"<div style='color:#c4b5fd;margin-top:3px;'>{sync_line}</div>"
        )

    def _update_hover_at(
        self,
        pos: QPointF,
        global_pos: QPoint,
        allow_tab_hover: bool = True,
    ) -> None:
        hit_tab = None
        if allow_tab_hover:
            for tid, rect in self._tab_rects.items():
                if rect.contains(pos):
                    hit_tab = tid
                    break

        hit_date = None
        if not hit_tab:
            for rect, day_key in self._cell_rects:
                if rect.adjusted(-1.5, -1.5, 1.5, 1.5).contains(pos):
                    hit_date = day_key
                    break

        hit_ring = None
        if not hit_tab and not hit_date:
            for rect, rkey in self._ring_rects:
                if rect.contains(pos):
                    hit_ring = rkey
                    break

        need_repaint = (hit_tab != self._hover_tab) or (hit_date != self._hover_date)
        self._hover_tab = hit_tab
        self._hover_date = hit_date
        self._hover_ring = hit_ring

        if allow_tab_hover:
            if hit_tab or hit_date:
                self.setCursor(Qt.PointingHandCursor)
            elif not self.cfg.locked:
                self.setCursor(Qt.OpenHandCursor)
            else:
                self.setCursor(Qt.ArrowCursor)

        if hit_date:
            self._tooltip.show_html(self._build_day_tooltip_html(hit_date), global_pos)
        elif hit_ring:
            self._tooltip.show_html(self._build_ring_tooltip_html(hit_ring), global_pos)
        else:
            self._tooltip.hide()

        if need_repaint:
            self.update()

    def _clear_hover(self) -> None:
        need_repaint = (
            self._hover_date is not None
            or self._hover_ring is not None
            or self._hover_tab is not None
        )
        self._hover_date = None
        self._hover_ring = None
        self._hover_tab = None
        self._tooltip.hide()
        if need_repaint:
            self.update()

    def _is_occluded_at(self, global_pos: QPoint) -> bool:
        """在非置顶 + 整窗穿透模式下检测鼠标所在位置是否已被其他应用窗口遮挡，杜绝隔窗弹出幽灵 Tooltip。"""
        if self.cfg.always_on_top:
            return False
        if not IS_WINDOWS:
            return False
        try:
            user32 = ctypes.windll.user32
            hwnd = user32.WindowFromPoint(_WinPoint(int(global_pos.x()), int(global_pos.y())))
            if not hwnd:
                return False
            self_hwnd = int(self.winId())
            tip_hwnd = int(self._tooltip.winId()) if self._tooltip.isVisible() else 0
            root_hwnd = user32.GetAncestor(ctypes.c_void_p(hwnd), _GA_ROOT) or hwnd
            if int(hwnd) in (self_hwnd, tip_hwnd) or int(root_hwnd) in (self_hwnd, tip_hwnd):
                return False
            buf = ctypes.create_unicode_buffer(64)
            user32.GetClassNameW(ctypes.c_void_p(root_hwnd), buf, 64)
            # 仅当鼠标直接悬停在桌面壁纸/图标层（Progman / WorkerW）之上时才认为置底小组件可见
            return buf.value not in ("Progman", "WorkerW")
        except Exception:
            return False

    def _poll_hover_when_click_through(self) -> None:
        if not self.cfg.click_through or not self.isVisible():
            return
        if _is_mouse_button_down_globally() or QApplication.activePopupWidget() is not None:
            self._clear_hover()
            return
        global_pos = QCursor.pos()
        local_pt = self.mapFromGlobal(global_pos)
        if not self.rect().contains(local_pt) or self._is_occluded_at(global_pos):
            self._clear_hover()
            return
        self._update_hover_at(QPointF(local_pt), global_pos, allow_tab_hover=False)

    def mouseMoveEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        pos = event.position()

        if self._drag_offset is not None and not self.cfg.locked:
            global_pt = event.globalPosition().toPoint()
            self.move(global_pt - self._drag_offset)
            return

        self._update_hover_at(pos, QCursor.pos(), allow_tab_hover=True)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._clear_hover()

    def mousePressEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.RightButton:
            self._tooltip.hide()
            self.context_menu_requested.emit(event.globalPosition().toPoint())
            return

        if event.button() == Qt.LeftButton:
            pos = event.position()
            for tid, rect in self._tab_rects.items():
                if rect.contains(pos):
                    if self.cfg.active_tab != tid:
                        self.cfg.active_tab = tid
                        self.tab_changed.emit(tid)
                        self.update()
                    return

            if not self.cfg.locked:
                self._tooltip.hide()
                self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
                self.setCursor(Qt.ClosedHandCursor)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton and self._drag_offset is not None:
            self._drag_offset = None
            self.setCursor(Qt.OpenHandCursor if not self.cfg.locked else Qt.ArrowCursor)
            rects, fb = self._all_available_screen_rects()
            nx, ny = clamp_rect_to_screens(
                self.x(),
                self.y(),
                self.width(),
                self.height(),
                rects,
                fb,
                keep_fully_inside=False,
                min_visible=72,
            )
            if (nx, ny) != (self.x(), self.y()):
                self.move(nx, ny)
            pos = self.pos()
            self.cfg.x, self.cfg.y = pos.x(), pos.y()
            self.position_changed.emit(pos.x(), pos.y())
            if self.cfg.always_on_top:
                _win32_set_z_order(self, _HWND_TOPMOST, show=False)
