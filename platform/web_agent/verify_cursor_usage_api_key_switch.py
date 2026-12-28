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


def _fake_store(rows: list[dict], keys: dict[str, str]):
    class FakeStore:
        def list_accounts(self):
            return rows

        def get_account_credentials(self, account_id: str):
            return {"cursorApiKey": keys.get(account_id, "")}

    return FakeStore()


class CursorUsageApiKeySwitchTests(unittest.TestCase):
    def test_round_robin_order(self) -> None:
        rows = [{"id": "a"}, {"id": "b"}, {"id": "c"}]
        order = switch._round_robin_account_ids(rows, after_account_id="b")
        self.assertEqual(order, ["c", "a", "b"])

    def test_step_thresholds(self) -> None:
        with patch.object(switch, "STEP_SIZE", 100):
            with patch.object(switch, "MAX_STEP", 400):
                self.assertEqual(switch.switch_step_thresholds(), [100, 200, 300, 400])

    def test_limits_prefer_lowest_unfilled_step(self) -> None:
        usage = {
            "a": {"includedStatus": "ok", "includedRequestsUsed": 120},
            "b": {"includedStatus": "ok", "includedRequestsUsed": 40},
        }
        store = _fake_store(
            [{"id": "a"}, {"id": "b"}],
            {"a": "key-a", "b": "key-b"},
        )
        with patch.object(switch, "STEP_SIZE", 100):
            with patch.object(switch, "MAX_STEP", 400):
                with patch.object(switch, "HIGH_WATER", 480):
                    with patch(
                        "cursor_usage_store.get_cursor_usage_store",
                        return_value=store,
                    ):
                        self.assertEqual(switch.effective_switch_limits(usage), (100, 100))

    def test_limits_raise_step_when_all_reach_100(self) -> None:
        usage = {
            "a": {"includedStatus": "ok", "includedRequestsUsed": 150},
            "b": {"includedStatus": "ok", "includedRequestsUsed": 100},
        }
        store = _fake_store(
            [{"id": "a"}, {"id": "b"}],
            {"a": "key-a", "b": "key-b"},
        )
        with patch.object(switch, "STEP_SIZE", 100):
            with patch.object(switch, "MAX_STEP", 400):
                with patch.object(switch, "HIGH_WATER", 480):
                    with patch(
                        "cursor_usage_store.get_cursor_usage_store",
                        return_value=store,
                    ):
                        self.assertEqual(switch.effective_switch_limits(usage), (200, 200))

    def test_limits_high_water_when_all_over_400(self) -> None:
        usage = {
            "a": {"includedStatus": "ok", "includedRequestsUsed": 450},
            "b": {"includedStatus": "ok", "includedRequestsUsed": 410},
        }
        store = _fake_store(
            [{"id": "a"}, {"id": "b"}],
            {"a": "key-a", "b": "key-b"},
        )
        with patch.object(switch, "STEP_SIZE", 100):
            with patch.object(switch, "MAX_STEP", 400):
                with patch.object(switch, "HIGH_WATER", 480):
                    with patch(
                        "cursor_usage_store.get_cursor_usage_store",
                        return_value=store,
                    ):
                        self.assertEqual(switch.effective_switch_limits(usage), (480, 480))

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
        store = _fake_store(fake_rows, {"a": "key-a", "b": "key-b", "c": "key-c"})
        with patch(
            "cursor_usage_store.get_cursor_usage_store",
            return_value=store,
        ):
            picked = switch.pick_next_account_under_limit(
                current_account_id="a",
                usage_by_id=usage,
                limit_exclusive=200,
            )
        self.assertIsNotNone(picked)
        assert picked is not None
        self.assertEqual(picked[0], "c")
        self.assertEqual(picked[2], 190)

    def test_no_switch_below_100(self) -> None:
        usage = {
            "a": {"includedStatus": "ok", "includedRequestsUsed": 99},
            "c": {"includedStatus": "ok", "includedRequestsUsed": 10},
        }
        with patch.object(switch, "STEP_SIZE", 100):
            with patch.object(switch, "MAX_STEP", 400):
                with patch(
                    "cursor_usage_threshold_notify.resolve_bridge_usage_account",
                    return_value=("a", "陈墨", "a@x.com"),
                ):
                    with patch(
                        "cursor_usage_threshold_notify.fetch_account_month_requests",
                        return_value=99,
                    ):
                        with patch.object(switch, "_usage_map", return_value=usage):
                            self.assertIsNone(switch.maybe_auto_switch_cursor_api_key())

    def test_no_switch_at_150_when_all_reached_100(self) -> None:
        usage = {
            "a": {"includedStatus": "ok", "includedRequestsUsed": 150},
            "b": {"includedStatus": "ok", "includedRequestsUsed": 110},
        }
        store = _fake_store(
            [{"id": "a", "label": "甲"}, {"id": "b", "label": "乙"}],
            {"a": "old-key", "b": "new-key"},
        )
        with patch.object(switch, "STEP_SIZE", 100):
            with patch.object(switch, "MAX_STEP", 400):
                with patch.object(switch, "HIGH_WATER", 480):
                    with patch(
                        "cursor_usage_threshold_notify.resolve_bridge_usage_account",
                        return_value=("a", "甲", ""),
                    ):
                        with patch(
                            "cursor_usage_threshold_notify.fetch_account_month_requests",
                            return_value=150,
                        ):
                            with patch.object(switch, "_usage_map", return_value=usage):
                                with patch(
                                    "cursor_usage_store.get_cursor_usage_store",
                                    return_value=store,
                                ):
                                    self.assertIsNone(switch.maybe_auto_switch_cursor_api_key())

    def test_no_switch_mid_high_tier_when_all_over_400(self) -> None:
        usage = {
            "a": {"includedStatus": "ok", "includedRequestsUsed": 450},
            "b": {"includedStatus": "ok", "includedRequestsUsed": 410},
        }
        store = _fake_store(
            [{"id": "a", "label": "甲"}, {"id": "b", "label": "乙"}],
            {"a": "old-key", "b": "new-key"},
        )
        with patch.object(switch, "STEP_SIZE", 100):
            with patch.object(switch, "MAX_STEP", 400):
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
                                with patch(
                                    "cursor_usage_store.get_cursor_usage_store",
                                    return_value=store,
                                ):
                                    self.assertIsNone(switch.maybe_auto_switch_cursor_api_key())

    def test_switch_at_100_to_account_under_100(self) -> None:
        usage = {
            "a": {"includedStatus": "ok", "includedRequestsUsed": 100},
            "c": {"includedStatus": "ok", "includedRequestsUsed": 40},
        }
        fake_rows = [
            {"id": "a", "label": "满额"},
            {"id": "c", "label": "可用"},
        ]
        store = _fake_store(fake_rows, {"a": "old-key", "c": "new-key"})
        applied: list[str] = []

        with patch.object(switch, "STEP_SIZE", 100):
            with patch.object(switch, "MAX_STEP", 400):
                with patch.object(switch, "HIGH_WATER", 480):
                    with patch(
                        "cursor_usage_threshold_notify.resolve_bridge_usage_account",
                        return_value=("a", "满额", ""),
                    ):
                        with patch(
                            "cursor_usage_threshold_notify.fetch_account_month_requests",
                            return_value=100,
                        ):
                            with patch.object(switch, "_usage_map", return_value=usage):
                                with patch(
                                    "cursor_usage_store.get_cursor_usage_store",
                                    return_value=store,
                                ):
                                    with patch.dict(
                                        os.environ, {"CURSOR_API_KEY": "old-key"}, clear=False
                                    ):
                                        with patch.object(
                                            switch,
                                            "apply_bridge_cursor_api_key",
                                            side_effect=lambda k, **_kw: applied.append(k),
                                        ):
                                            with patch(
                                                "cursor_usage_threshold_notify.notify_api_key_switch",
                                                return_value=True,
                                            ) as mock_notify:
                                                result = switch.maybe_auto_switch_cursor_api_key()
        mock_notify.assert_called_once()
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["switchAbove"], 100)
        self.assertEqual(result["toAccountId"], "c")
        self.assertEqual(applied, ["new-key"])

    def test_switch_at_200_when_all_reached_100(self) -> None:
        usage = {
            "a": {"includedStatus": "ok", "includedRequestsUsed": 200},
            "c": {"includedStatus": "ok", "includedRequestsUsed": 150},
        }
        fake_rows = [
            {"id": "a", "label": "满额"},
            {"id": "c", "label": "可用"},
        ]
        store = _fake_store(fake_rows, {"a": "old-key", "c": "new-key"})
        applied: list[str] = []

        with patch.object(switch, "STEP_SIZE", 100):
            with patch.object(switch, "MAX_STEP", 400):
                with patch.object(switch, "HIGH_WATER", 480):
                    with patch(
                        "cursor_usage_threshold_notify.resolve_bridge_usage_account",
                        return_value=("a", "满额", ""),
                    ):
                        with patch(
                            "cursor_usage_threshold_notify.fetch_account_month_requests",
                            return_value=200,
                        ):
                            with patch.object(switch, "_usage_map", return_value=usage):
                                with patch(
                                    "cursor_usage_store.get_cursor_usage_store",
                                    return_value=store,
                                ):
                                    with patch.dict(
                                        os.environ, {"CURSOR_API_KEY": "old-key"}, clear=False
                                    ):
                                        with patch.object(
                                            switch,
                                            "apply_bridge_cursor_api_key",
                                            side_effect=lambda k, **_kw: applied.append(k),
                                        ):
                                            with patch(
                                                "cursor_usage_threshold_notify.notify_api_key_switch",
                                                return_value=True,
                                            ):
                                                result = switch.maybe_auto_switch_cursor_api_key()
        self.assertIsNotNone(result)
        assert result is not None
        self.assertEqual(result["switchAbove"], 200)
        self.assertEqual(result["toAccountId"], "c")
        self.assertEqual(applied, ["new-key"])

    def test_switch_when_reaching_high_water(self) -> None:
        usage = {
            "a": {"includedStatus": "ok", "includedRequestsUsed": 480},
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

        with patch.object(switch, "STEP_SIZE", 100):
            with patch.object(switch, "MAX_STEP", 400):
                with patch.object(switch, "HIGH_WATER", 480):
                    with patch(
                        "cursor_usage_threshold_notify.resolve_bridge_usage_account",
                        return_value=("a", "满额", ""),
                    ):
                        with patch(
                            "cursor_usage_threshold_notify.fetch_account_month_requests",
                            return_value=480,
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
                                            with patch(
                                                "cursor_usage_threshold_notify.notify_api_key_switch",
                                                return_value=True,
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
                with patch(
                    "cursor_usage_threshold_notify.resolve_bridge_usage_account",
                    return_value=("old-id", "旧账号", ""),
                ):
                    with patch(
                        "cursor_usage_threshold_notify.fetch_account_month_requests",
                        return_value=10,
                    ):
                        with patch(
                            "cursor_usage_threshold_notify.notify_api_key_switch",
                            return_value=True,
                        ):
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

    def test_mark_and_read_last_switch_ts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / switch.LAST_SWITCH_NAME
            with patch.object(switch, "_last_switch_path", return_value=path):
                self.assertEqual(switch.last_api_key_switch_ts(), 0.0)
                switch.mark_api_key_switched(from_account_id="a", to_account_id="b")
                self.assertGreater(switch.last_api_key_switch_ts(), 0.0)


if __name__ == "__main__":
    unittest.main()
