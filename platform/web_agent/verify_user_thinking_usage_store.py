#!/usr/bin/env python3
"""user_thinking_usage_store 单元测试。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

WEB_AGENT_DIR = Path(__file__).resolve().parent
if str(WEB_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(WEB_AGENT_DIR))

from user_thinking_usage_store import (  # noqa: E402
    UserThinkingUsageStore,
    parse_thinking_usage_footer,
    record_thinking_usage_from_reply,
    resolve_thinking_range,
)

BJ = timezone(timedelta(hours=8))


class UserThinkingUsageStoreTests(unittest.TestCase):
    def test_parse_footer(self) -> None:
        parsed = parse_thinking_usage_footer("答复\n\n本次思考消耗 3 次（10→13）")
        self.assertEqual(parsed, (3, 10, 13))
        self.assertIsNone(parse_thinking_usage_footer("没有尾注"))
        self.assertIsNone(parse_thinking_usage_footer("本次思考消耗 -183 次（500→317）"))

    def test_record_dedup_and_query(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = UserThinkingUsageStore(Path(tmp))
            store._marker_path.write_text("{}", encoding="utf-8")
            now = datetime.now(BJ)
            ts_today = now.astimezone(timezone.utc).isoformat()
            ts_yesterday = (now - timedelta(days=1)).astimezone(timezone.utc).isoformat()
            self.assertTrue(
                store.record(
                    staff_id="u1",
                    display_name="张三",
                    thinking_count=2,
                    run_id="r1",
                    ts=ts_today,
                )
            )
            self.assertFalse(
                store.record(
                    staff_id="u1",
                    display_name="张三",
                    thinking_count=9,
                    run_id="r1",
                    ts=ts_today,
                )
            )
            store.record(
                staff_id="u1",
                display_name="张三",
                thinking_count=4,
                run_id="r2",
                ts=ts_yesterday,
            )
            store.record(
                staff_id="u2",
                display_name="李四",
                thinking_count=7,
                run_id="r3",
                ts=ts_today,
            )

            found = store.search_users("张")
            self.assertEqual(found["userCount"], 1)
            self.assertEqual(found["items"][0]["staffId"], "u1")
            self.assertEqual(found["items"][0]["thinkingCount"], 6)

            day = store.summarize_user(staff_id="u1", range_key="day")
            self.assertEqual(day["thinkingCount"], 2)
            self.assertEqual(day["questionCount"], 1)

            month = store.summarize_user(query="张三", range_key="month")
            self.assertEqual(month["staffId"], "u1")
            self.assertGreaterEqual(month["thinkingCount"], 2)

            rank_day = store.summarize_rank(range_key="day")
            self.assertEqual(rank_day["items"][0]["staffId"], "u2")
            self.assertEqual(rank_day["items"][0]["thinkingCount"], 7)
            self.assertEqual(rank_day["items"][1]["staffId"], "u1")

            rank_search = store.summarize_rank(range_key="month", query="李")
            self.assertEqual(rank_search["userCount"], 1)
            self.assertEqual(rank_search["items"][0]["staffId"], "u2")

    def test_backfill_from_messages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            messages = root / "messages"
            messages.mkdir()
            (root / "sessions.json").write_text(
                json.dumps(
                    {
                        "s1": {
                            "source": "web",
                            "web_owner_id": "owner",
                            "web_owner_label": "主人",
                        }
                    }
                ),
                encoding="utf-8",
            )
            (messages / "s1.json").write_text(
                json.dumps(
                    [
                        {
                            "role": "user",
                            "content": "查余额",
                            "author_id": "u9",
                            "author_label": "王五",
                            "timestamp": "2026-12-22T01:00:00+00:00",
                        },
                        {
                            "role": "assistant",
                            "content": "完成\n\n本次思考消耗 5 次（20→25）",
                            "run_id": "run-hist",
                            "timestamp": "2026-12-22T01:01:00+00:00",
                        },
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            store = UserThinkingUsageStore(root)
            added = store.ensure_backfill()
            self.assertEqual(added, 1)
            self.assertEqual(store.ensure_backfill(), 0)
            summary = store.summarize_user(
                staff_id="u9",
                start_date="2026-12-22",
                end_date="2026-12-22",
            )
            self.assertEqual(summary["thinkingCount"], 5)
            self.assertEqual(summary["displayName"], "王五")

    def test_record_from_reply_uses_env_identity(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = UserThinkingUsageStore(Path(tmp))
            store._marker_path.write_text("{}", encoding="utf-8")
            import user_thinking_usage_store as mod

            old = mod._STORE
            mod._STORE = store
            try:
                ok = record_thinking_usage_from_reply(
                    "本次思考消耗 1 次（8→9）",
                    staff_id="u3",
                    display_name="赵六",
                    run_id="run-live",
                )
                self.assertTrue(ok)
                summary = store.summarize_user(staff_id="u3", range_key="day")
                self.assertEqual(summary["thinkingCount"], 1)
            finally:
                mod._STORE = old

    def test_resolve_month_range(self) -> None:
        start, end, label, key = resolve_thinking_range(month="2026-11")
        self.assertEqual(key, "custom:2026-11-01:2026-11-30")
        self.assertIn("2026-11-01", label)
        self.assertLess(start, end)


if __name__ == "__main__":
    unittest.main()
