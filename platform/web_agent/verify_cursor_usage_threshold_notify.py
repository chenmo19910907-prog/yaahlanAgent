"""cursor_usage_threshold_notify 单元测试。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

WEB_AGENT_DIR = Path(__file__).resolve().parent
if str(WEB_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(WEB_AGENT_DIR))

import cursor_usage_threshold_notify as notify  # noqa: E402


class CursorUsageThresholdNotifyTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmpdir = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmpdir.name)
        self._orig_notified = notify.NOTIFIED_PATH
        self._orig_lock = notify.LOCK_PATH
        self._orig_threshold = notify.THRESHOLD
        notify.NOTIFIED_PATH = self.tmp / "notified.json"
        notify.LOCK_PATH = self.tmp / "notified.lock"
        notify.THRESHOLD = 400

    def tearDown(self) -> None:
        notify.NOTIFIED_PATH = self._orig_notified
        notify.LOCK_PATH = self._orig_lock
        notify.THRESHOLD = self._orig_threshold
        self._tmpdir.cleanup()

    def test_build_threshold_alert_message(self) -> None:
        text = notify.build_threshold_alert_message(
            account_id="default",
            label="陈墨",
            email="chen@example.com",
            requests=401,
            month_key="2026-12",
            threshold=400,
        )
        self.assertIn("401", text)
        self.assertIn("陈墨", text)
        self.assertIn("2026-12", text)
        self.assertNotIn("default", text)
        self.assertIn("chen@example.com", text)
        self.assertIn("邮箱：", text)

    def test_monthly_notify_only_once(self) -> None:
        with patch.object(notify, "_notify_super_admins", return_value=1) as mock_admin:
            first = notify.maybe_notify_usage_threshold(
                account_id="default",
                label="陈墨",
                requests=500,
                month_key="2026-12",
            )
            second = notify.maybe_notify_usage_threshold(
                account_id="default",
                label="陈墨",
                requests=600,
                month_key="2026-12",
            )
        self.assertTrue(first)
        self.assertFalse(second)
        self.assertEqual(mock_admin.call_count, 1)
        data = json.loads(notify.NOTIFIED_PATH.read_text(encoding="utf-8"))
        self.assertIn("default:2026-12", data.get("notified", {}))

    def test_below_threshold_no_notify(self) -> None:
        with patch.object(notify, "_notify_super_admins") as mock_admin:
            ok = notify.maybe_notify_usage_threshold(
                account_id="default",
                requests=400,
                month_key="2026-12",
            )
        self.assertFalse(ok)
        mock_admin.assert_not_called()

    def test_send_failure_unclaims_monthly_marker(self) -> None:
        with patch.object(notify, "_notify_super_admins", return_value=0):
            ok = notify.maybe_notify_usage_threshold(
                account_id="default",
                label="陈墨",
                requests=500,
                month_key="2026-12",
            )
        self.assertFalse(ok)
        data = json.loads(notify.NOTIFIED_PATH.read_text(encoding="utf-8"))
        self.assertNotIn("default:2026-12", data.get("notified", {}))

    def test_resolve_account_by_bridge_email(self) -> None:
        fake_rows = [
            {"id": "default", "label": "陈墨"},
            {"id": "afb302a5", "label": "丁亮"},
        ]

        class FakeStore:
            def list_accounts(self):
                return fake_rows

            def get_account_credentials(self, account_id: str):
                if account_id == "afb302a5":
                    return {"cursorEmail": "ding@corp.com", "sessionToken": "t"}
                return {"cursorEmail": "chen@corp.com", "sessionToken": "t"}

        with patch.object(notify, "bridge_login_email", return_value="ding@corp.com"):
            with patch(
                "cursor_usage_store.get_cursor_usage_store",
                return_value=FakeStore(),
            ):
                aid, label, email = notify.resolve_bridge_usage_account()
        self.assertEqual(aid, "afb302a5")
        self.assertEqual(label, "丁亮")
        self.assertEqual(email, "ding@corp.com")

    def test_resolve_account_by_active_api_key(self) -> None:
        fake_rows = [
            {"id": "default", "label": "陈墨"},
            {"id": "3af9e16d", "label": "刘娜"},
        ]
        shared_key = "k-shared-runner"

        class FakeStore:
            def list_accounts(self):
                return fake_rows

            def get_account_credentials(self, account_id: str):
                if account_id == "3af9e16d":
                    return {
                        "cursorEmail": "liu@corp.com",
                        "cursorApiKey": shared_key,
                        "sessionToken": "t",
                    }
                return {
                    "cursorEmail": "chen@corp.com",
                    "cursorApiKey": shared_key,
                    "sessionToken": "t",
                }

        with patch.dict(os.environ, {"CURSOR_API_KEY": shared_key}, clear=False):
            with patch.object(notify, "bridge_login_email", return_value=""):
                with patch(
                    "cursor_usage_store.get_cursor_usage_store",
                    return_value=FakeStore(),
                ):
                    aid, label, email = notify.resolve_bridge_usage_account()
        self.assertEqual(aid, "3af9e16d")
        self.assertEqual(label, "刘娜")
        self.assertEqual(email, "liu@corp.com")


if __name__ == "__main__":
    unittest.main()