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


if __name__ == "__main__":
    unittest.main()