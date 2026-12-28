"""cursor_usage_run_delta 单元测试。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

WEB_AGENT_DIR = Path(__file__).resolve().parent
if str(WEB_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(WEB_AGENT_DIR))

import cursor_usage_run_delta as delta  # noqa: E402


class CursorUsageRunDeltaTests(unittest.TestCase):
    def test_format_lines(self) -> None:
        self.assertEqual(
            delta.format_before_line(465, 500),
            "Included-request（思考前）：465/500",
        )
        self.assertEqual(
            delta.format_after_line(465, 468, 500),
            "Included-request（思考后）：468/500（+3）",
        )
        self.assertEqual(
            delta.format_run_footer(465, 468, 500),
            "\n\n本次思考消耗 3 次（465→468）",
        )
        self.assertEqual(delta.format_run_footer(500, 317, 500), "")
        self.assertEqual(delta.format_after_line(500, 317, 500), "")

    def test_inject_web_markdown_unchanged_when_not_used_in_stream(self) -> None:
        md = "### 思考中\n\n正在查配置。"
        out = delta.inject_usage_into_web_markdown(md, "Included-request（思考前）：1/500")
        self.assertEqual(out, md.replace("### 思考中\n\n", "### 思考中\n\nIncluded-request（思考前）：1/500\n\n"))

    def test_inject_card_compact_and_process_summary(self) -> None:
        lines = "Included-request（思考前）：1/500\nIncluded-request（思考后）：3/500（+2）"
        card = delta.inject_usage_into_card_compact_markdown(
            "思考中…",
            lines,
            line_break="\n\n---\n\n",
        )
        self.assertIn("Included-request（思考前）", card)
        self.assertIn("思考中…", card)
        summary = delta.inject_usage_into_process_summary(
            "### 思考过程\n\n先查 MSE",
            lines,
        )
        self.assertIn("Included-request（思考后）", summary)
        self.assertIn("先查 MSE", summary)

    def test_footer_zero_delta_hidden(self) -> None:
        tracker = delta.RunIncludedUsageTracker()
        with tracker._lock:
            tracker._before = (10, 500)
            tracker._after_run = (10, 500)
            tracker._run_end_requested = True
            tracker._account_id = "acc1"
        with patch.object(tracker, "_refetch_after_pair", return_value=(10, 500)):
            with patch.object(delta, "account_switched_during_run", return_value=False):
                self.assertEqual(tracker.footer_for_answer(wait_s=0), "")

    def test_footer_retries_until_dashboard_lag_clears(self) -> None:
        tracker = delta.RunIncludedUsageTracker()
        with tracker._lock:
            tracker._before = (10, 500)
            tracker._after_run = (10, 500)
            tracker._run_end_requested = True
            tracker._account_id = "acc1"
        with patch.object(tracker, "_refetch_after_pair", side_effect=[(10, 500), (12, 500)]):
            with patch.object(delta, "account_switched_during_run", return_value=False):
                self.assertEqual(
                    tracker.footer_for_answer(wait_s=2.0),
                    "\n\n本次思考消耗 2 次（10→12）",
                )

    def test_footer_hidden_when_account_switched(self) -> None:
        tracker = delta.RunIncludedUsageTracker()
        with tracker._lock:
            tracker._before = (500, 500)
            tracker._after_run = (317, 500)
            tracker._run_end_requested = True
            tracker._account_id = "acc1"
        with patch.object(delta, "account_switched_during_run", return_value=True):
            self.assertEqual(tracker.footer_for_answer(wait_s=0), "")

    def test_footer_hidden_when_usage_drops_across_accounts(self) -> None:
        tracker = delta.RunIncludedUsageTracker()
        with tracker._lock:
            tracker._before = (500, 500)
            tracker._after_run = (317, 500)
            tracker._run_end_requested = True
            tracker._account_id = "acc1"
        with patch.object(delta, "account_switched_during_run", return_value=False):
            self.assertEqual(tracker.footer_for_answer(wait_s=0), "")

    @patch("cursor_usage_run_delta._fetch_pair", return_value=(100, 500))
    @patch(
        "cursor_usage_threshold_notify.resolve_bridge_usage_account",
        return_value=("acc1", "label", "a@b.com"),
    )
    def test_async_before(self, *_mocks: object) -> None:
        updates: list[int] = []

        def on_update() -> None:
            updates.append(1)

        tracker = delta.RunIncludedUsageTracker(on_update=on_update)
        tracker.start()
        import time

        for _ in range(40):
            with tracker._lock:
                ready = tracker._before is not None
            if ready:
                break
            time.sleep(0.05)
        with tracker._lock:
            self.assertIsNotNone(tracker._before)
        self.assertGreaterEqual(len(updates), 1)

    def test_append_usage_footer(self) -> None:
        body = "⚠️ 任务已中断。"
        footer = delta.format_run_footer(10, 12, 500)
        out = delta.append_usage_footer(body, footer)
        self.assertIn("任务已中断", out)
        self.assertIn("本次思考消耗 2 次（10→12）", out)
        self.assertEqual(delta.append_usage_footer(out, footer), out)

    @patch(
        "cursor_usage_run_delta._fetch_pair",
        side_effect=[(10, 500), (10, 500), (13, 500)],
    )
    @patch(
        "cursor_usage_threshold_notify.resolve_bridge_usage_account",
        return_value=("acc1", "label", "a@b.com"),
    )
    def test_poll_usage_footer_waits_for_delta(self, *_mocks: object) -> None:
        out = delta._poll_usage_footer(10, wait_s=2.0)
        self.assertEqual(out, "\n\n本次思考消耗 3 次（10→13）")

    def test_footer_for_interrupted_run_reads_snapshot(self) -> None:
        class _Snap:
            def get_usage_before_used(self, run_id: str) -> int | None:
                self.run_id = run_id
                return 20

            def get_usage_before_account_id(self, run_id: str) -> str:
                return "acc1"

            def get_run(self, run_id: str):
                return None

        store = _Snap()
        with patch("web_run_store.get_run_store", return_value=store):
            with patch.object(delta, "account_switched_during_run", return_value=False):
                with patch.object(
                    delta,
                    "_poll_usage_footer",
                    return_value="\n\n本次思考消耗 1 次（20→21）",
                ) as poll:
                    out = delta.footer_for_interrupted_run("run_x", wait_s=1.0)
        self.assertEqual(out, "\n\n本次思考消耗 1 次（20→21）")
        poll.assert_called_once()
        self.assertEqual(poll.call_args[0][0], 20)
        self.assertEqual(poll.call_args.kwargs.get("account_id"), "acc1")
        self.assertGreaterEqual(poll.call_args.kwargs.get("wait_s", poll.call_args[0][1] if len(poll.call_args[0]) > 1 else 0), 0)
        self.assertEqual(store.run_id, "run_x")

    def test_footer_for_interrupted_run_waits_for_usage_before(self) -> None:
        class _Snap:
            def __init__(self) -> None:
                self.calls = 0

            def get_usage_before_used(self, run_id: str) -> int | None:
                self.calls += 1
                self.run_id = run_id
                return None if self.calls < 3 else 20

            def get_usage_before_account_id(self, run_id: str) -> str:
                return "acc1"

            def get_run(self, run_id: str):
                return None

        store = _Snap()
        with patch("web_run_store.get_run_store", return_value=store):
            with patch.object(delta, "account_switched_during_run", return_value=False):
                with patch.object(
                    delta,
                    "_poll_usage_footer",
                    return_value="\n\n本次思考消耗 1 次（20→21）",
                ) as poll:
                    out = delta.footer_for_interrupted_run("run_y", wait_s=2.0)
        self.assertEqual(out, "\n\n本次思考消耗 1 次（20→21）")
        self.assertGreaterEqual(store.calls, 3)
        poll.assert_called_once()
        self.assertEqual(poll.call_args[0][0], 20)

    def test_footer_for_interrupted_run_skips_after_account_switch(self) -> None:
        class _Snap:
            def get_usage_before_used(self, run_id: str) -> int | None:
                return 500

            def get_usage_before_account_id(self, run_id: str) -> str:
                return "acc-old"

            def get_run(self, run_id: str):
                return type("Meta", (), {"started_at": 1.0})()

        store = _Snap()
        with patch("web_run_store.get_run_store", return_value=store):
            with patch.object(delta, "account_switched_during_run", return_value=True):
                with patch.object(delta, "_poll_usage_footer") as poll:
                    out = delta.footer_for_interrupted_run("run_sw", wait_s=1.0)
        self.assertEqual(out, "")
        poll.assert_not_called()


if __name__ == "__main__":
    unittest.main()