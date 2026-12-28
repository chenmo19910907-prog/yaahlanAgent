"""cursor_usage_threshold_notify 单元测试。"""

from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

WEB_AGENT_DIR = Path(__file__).resolve().parent
if str(WEB_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(WEB_AGENT_DIR))

import cursor_usage_threshold_notify as notify  # noqa: E402


class CursorUsageThresholdNotifyTests(unittest.TestCase):
    def test_build_api_key_switch_alert_message(self) -> None:
        text = notify.build_api_key_switch_alert_message(
            from_label="刘娜",
            from_usage=402,
            from_email="liu@corp.com",
            to_label="陈墨",
            to_usage=120,
            to_email="chen@corp.com",
            month_key="2026-12",
        )
        self.assertIn("上个账号：刘娜（liu@corp.com）", text)
        self.assertIn("402 次", text)
        self.assertIn("当前账号：陈墨（chen@corp.com）", text)
        self.assertIn("120 次", text)
        self.assertIn("2026-12", text)
        self.assertNotIn("Included-request", text)
        self.assertNotIn("阈值", text)

    def test_notify_api_key_switch_calls_admins(self) -> None:
        with patch.object(notify, "_notify_super_admins", return_value=1) as mock_admin:
            ok = notify.notify_api_key_switch(
                from_label="刘娜",
                from_usage=500,
                to_label="陈墨",
                to_usage=10,
            )
        self.assertTrue(ok)
        mock_admin.assert_called_once()
        self.assertIn("陈墨", mock_admin.call_args[0][0])

    def test_notify_disabled_skips_send(self) -> None:
        with patch.object(notify, "_disabled", return_value=True):
            with patch.object(notify, "_notify_super_admins") as mock_admin:
                ok = notify.notify_api_key_switch(
                    from_label="a",
                    from_usage=1,
                    to_label="b",
                    to_usage=2,
                )
        self.assertFalse(ok)
        mock_admin.assert_not_called()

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
            with patch.object(
                notify, "bridge_login_email", return_value=""
            ) as mock_me:
                with patch(
                    "cursor_usage_store.get_cursor_usage_store",
                    return_value=FakeStore(),
                ):
                    aid, label, email = notify.resolve_bridge_usage_account()
        mock_me.assert_not_called()
        self.assertEqual(aid, "3af9e16d")
        self.assertEqual(label, "刘娜")
        self.assertEqual(email, "liu@corp.com")

    def test_run_usage_alerts_no_threshold_notify(self) -> None:
        usage_rows = [
            {"accountId": "default", "includedStatus": "ok", "includedRequestsUsed": 200},
            {"accountId": "3af9e16d", "includedStatus": "ok", "includedRequestsUsed": 402},
        ]

        notify._query_last_at.clear()
        notify._inflight_accounts.clear()
        with patch(
            "cursor_usage.list_accounts_included_request_usage",
            return_value=usage_rows,
        ):
            with patch.object(
                notify,
                "resolve_bridge_usage_account",
                return_value=("default", "陈墨", "chen@corp.com"),
            ):
                with patch.object(notify, "_notify_super_admins") as mock_admin:
                    with patch(
                        "cursor_usage_api_key_switch.maybe_auto_switch_cursor_api_key",
                        return_value=None,
                    ) as mock_switch:
                        notify.run_usage_alerts_and_maybe_switch_api_key()
        mock_admin.assert_not_called()
        mock_switch.assert_called_once()
        kwargs = mock_switch.call_args.kwargs
        self.assertEqual(kwargs.get("current_account_id"), "default")
        self.assertIsNotNone(kwargs.get("usage_by_id"))


if __name__ == "__main__":
    unittest.main()