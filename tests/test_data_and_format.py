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
        self.assertEqual(format_countdown_cn(now + 3 * 86400 + 600, now_ts=now), "3天")
        self.assertEqual(
            format_countdown_cn(now + 2 * 86400 + 16 * 3600 + 1800, now_ts=now),
            "2天16时",
        )
        self.assertEqual(format_countdown_cn(now + 45 * 60, now_ts=now), "45分")
        self.assertEqual(format_countdown_cn(now + 20, now_ts=now), "即将重置")
        self.assertEqual(format_countdown_cn("2h 15m"), "2时15分")
        self.assertEqual(format_countdown_cn("4d 2h"), "4天2时")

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

    def test_heat_scales_get_darker_with_usage(self) -> None:
        from PySide6.QtGui import QColor

        for key, theme in THEMES.items():
            scales = {"all": theme["all_scale"], **theme["model_heat_scales"]}
            for tab, scale in scales.items():
                with self.subTest(theme=key, tab=tab):
                    self.assertEqual(len(scale), 4)
                    levels = [QColor(color).lightness() for color in scale]
                    for low, high in zip(levels, levels[1:]):
                        self.assertGreater(low, high)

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
            self.assertIn("退出运行", visible_tray_off)
            self.assertIn("重置到右上角默认位置", visible_tray_off)
            self.assertNotIn("取消整窗鼠标穿透", visible_tray_off)
            self.assertNotIn("解锁位置", visible_tray_off)
            self.assertFalse(w._hover_poll_timer.isActive())

            tray._toggle_lock(True)
            visible_tray_locked = [
                a.text()
                for a in tray.tray_menu.actions()
                if a.isVisible() and not a.isSeparator()
            ]
            self.assertIn("解锁位置", visible_tray_locked)
            tray._toggle_lock(False)

            tray._toggle_click_through(True)
            visible_tray_on = [
                a.text()
                for a in tray.tray_menu.actions()
                if a.isVisible() and not a.isSeparator()
            ]
            self.assertIn("取消整窗鼠标穿透", visible_tray_on)
            self.assertIn("退出运行", visible_tray_on)
            self.assertTrue(w._hover_poll_timer.isActive())

            tray._toggle_click_through(False)
            self.assertFalse(w._hover_poll_timer.isActive())
            visible_tray_restored = [
                a.text()
                for a in tray.tray_menu.actions()
                if a.isVisible() and not a.isSeparator()
            ]
            self.assertNotIn("取消整窗鼠标穿透", visible_tray_restored)
            self.assertIn("退出运行", visible_tray_restored)

    def test_percent_vs_fraction_and_id_300_no_hijack(self) -> None:
        sample = {
            "groups": [
                {
                    "name": "Gemini Models",
                    "buckets": [
                        {"id": "gem-5h", "window": "5h", "remainingPercent": 1, "resetIn": "30m"},
                        {
                            "id": "bucket-3001",
                            "window": "weekly",
                            "usedPercent": 1,
                            "resetIn": "2d 16h",
                        },
                    ],
                },
                {
                    "name": "Claude and GPT models",
                    "buckets": [
                        {"id": "3p-5h", "window": "5h", "remaining_fraction": 1.0, "reset_time": ""},
                        {"id": "3p-wk", "window": "weekly", "remaining_fraction": 0.01, "resetIn": "5d"},
                    ],
                },
            ]
        }
        parsed = _extract_agy_quotas_from_json(sample)
        self.assertEqual(parsed["gem_5h"][0], 1)
        self.assertEqual(parsed["gem_wk"][0], 99)
        self.assertEqual(parsed["cla_5h"][0], 100)
        self.assertEqual(parsed["cla_5h"][1], "满额")
        self.assertEqual(parsed["cla_wk"][0], 1)

        txt_used = "Gemini models\n  5-hour limit: 22% used, resets in 1h 10m\n"
        parsed_txt = _extract_agy_quotas_from_text(txt_used)
        self.assertEqual(parsed_txt["gem_5h"][0], 78)

    def test_codex_token_count_fallback_and_empty_jsonl_sqlite_safety(self) -> None:
        import json
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        collector = DataCollector()
        uid_tc = "01a2a235-809a-7543-90cc-6a7c5a867626"
        uid_empty = "01a2a235-1111-2222-3333-444444444444"

        with tempfile.TemporaryDirectory() as td:
            f_tc = Path(td) / f"rollout-2026-12-23T17-22-25-{uid_tc}.jsonl"
            tc_event = {
                "timestamp": "2026-12-23T09:22:25.189Z",
                "type": "event_msg",
                "payload": {
                    "type": "token_count",
                    "info": {
                        "total_token_usage": {
                            "input_tokens": 227046,
                            "cached_input_tokens": 188902,
                            "output_tokens": 728,
                            "total_tokens": 227774,
                        }
                    },
                    "rate_limits": {
                        "primary": {
                            "used_percent": 30.0,
                            "window_minutes": 10080,
                            "resets_at": "2020-01-01T00:00:00Z",
                        },
                        "secondary": None,
                    },
                },
            }
            # 重复两条相同 total_token_usage 验证不会双倍累加
            f_tc.write_text(
                json.dumps(tc_event) + "\n" + json.dumps(tc_event) + "\n",
                encoding="utf-8",
            )

            f_empty = Path(td) / f"rollout-2026-12-23T18-00-00-{uid_empty}.jsonl"
            f_empty.write_text(
                json.dumps({"timestamp": "2026-12-23T10:00:00Z", "type": "session_meta", "payload": {}})
                + "\n",
                encoding="utf-8",
            )

            def fake_glob(pattern: str, recursive: bool = False):
                if "antigravity" in pattern:
                    return []
                if "sessions" in pattern and "archived_" not in pattern:
                    return [str(f_tc), str(f_empty)]
                return []

            with (
                patch("data_collector.glob.glob", side_effect=fake_glob),
                patch.object(
                    collector,
                    "_load_codex_sqlite_history",
                    return_value=[
                        (uid_tc, "2026-12-23", 227774),
                        (uid_empty, "2026-12-23", 50000),
                    ],
                ),
            ):
                snap = collector.collect(include_agy_cli=False)

        du = snap.daily["2026-12-23"]
        self.assertEqual(du.gpt, 227774 + 50000)
        self.assertEqual(du.cache_tokens, 188902)
        self.assertEqual(du.output_tokens, 728)
        self.assertEqual(du.archived_threads, 1)
        # window_minutes=10080 应路由到周额度环，且过期 ISO 时间戳应判定为已重置
        self.assertEqual(snap.quotas["gpt_wk"].percent, 100)
        self.assertEqual(snap.quotas["gpt_wk"].reset_text, "已重置")

    def test_expired_reset_ts_triggers_refresh_only_once(self) -> None:
        from unittest.mock import patch

        collector = DataCollector()
        past_ts = datetime.now(timezone.utc).timestamp() - 10.0
        collector._cached_agy_quotas = {"gem_5h": (50, "即将重置", past_ts)}
        collector._agy_status = "ok"

        with (
            patch("data_collector.glob.glob", return_value=[]),
            patch.object(collector, "_load_codex_sqlite_history", return_value=[]),
        ):
            snap1 = collector.collect(include_agy_cli=False)
            snap2 = collector.collect(include_agy_cli=False)

        self.assertTrue(snap1.ag_activity_changed)
        self.assertFalse(snap2.ag_activity_changed)
        self.assertNotIn("剩余 即将重置", snap1.quotas["gem_5h"].detail)

    def test_heatmap_365_window_and_tab_specific_tooltip(self) -> None:
        from PySide6.QtWidgets import QApplication
        from data_collector import DashboardSnapshot, DayUsage
        from widget_ui import TokenCalendarWidget

        app = QApplication.instance() or QApplication([])
        today_str = date.today().strftime("%Y-%m-%d")
        ancient_str = (date.today() - timedelta(days=500)).strftime("%Y-%m-%d")

        du_today = DayUsage(
            gem=10_000,
            cla=0,
            gpt=5_000,
            input_tokens=2_000,
            cache_tokens=7_000,
            output_tokens=1_000,
            calls=4,
            archived_threads=1,
        )
        if hasattr(du_today, "record_model_usage"):
            du_today.record_model_usage("gem", 2_000, 7_000, 1_000)
        if hasattr(du_today, "archived_tokens"):
            du_today.archived_tokens = 5_000

        snap = DashboardSnapshot(
            daily={
                ancient_str: DayUsage(gem=900_000_000),
                today_str: du_today,
            },
            has_antigravity=True,
            has_codex=True,
        )
        cfg = WidgetConfig(active_tab="all")
        w = TokenCalendarWidget(cfg)
        w.update_snapshot(snap)
        total_sum, active_days = w._compute_visible_calendar_stats()
        self.assertEqual(active_days, 1)
        self.assertEqual(total_sum, 15_000)

        tip_all = w._build_day_tooltip_html(today_str)
        self.assertIn("归档", tip_all)

        w.cfg.active_tab = "cla"
        tip_cla = w._build_day_tooltip_html(today_str)
        self.assertIn("当日无 Claude", tip_cla)
        self.assertNotIn("模型调用：4 次", tip_cla)

    def test_multi_monitor_clamping_and_click_through_occlusion(self) -> None:
        from unittest.mock import patch
        from PySide6.QtCore import QPoint, QRect
        from PySide6.QtWidgets import QApplication
        from data_collector import DashboardSnapshot, DayUsage
        from widget_ui import TokenCalendarWidget, clamp_rect_to_screens

        app = QApplication.instance() or QApplication([])
        primary = QRect(0, 0, 1920, 1040)
        right_sec = QRect(1920, 0, 2560, 1400)
        left_sec = QRect(-1920, 0, 1920, 1040)

        # 副屏合法坐标重启后应保留在副屏，绝不强行拉回主屏
        rx, ry = clamp_rect_to_screens(2800, 24, 820, 278, [primary, right_sec, left_sec], primary)
        self.assertEqual((rx, ry), (2800, 24))
        lx, ly = clamp_rect_to_screens(-1500, 24, 820, 278, [primary, right_sec, left_sec], primary)
        self.assertEqual((lx, ly), (-1500, 24))

        # 拔掉副屏后完全脱屏的坐标应自动救回主屏可见区域
        ox, oy = clamp_rect_to_screens(3600, 24, 820, 278, [primary], primary)
        self.assertLessEqual(ox + 820, primary.right() + 1)
        self.assertGreaterEqual(ox, primary.left())

        # 非置顶 + 整窗穿透且被其他窗口遮挡时，不得弹出幽灵 Tooltip
        today_str = date.today().strftime("%Y-%m-%d")
        cfg = WidgetConfig(always_on_top=False, click_through=True)
        w = TokenCalendarWidget(cfg)
        w.update_snapshot(
            DashboardSnapshot(daily={today_str: DayUsage(gem=12345)}, has_antigravity=True)
        )
        w.grab()
        self.assertGreater(len(w._cell_rects), 0)
        cell_center = w._cell_rects[-1][0].center().toPoint()
        global_cell_pt = w.mapToGlobal(cell_center)

        with (
            patch("widget_ui.QCursor.pos", return_value=QPoint(global_cell_pt)),
            patch.object(w, "isVisible", return_value=True),
            patch.object(w, "_is_occluded_at", return_value=True),
        ):
            w._poll_hover_when_click_through()
            self.assertFalse(w._tooltip.isVisible())
        w.set_click_through(False)


if __name__ == "__main__":
    unittest.main()
