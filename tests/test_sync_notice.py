import unittest
from contextlib import ExitStack
from unittest.mock import patch

from PySide6.QtCore import QCoreApplication

from config import WidgetConfig
from data_collector import DashboardSnapshot, DataCollector
from main import WidgetController


class SyncNoticeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QCoreApplication.instance() or QCoreApplication([])

    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        for target in (
            "TokenCalendarWidget",
            "TrayManager",
            "DataCollector",
            "LocalRefreshWorker.start",
            "AgyQuotaWorker.start",
        ):
            stack.enter_context(patch("main." + target))
        stack.enter_context(patch("main.load_config", return_value=WidgetConfig()))
        self.controller = WidgetController(self.app)
        self.addCleanup(self.controller.deleteLater)
        self.notice = self.controller.widget.set_sync_notice

    def finish(self, retry=False):
        worker = self.controller._agy_worker
        worker.finished_result.emit(DashboardSnapshot(agy_needs_retry=retry), not retry)
        worker.finished.emit()

    def test_fast_and_slow_refresh(self):
        c = self.controller
        self.assertEqual(c._notice_timer.interval(), 10_000)
        self.assertTrue(c._notice_timer.isActive())
        self.finish()
        self.assertFalse(c._notice_timer.isActive())
        self.assertTrue(all(call.args == ("",) for call in self.notice.call_args_list))
        c._quota_timer.timeout.emit()
        self.notice.assert_called_with("")
        c._notice_timer.timeout.emit()
        self.notice.assert_called_with("正在同步额度…")
        self.finish()
        self.notice.assert_called_with("")

    def test_retry_and_recovery(self):
        c = self.controller
        worker = c._agy_worker
        worker.collector = DataCollector()
        snapshot = DashboardSnapshot(agy_needs_retry=True)
        with (
            patch("data_collector.find_agy_executable", return_value="agy"),
            patch("data_collector.subprocess.Popen") as popen,
            patch("data_collector.time.sleep"),
            patch.object(worker.collector, "collect", return_value=snapshot),
        ):
            popen.return_value.communicate.return_value = ("", "network error")
            worker.run()
        self.assertEqual(popen.call_count, 2)
        self.assertTrue(all(call.args == ("",) for call in self.notice.call_args_list))
        worker.finished.emit()
        self.notice.assert_called_with("")
        self.assertTrue(c._agy_retry_timer.isActive())
        c._agy_retry_timer.timeout.emit()
        self.notice.assert_called_with("正在重新同步…")
        self.finish()
        c._agy_debounce.timeout.emit()
        self.notice.assert_called_with("")
        self.assertTrue(c._notice_timer.isActive())

    def test_manual_refresh_during_background_request(self):
        self.controller._manual_refresh_all()
        self.notice.assert_called_with("正在同步额度…")
        self.finish()
        self.notice.assert_called_with("正在同步额度…")
        self.finish()
        self.notice.assert_called_with("")
