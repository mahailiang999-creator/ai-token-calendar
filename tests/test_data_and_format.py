import unittest
from datetime import date, datetime, timedelta, timezone

from config import CONFIG_FILE, DEFAULT_THEME, RESOURCE_DIR, THEMES, WidgetConfig
from data_collector import (
    DataCollector,
    _extract_agy_quotas_from_json,
    _extract_agy_quotas_from_text,
)
from formatters import (
    build_calendar_weeks,
    compute_heat_level,
    format_countdown_cn,
    format_reset_time_cn,
    format_tokens_cn,
)


class TestFormattersAndCollector(unittest.TestCase):
    def test_format_tokens_cn(self) -> None:
        self.assertEqual(format_tokens_cn(0), "0")
        self.assertEqual(format_tokens_cn(9876), "9,876")
        self.assertEqual(format_tokens_cn(8_110_769), "811.1 万")
        self.assertEqual(format_tokens_cn(983_377_123), "9.83 亿")
        self.assertEqual(format_tokens_cn(50_000_000, prefer_yi=True), "0.50 亿")

    def test_format_countdown_cn(self) -> None:
        now = datetime(2026, 12, 25, 2, 0, 0, tzinfo=timezone.utc).timestamp()
        self.assertEqual(format_countdown_cn(now + 2 * 3600 + 15 * 60, now_ts=now), "2时15分")
        self.assertEqual(format_countdown_cn(now + 3 * 86400 + 600, now_ts=now), "3天后")
        self.assertEqual(format_countdown_cn(now + 45 * 60, now_ts=now), "45分")
        self.assertEqual(format_countdown_cn("2h 15m"), "2时15分")
        self.assertEqual(format_countdown_cn("4d 2h"), "4天后")

    def test_calendar_weeks_no_overlap(self) -> None:
        weeks, labels = build_calendar_weeks(date(2026, 12, 25))
        self.assertGreaterEqual(len(weeks), 52)
        self.assertLessEqual(len(weeks), 54)
        # 首月若与次月间隔 < 3 列不应重叠
        if len(labels) >= 2:
            self.assertGreaterEqual(labels[1][0] - labels[0][0], 3)

    def test_heat_level(self) -> None:
        self.assertEqual(compute_heat_level(0, 100), 0)
        self.assertEqual(compute_heat_level(5, 100), 1)
        self.assertEqual(compute_heat_level(25, 100), 2)
        self.assertEqual(compute_heat_level(50, 100), 3)
        self.assertEqual(compute_heat_level(90, 100), 4)

    def test_format_reset_time_cn(self) -> None:
        tz = timezone(timedelta(hours=8))
        # 2026-12-25 是周五
        now_dt = datetime(2026, 12, 25, 11, 48, 0, tzinfo=tz)
        # 当天
        t_today = datetime(2026, 12, 25, 14, 22, 0, tzinfo=tz).timestamp()
        self.assertEqual(format_reset_time_cn(t_today, now_dt=now_dt), "14:22 重置")
        # 本周周日
        t_sun = datetime(2026, 12, 27, 17, 34, 0, tzinfo=tz).timestamp()
        self.assertEqual(format_reset_time_cn(t_sun, now_dt=now_dt), "周日 17:34 重置")
        # 下周三
        t_next_wed = datetime(2026, 12, 30, 16, 22, 0, tzinfo=tz).timestamp()
        self.assertEqual(format_reset_time_cn(t_next_wed, now_dt=now_dt), "下周三 16:22 重置")
        # 更远
        t_far = datetime(2027, 1, 8, 9, 5, 0, tzinfo=tz).timestamp()
        self.assertEqual(format_reset_time_cn(t_far, now_dt=now_dt), "01/08 09:05 重置")

    def test_agy_json_parser(self) -> None:
        sample = {
            "quotas": [
                {
                    "modelGroup": "Gemini",
                    "limits": [
                        {"window": "5-hour", "remainingPercent": 78, "resetIn": "2h 15m"},
                        {"window": "weekly", "remainingPercent": 62, "resetIn": "3d"},
                    ],
                },
                {
                    "modelGroup": "Claude and GPT",
                    "limits": [
                        {"window": "5-hour", "remainingPercent": 92, "resetIn": "4h 5m"},
                        {"window": "weekly", "remainingPercent": 85, "resetIn": "4d"},
                    ],
                },
            ]
        }
        parsed = _extract_agy_quotas_from_json(sample)
        self.assertEqual(parsed["gem_5h"][0], 78)
        self.assertIn("重置", parsed["gem_5h"][1])
        self.assertEqual(parsed["gem_wk"][0], 62)
        self.assertIn("重置", parsed["gem_wk"][1])
        self.assertEqual(parsed["cla_5h"][0], 92)
        self.assertEqual(parsed["cla_wk"][0], 85)

    def test_agy_text_parser(self) -> None:
        txt = """
        Gemini models
          5-hour limit: 78% remaining, resets in 2h 15m
          Weekly limit: 62% remaining, resets in 3d
        Claude models
          5-hour limit: 92% remaining, resets in 4h 5m
          Weekly limit: 85% remaining, resets in 4d
        """
        parsed = _extract_agy_quotas_from_text(txt)
        self.assertEqual(parsed["gem_5h"][0], 78)
        self.assertEqual(parsed["cla_wk"][0], 85)

    def test_real_local_collect(self) -> None:
        collector = DataCollector()
        snap = collector.collect(include_agy_cli=False)
        self.assertIsInstance(snap.daily, dict)
        self.assertIn("gpt_5h", snap.quotas)
        self.assertIn("gem_5h", snap.quotas)
        self.assertIn("cla_5h", snap.quotas)

    def test_themes_registry_and_default(self) -> None:
        self.assertEqual(DEFAULT_THEME, "light_iris")
        self.assertEqual(WidgetConfig().theme, "light_iris")
        self.assertIn("light_iris", THEMES)

        light_themes = [k for k, v in THEMES.items() if not v["is_dark"]]
        dark_themes = [k for k, v in THEMES.items() if v["is_dark"]]
        self.assertGreaterEqual(len(light_themes), 8)
        self.assertGreaterEqual(len(dark_themes), 6)

        required_keys = {
            "name",
            "is_dark",
            "card_bg_rgba",
            "card_border_rgba",
            "text_primary",
            "text_secondary",
            "text_muted",
            "divider_rgba",
            "tab_border_rgba",
            "tab_hover_rgba",
            "empty_cell_rgba",
            "ring_track_rgba",
            "hover_border",
            "ring_colors",
            "model_heat_scales",
            "model_tab_bg",
            "all_scale",
            "all_tab_bg",
        }
        for key, theme in THEMES.items():
            self.assertTrue(required_keys.issubset(theme.keys()), f"主题 {key} 缺少字段")
            self.assertEqual(len(theme["all_scale"]), 4, f"主题 {key} 热力阶梯应为 4 级")
            self.assertEqual(len(theme["card_bg_rgba"]), 4, f"主题 {key} 背景色应为 RGBA")

    def test_release_paths_and_assets(self) -> None:
        self.assertEqual(CONFIG_FILE.name, "config.json")
        self.assertEqual(CONFIG_FILE.parent.name, "AITokenCalendar")
        self.assertTrue((RESOURCE_DIR / "assets" / "app_icon.ico").is_file())
        self.assertTrue((RESOURCE_DIR / "assets" / "app_icon.png").is_file())
        self.assertEqual(WidgetConfig().opacity, 100)
        self.assertFalse(WidgetConfig().click_through)

    def test_auto_omission_transparent_passthrough_and_click_through(self) -> None:
        from unittest.mock import patch
        from PySide6.QtWidgets import QApplication
        from data_collector import DashboardSnapshot, DayUsage
        from tray_manager import TrayManager
        from widget_ui import TokenCalendarWidget

        app = QApplication.instance() or QApplication([])

        # 1. 自动省略未安装平台验证
        cfg = WidgetConfig(theme="light_iris", locked=True, active_tab="gpt")
        w = TokenCalendarWidget(cfg)

        snap_ag_only = DashboardSnapshot(
            daily={"2026-12-25": DayUsage(gem=1000, cla=500, gpt=0)},
            has_antigravity=True,
            has_codex=False,
        )
        w.update_snapshot(snap_ag_only)
        self.assertEqual(w._visible_ring_keys(), ["gem_5h", "gem_wk", "cla_5h", "cla_wk"])
        self.assertEqual([t[0] for t in w._visible_tabs()], ["all", "gem", "cla"])
        self.assertEqual(w._effective_active_tab(), "all")
        tip_ag = w._build_day_tooltip_html("2026-12-25")
        self.assertIn("Gemini", tip_ag)
        self.assertNotIn("ChatGPT", tip_ag)

        snap_cx_only = DashboardSnapshot(
            daily={"2026-12-25": DayUsage(gem=0, cla=0, gpt=2000)},
            has_antigravity=False,
            has_codex=True,
        )
        w.update_snapshot(snap_cx_only)
        self.assertEqual(w._visible_ring_keys(), ["gpt_5h", "gpt_wk"])
        self.assertEqual([t[0] for t in w._visible_tabs()], ["gpt"])
        self.assertEqual(w._effective_active_tab(), "gpt")
        tip_cx = w._build_day_tooltip_html("2026-12-25")
        self.assertIn("ChatGPT", tip_cx)
        self.assertNotIn("Gemini", tip_cx)

        snap_none = DashboardSnapshot(has_antigravity=False, has_codex=False)
        w.update_snapshot(snap_none)
        self.assertEqual(w._visible_ring_keys(), [])
        self.assertFalse(w.grab().isNull())

        # 2. 锁定态空白区透明穿透像素验证（亮色与暗色）
        w.update_snapshot(snap_ag_only)
        w.set_theme("light_iris")
        w.set_locked(True)
        self.assertEqual(w.grab().toImage().pixelColor(0, 0).alpha(), 0)
        w.set_locked(False)
        self.assertEqual(w.grab().toImage().pixelColor(0, 0).alpha(), 1)

        w.set_theme("dark_starlight")
        w.set_locked(True)
        self.assertEqual(w.grab().toImage().pixelColor(0, 0).alpha(), 0)
        w.set_locked(False)
        self.assertEqual(w.grab().toImage().pixelColor(0, 0).alpha(), 1)

        # 3. 整窗鼠标穿透 + 悬停保活 + 托盘动态取消穿透项验证（mock save_config 避免改写用户配置）
        with patch("tray_manager.save_config"):
            tray = TrayManager(
                cfg=cfg,
                on_show_front=lambda: None,
                on_refresh=lambda: None,
                on_topmost_toggled=w.set_always_on_top,
                on_size_changed=w.set_size_preset,
                on_theme_changed=w.set_theme,
                on_opacity_changed=w.set_opacity,
                on_lock_toggled=w.set_locked,
                on_click_through_toggled=w.set_click_through,
                on_reset_pos=w.reset_to_top_right,
                on_quit=lambda: None,
            )
            visible_tray_off = [
                a.text()
                for a in tray.tray_menu.actions()
                if a.isVisible() and not a.isSeparator()
            ]
            self.assertEqual(visible_tray_off, ["退出运行"])
            self.assertFalse(w._hover_poll_timer.isActive())

            tray._toggle_click_through(True)
            visible_tray_on = [
                a.text()
                for a in tray.tray_menu.actions()
                if a.isVisible() and not a.isSeparator()
            ]
            self.assertEqual(visible_tray_on, ["取消整窗鼠标穿透", "退出运行"])
            self.assertTrue(w._hover_poll_timer.isActive())

            tray._toggle_click_through(False)
            self.assertFalse(w._hover_poll_timer.isActive())
            visible_tray_restored = [
                a.text()
                for a in tray.tray_menu.actions()
                if a.isVisible() and not a.isSeparator()
            ]
            self.assertEqual(visible_tray_restored, ["退出运行"])


if __name__ == "__main__":
    unittest.main()
