#!/usr/bin/env python3
"""Web Agent 共建会话钉钉通知离线验证。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest.mock import patch

WEB_AGENT_DIR = Path(__file__).resolve().parent
if str(WEB_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(WEB_AGENT_DIR))

from web_collaborator_notify import (  # noqa: E402
    build_collaborator_added_message,
    build_collaborator_removed_message,
    diff_collaborator_ids,
    notify_collaborator_changes,
)


class WebCollaboratorNotifyTests(unittest.TestCase):
    def test_diff_collaborator_ids(self) -> None:
        added, removed = diff_collaborator_ids(
            ["a", "b"],
            ["b", "c"],
        )
        self.assertEqual(added, ["c"])
        self.assertEqual(removed, ["a"])

    def test_build_added_message_includes_url(self) -> None:
        text = build_collaborator_added_message(
            operator_display_name="张三",
            session_title="歌唱比赛",
            session_id="abc123",
        )
        self.assertIn("张三", text)
        self.assertIn("歌唱比赛", text)
        self.assertIn("session=abc123", text)

    def test_build_removed_message(self) -> None:
        text = build_collaborator_removed_message(
            operator_display_name="张三",
            session_title="歌唱比赛",
        )
        self.assertIn("移除", text)
        self.assertIn("歌唱比赛", text)

    @patch("web_admin_notify.send_robot_private_text")
    def test_notify_sends_added_and_removed(self, mock_send) -> None:
        with patch("web_admin_notify._can_notify_staff", return_value=True):
            result = notify_collaborator_changes(
                session_id="sess01",
                session_title="测试",
                before_ids=["u1", "u2"],
                after_ids=["u2", "u3"],
                operator_staff_id="owner",
                operator_display_name="主建人",
            )
        self.assertEqual(result["added_sent"], ["u3"])
        self.assertEqual(result["removed_sent"], ["u1"])
        self.assertEqual(mock_send.call_count, 2)

    @patch("web_admin_notify.send_robot_private_text")
    def test_notify_no_change_skips_send(self, mock_send) -> None:
        notify_collaborator_changes(
            session_id="sess01",
            session_title="测试",
            before_ids=["u1"],
            after_ids=["u1"],
            operator_staff_id="owner",
        )
        mock_send.assert_not_called()


if __name__ == "__main__":
    unittest.main()