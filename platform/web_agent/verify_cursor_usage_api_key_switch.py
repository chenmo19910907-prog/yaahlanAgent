"""cursor_usage_api_key_switch 单元测试。"""

from __future__ import annotations

import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

WEB_AGENT_DIR = Path(__file__).resolve().parent
GATEWAY_DIR = WEB_AGENT_DIR.parent / "dingtalk_gateway"
if str(WEB_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(WEB_AGENT_DIR))
if str(GATEWAY_DIR) not in sys.path:
    sys.path.insert(0, str(GATEWAY_DIR))

import cursor_usage_api_key_switch as switch  # noqa: E402


class CursorUsageApiKeySwitchTests(unittest.TestCase):
    def test_round_robin_order(self) -> None:
        rows = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
        order = switch._round_robin_account_ids(rows, after_account_id="b")
        self.assertEqual(order, ["c", "a", "b"])

    def test_pick_next_under_limit(self) -> None:
        fake_rows = [
            {"id": "a", "label": "陈墨"},
            {"id": "b", "label": "丁亮"},
            {"id": "c", "label": "刘娜"},
        ]
        usage = {
            "a": {"includedStatus": "ok", "includedRequestsUsed": 500},
            "b": {"includedStatus": "ok", "includedRequestsUsed": 500},
            "c": {"includedStatus": "ok", "includedRequestsUsed": 190},
        }

        class FakeStore:
            def list_accounts(self):
                return fake_rows

            def get_account_credentials(self, account_id: str):
                keys = {"a": "key-a", "b": "key-b", "c": "key-c"}
                return {"cursorApiKey": keys.get(account_id, "")}

        with patch(
            "cursor_usage_store.get_cursor_usage_store",
            return_value=FakeStore(),
        ):
            picked = switch.pick_next_account_under_limit(
                current_account_id="a",
                usage_by_id=usage,
            )
        self.assertIsNotNone(picked)
        assert picked is not None
        self.assertEqual(picked[0], "c")
        self.assertEqual(picked[2], 190)

    def test_no_switch_at_low_tier_threshold(self) -> None:
        usage = {
            "a": {"includedStatus": "ok", "includedRequestsUsed": 400},
            "c": {"includedStatus": "ok", "includedRequestsUsed": 100},
        }
        with patch.object(switch, "LOW_WATER", 400):
            with patch.object(switch, "HIGH_WATER", 480):
                with patch(
                    "cursor_usage_threshold_notify.resolve_bridge_usage_account",
                    return_value=("a", "陈墨", "a@x.com"),
                ):
                    with patch(
                        "cursor_usage_threshold_notify.fetch_account_month_requests",
                        return_value=400,
                    ):
                        with patch.object(switch, "_usage_map", return_value=usage):
                            self.assertIsNone(switch.maybe_auto_switch_cursor_api_key())

    def test_no_switch_mid_high_tier_when_all_over_low(self) -> None:
        usage = {
            "a": {"includedStatus": "ok", "includedRequestsUsed": 450},
            "b": {"includedStatus": "ok", "includedRequestsUsed": 410},
        }
        with patch.object(switch, "LOW_WATER", 400):
            with patch.object(switch, "HIGH_WATER", 480):
                with patch(
                    "cursor_usage_threshold_notify.resolve_bridge_usage_account",
                    return_value=("a", "甲", ""),
                ):
                    with patch(
                        "cursor_usage_threshold_notify.fetch_account_month_requests",
                        return_value=450,
                    ):
                        with patch.object(switch, "_usage_map", return_value=usage):
                            self.assertIsNone(switch.maybe_auto_switch_cursor_api_key())

    def test_switch_at_low_tier_above_400(self) -> None:
        usage = {
            "a": {"includedStatus": "ok", "includedRequestsUsed": 401},
            "c": {"includedStatus": "ok", "includedRequestsUsed": 100},
        }
        fake_rows = [
            {"id": "a", "label": "满额"},
            {"id": "c", "label": "可用"},
        ]

        class FakeStore:
            def list_accounts(self):
                return fake_rows

            def get_account_credentials(self, account_id: str):
                keys = {"a": "old-key", "c": "new-key"}
                return {"cursorApiKey": keys.get(account_id, "")}

        applied: list[str] = []

        with patch.object(switch, "LOW_WATER", 400):
            with patch.object(switch, "HIGH_WATER", 480):
                with patch(
                    "cursor_usage_threshold_notify.resolve_bridge_usage_account",
                    return_value=("a", "满额", ""),
                ):
                    with patch(
                        "cursor_usage_threshold_notify.fetch_account_month_requests",
                        return_value=401,
                    ):
                        with patch.object(switch, "_usage_map", return_value=usage):
                            with patch(
                                "cursor_usage_store.get_cursor_usage_store",
                                return_value=FakeStore(),
                            ):
                                with patch.dict(
                                    os.environ, {"CURSOR_API_KEY": "old-key"}, clear=False
                                ):
                                    with patch.object(
                                        switch,
                                        "apply_bridge_cursor_api_key",
                                        side_effect=lambda k, **_kw: applied.append(k),
                                    ):
                                        result = switch.maybe_auto_switch_cursor_api_key()
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["switchTier"], "low")
        self.assertEqual(result["toAccountId"], "c")

    def test_switch_when_above_high_water(self) -> None:
        usage = {
            "a": {"includedStatus": "ok", "includedRequestsUsed": 500},
            "c": {"includedStatus": "ok", "includedRequestsUsed": 410},
        }
        fake_rows = [
            {"id": "a", "label": "满额"},
            {"id": "c", "label": "可用"},
        ]

        class FakeStore:
            def list_accounts(self):
                return fake_rows

            def get_account_credentials(self, account_id: str):
                if account_id == "c":
                    return {"cursorApiKey": "new-key"}
                return {"cursorApiKey": "old-key"}

        applied: list[str] = []

        def fake_apply(key: str, **_kw: object) -> None:
            applied.append(key)

        with patch.object(switch, "LOW_WATER", 400):
            with patch.object(switch, "HIGH_WATER", 480):
                with patch(
                    "cursor_usage_threshold_notify.resolve_bridge_usage_account",
                    return_value=("a", "满额", ""),
                ):
                    with patch(
                        "cursor_usage_threshold_notify.fetch_account_month_requests",
                        return_value=481,
                    ):
                        with patch.object(switch, "_usage_map", return_value=usage):
                            with patch(
                                "cursor_usage_store.get_cursor_usage_store",
                                return_value=FakeStore(),
                            ):
                                with patch.dict(
                                    os.environ, {"CURSOR_API_KEY": "old-key"}, clear=False
                                ):
                                    with patch.object(
                                        switch,
                                        "apply_bridge_cursor_api_key",
                                        side_effect=fake_apply,
                                    ):
                                        result = switch.maybe_auto_switch_cursor_api_key()
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["switchTier"], "high")
        self.assertEqual(result["toAccountId"], "c")
        self.assertEqual(applied, ["new-key"])


    def test_manual_switch_updates_bridge_key(self) -> None:
        fake_rows = [{"id": "x", "label": "测试"}]
        applied: list[str] = []

        class FakeStore:
            def list_accounts(self):
                return fake_rows

            def get_account_credentials(self, account_id: str):
                return {"cursorApiKey": "key-x" if account_id == "x" else ""}

        def fake_apply(api_key: str, **kwargs) -> None:
            applied.append(api_key)
            os.environ["CURSOR_API_KEY"] = api_key

        with patch(
            "cursor_usage_store.get_cursor_usage_store",
            return_value=FakeStore(),
        ):
            with patch.object(switch, "apply_bridge_cursor_api_key", side_effect=fake_apply):
                with patch.dict(os.environ, {"CURSOR_API_KEY": "old"}, clear=False):
                    result = switch.manual_switch_cursor_api_key("x")
        self.assertFalse(result["alreadyActive"])
        self.assertEqual(applied, ["key-x"])

        with patch(
            "cursor_usage_store.get_cursor_usage_store",
            return_value=FakeStore(),
        ):
            with patch.dict(os.environ, {"CURSOR_API_KEY": "key-x"}, clear=False):
                again = switch.manual_switch_cursor_api_key("x")
        self.assertTrue(again["alreadyActive"])


if __name__ == "__main__":
    unittest.main()