#!/usr/bin/env python3
"""同文连发：乐观 user / 尾部 overlap 不应并到上一轮。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

WEB_AGENT_DIR = Path(__file__).resolve().parent


def pending_user_matches_server_tail(pending_user: dict, server_msgs: list) -> bool:
    """与 chat-app.js pendingUserMatchesServerTail 对齐。"""
    if not pending_user or pending_user.get("role") != "user":
        return False
    if not server_msgs:
        return False
    pending_text = str(pending_user.get("content") or "").strip()
    if not pending_text:
        return False
    last = server_msgs[-1]
    if last.get("role") != "user":
        return False
    return str(last.get("content") or "").strip() == pending_text


def find_tail_overlap_index(cached: list, incoming: list) -> int:
    """与 chat-app.js findTailOverlapIndex 对齐。"""
    if not cached or not incoming:
        return -1
    anchor = cached[-1]
    anchor_ts = anchor.get("timestamp")
    if not anchor_ts:
        return -1
    for i in range(len(incoming) - 1, -1, -1):
        if incoming[i].get("timestamp") == anchor_ts:
            return i
    if anchor.get("role") == "user":
        anchor_text = str(anchor.get("content") or "").strip()
        tail = incoming[-1]
        if (
            anchor_text
            and tail.get("role") == "user"
            and str(tail.get("content") or "").strip() == anchor_text
        ):
            return len(incoming) - 1
    return -1


def merge_optimistic_tail_user(pending_user: dict, server_msgs: list) -> list:
    list_ = list(server_msgs or [])
    if not pending_user or pending_user.get("role") != "user":
        return list_
    pending_ts = pending_user.get("timestamp")
    if not pending_ts:
        return list_
    if any(m.get("timestamp") == pending_ts for m in list_):
        return list_
    if pending_user_matches_server_tail(pending_user, list_):
        list_[-1] = {**list_[-1], **pending_user}
        return list_
    return list_ + [pending_user]


class SameQuestionSyncTests(unittest.TestCase):
    def test_pending_does_not_match_completed_same_text_turn(self) -> None:
        server = [
            {"role": "user", "content": "123", "timestamp": "t1"},
            {"role": "assistant", "content": "ok", "timestamp": "t2"},
        ]
        pending = {"role": "user", "content": "123", "timestamp": "t3"}
        self.assertFalse(pending_user_matches_server_tail(pending, server))
        merged = merge_optimistic_tail_user(pending, server)
        self.assertEqual(len(merged), 3)
        self.assertEqual(merged[-1]["timestamp"], "t3")

    def test_pending_matches_awaiting_same_text_tail(self) -> None:
        server = [{"role": "user", "content": "123", "timestamp": "t-server"}]
        pending = {"role": "user", "content": "123", "timestamp": "t-local"}
        self.assertTrue(pending_user_matches_server_tail(pending, server))
        merged = merge_optimistic_tail_user(pending, server)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["timestamp"], "t-local")

    def test_overlap_does_not_fall_back_to_earlier_same_text_user(self) -> None:
        cached = [
            {"role": "user", "content": "123", "timestamp": "t1"},
            {"role": "assistant", "content": "a", "timestamp": "t2"},
            {"role": "user", "content": "123", "timestamp": "t-local"},
        ]
        incoming = [
            {"role": "user", "content": "123", "timestamp": "t1"},
            {"role": "assistant", "content": "a", "timestamp": "t2"},
        ]
        # 服务端尚未落盘第二轮：不应把 overlap 指到第一轮 user
        self.assertEqual(find_tail_overlap_index(cached, incoming), -1)

    def test_overlap_aligns_incoming_tail_same_text_user(self) -> None:
        cached = [
            {"role": "user", "content": "123", "timestamp": "t1"},
            {"role": "assistant", "content": "a", "timestamp": "t2"},
            {"role": "user", "content": "123", "timestamp": "t-local"},
        ]
        incoming = [
            {"role": "user", "content": "123", "timestamp": "t1"},
            {"role": "assistant", "content": "a", "timestamp": "t2"},
            {"role": "user", "content": "123", "timestamp": "t-server"},
        ]
        self.assertEqual(find_tail_overlap_index(cached, incoming), 2)


def verify_chat_app_markers() -> int:
    src = (WEB_AGENT_DIR / "chat-app.js").read_text(encoding="utf-8")
    required = [
        "只对齐 incoming 尾部同文 user",
        "尾部仍在等待回复的 user",
        "lastUserAwaiting && lastUserText === text",
        "仅看「最后一条 user 之后」的 assistant",
    ]
    missing = [token for token in required if token not in src]
    if missing:
        for token in missing:
            print(f"FAIL: chat-app.js 缺少 {token}")
        return 1
    print("[PASS] verify_web_same_question_sync chat-app.js")
    return 0


def main() -> int:
    code = verify_chat_app_markers()
    if code != 0:
        return code
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(SameQuestionSyncTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    if not result.wasSuccessful():
        return 1
    print("[PASS] verify_web_same_question_sync")
    return 0


if __name__ == "__main__":
    sys.exit(main())
