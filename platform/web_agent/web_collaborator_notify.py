"""Web Agent 共建会话：添加/移除成员时钉钉私聊通知对方。"""

from __future__ import annotations

import logging
import threading
from typing import Sequence
from urllib.parse import quote

logger = logging.getLogger("web-agent")


def diff_collaborator_ids(
    before: Sequence[str],
    after: Sequence[str],
) -> tuple[list[str], list[str]]:
    """返回 (新增成员 staffId, 移除成员 staffId)。"""
    old_set = {str(x).strip() for x in before if str(x).strip()}
    new_set = {str(x).strip() for x in after if str(x).strip()}
    added = sorted(new_set - old_set)
    removed = sorted(old_set - new_set)
    return added, removed


def _session_chat_url(session_id: str) -> str:
    from web_agent_urls import web_agent_chat_url

    sid = (session_id or "").strip()
    base = web_agent_chat_url()
    if not sid:
        return base
    return f"{base}?session={quote(sid, safe='')}"


def _normalize_session_title(title: str) -> str:
    text = (title or "").strip()
    return text or "未命名对话"


def build_collaborator_added_message(
    *,
    operator_display_name: str,
    session_title: str,
    session_id: str,
) -> str:
    operator = (operator_display_name or "").strip() or "同事"
    name = _normalize_session_title(session_title)
    url = _session_chat_url(session_id)
    return (
        f"【共建会话】{operator} 将你加入共建对话「{name}」\n\n"
        f"在 Web Agent 侧栏可查看该会话；打开：{url}"
    )


def build_collaborator_removed_message(
    *,
    operator_display_name: str,
    session_title: str,
) -> str:
    operator = (operator_display_name or "").strip() or "同事"
    name = _normalize_session_title(session_title)
    return f"【共建会话】{operator} 已将你从共建对话「{name}」中移除"


def notify_collaborator_changes(
    *,
    session_id: str,
    session_title: str,
    before_ids: Sequence[str],
    after_ids: Sequence[str],
    operator_staff_id: str,
    operator_display_name: str = "",
) -> dict[str, object]:
    """向新增/移除的共建成员发送钉钉私聊；失败仅记日志。"""
    from web_admin_notify import _can_notify_staff, send_robot_private_text

    added, removed = diff_collaborator_ids(before_ids, after_ids)
    if not added and not removed:
        return {"added_sent": [], "removed_sent": [], "failed": []}

    operator_id = (operator_staff_id or "").strip()
    title = session_title
    sent_added: list[str] = []
    sent_removed: list[str] = []
    failed: list[dict[str, str]] = []

    for staff_id in added:
        if staff_id == operator_id or not _can_notify_staff(staff_id):
            continue
        text = build_collaborator_added_message(
            operator_display_name=operator_display_name,
            session_title=title,
            session_id=session_id,
        )
        try:
            send_robot_private_text(staff_id, text)
            sent_added.append(staff_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "共建加入通知失败 staff=%s… session=%s: %s",
                staff_id[:12],
                (session_id or "")[:12],
                exc,
            )
            failed.append({"staff_id": staff_id, "kind": "added", "error": str(exc)})

    for staff_id in removed:
        if staff_id == operator_id or not _can_notify_staff(staff_id):
            continue
        text = build_collaborator_removed_message(
            operator_display_name=operator_display_name,
            session_title=title,
        )
        try:
            send_robot_private_text(staff_id, text)
            sent_removed.append(staff_id)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "共建移除通知失败 staff=%s… session=%s: %s",
                staff_id[:12],
                (session_id or "")[:12],
                exc,
            )
            failed.append({"staff_id": staff_id, "kind": "removed", "error": str(exc)})

    if sent_added or sent_removed:
        logger.info(
            "共建通知 session=%s… +%s -%s failed=%s",
            (session_id or "")[:12],
            len(sent_added),
            len(sent_removed),
            len(failed),
        )
    return {
        "added_sent": sent_added,
        "removed_sent": sent_removed,
        "failed": failed,
    }


def spawn_notify_collaborator_changes(
    *,
    session_id: str,
    session_title: str,
    before_ids: Sequence[str],
    after_ids: Sequence[str],
    operator_staff_id: str,
    operator_display_name: str = "",
) -> None:
    sid = (session_id or "").strip()
    if not sid:
        return

    def work() -> None:
        try:
            notify_collaborator_changes(
                session_id=sid,
                session_title=session_title,
                before_ids=before_ids,
                after_ids=after_ids,
                operator_staff_id=operator_staff_id,
                operator_display_name=operator_display_name,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("共建通知异常 session=%s…: %s", sid[:12], exc)

    threading.Thread(
        target=work,
        daemon=True,
        name=f"collab-notify-{sid[:8]}",
    ).start()