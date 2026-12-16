"""Agent 思考时检查 Cursor 桥接账号本月用量，超阈值每月每账号提醒超管一次。"""

from __future__ import annotations

import fcntl
import json
import logging
import os
import threading
import time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator
from zoneinfo import ZoneInfo

logger = logging.getLogger("web-agent")

WEB_AGENT_DIR = Path(__file__).resolve().parent
DATA_DIR = WEB_AGENT_DIR / "data"
NOTIFIED_PATH = DATA_DIR / "cursor_usage_threshold_notified.json"
LOCK_PATH = DATA_DIR / ".cursor_usage_threshold_notified.lock"

BJ = ZoneInfo("Asia/Shanghai")
DEFAULT_THRESHOLD = 400
_QUERY_COOLDOWN_S = 600.0

_thread_lock = threading.Lock()
_me_email_cache: tuple[str, float] = ("", 0.0)
_me_cache_ttl_s = 3600.0
_query_last_at: dict[str, float] = {}
_inflight_accounts: set[str] = set()

THRESHOLD = max(
    1,
    int(os.environ.get("CURSOR_USAGE_ALERT_THRESHOLD", str(DEFAULT_THRESHOLD)) or DEFAULT_THRESHOLD),
)


def _disabled() -> bool:
    return os.environ.get("CURSOR_USAGE_ALERT_DISABLE", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )


@contextmanager
def _exclusive_store() -> Iterator[None]:
    with _thread_lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        fd = os.open(str(LOCK_PATH), os.O_CREAT | os.O_RDWR)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            yield
        finally:
            fcntl.flock(fd, fcntl.LOCK_UN)
            os.close(fd)


def _month_key_bj() -> str:
    return datetime.now(BJ).strftime("%Y-%m")


def _load_notified_unlocked() -> dict[str, str]:
    if not NOTIFIED_PATH.is_file():
        return {}
    try:
        data = json.loads(NOTIFIED_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    raw = data.get("notified")
    if not isinstance(raw, dict):
        return {}
    out: dict[str, str] = {}
    for key, stamp in raw.items():
        k = str(key or "").strip()
        if k:
            out[k] = str(stamp or "").strip()
    return out


def _save_notified_unlocked(notified: dict[str, str]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    NOTIFIED_PATH.write_text(
        json.dumps({"notified": dict(notified)}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def _notified_store_key(account_id: str, month_key: str) -> str:
    return f"{(account_id or '').strip()}:{month_key}"


def already_notified_this_month(account_id: str, month_key: str | None = None) -> bool:
    mk = month_key or _month_key_bj()
    key = _notified_store_key(account_id, mk)
    with _exclusive_store():
        return key in _load_notified_unlocked()


def _claim_monthly_notify(account_id: str, month_key: str) -> bool:
    key = _notified_store_key(account_id, month_key)
    stamp = datetime.now(BJ).replace(microsecond=0).isoformat()
    with _exclusive_store():
        notified = _load_notified_unlocked()
        if key in notified:
            return False
        notified[key] = stamp
        _save_notified_unlocked(notified)
        return True


def _release_monthly_notify(account_id: str, month_key: str) -> None:
    key = _notified_store_key(account_id, month_key)
    with _exclusive_store():
        notified = _load_notified_unlocked()
        if key not in notified:
            return
        del notified[key]
        _save_notified_unlocked(notified)


def clear_monthly_notify_markers(
    *,
    account_id: str | None = None,
    month_key: str | None = None,
) -> int:
    """清除已提醒标记；返回删除的 key 数量。"""
    mk = (month_key or _month_key_bj()).strip()
    aid = (account_id or "").strip()
    with _exclusive_store():
        notified = _load_notified_unlocked()
        if aid:
            key = _notified_store_key(aid, mk)
            if key not in notified:
                return 0
            del notified[key]
            _save_notified_unlocked(notified)
            return 1
        prefix = f":{mk}"
        doomed = [k for k in notified if k.endswith(prefix)]
        for k in doomed:
            del notified[k]
        if doomed:
            _save_notified_unlocked(notified)
        return len(doomed)


def _extract_me_email(me: Any) -> str:
    if me is None:
        return ""
    for attr in ("email", "primary_email", "primaryEmail"):
        raw = getattr(me, attr, None)
        if isinstance(raw, str) and "@" in raw:
            return raw.strip().lower()
    data = getattr(me, "__dict__", None)
    if isinstance(data, dict):
        for attr in ("email", "primary_email", "primaryEmail"):
            raw = data.get(attr)
            if isinstance(raw, str) and "@" in raw:
                return raw.strip().lower()
    return ""


def bridge_login_email(*, force_refresh: bool = False) -> str:
    global _me_email_cache
    now = time.monotonic()
    cached, cached_at = _me_email_cache
    if not force_refresh and cached and now - cached_at < _me_cache_ttl_s:
        return cached
    email = ""
    try:
        from cursor_sdk import Cursor

        email = _extract_me_email(Cursor().me())
    except Exception as exc:  # noqa: BLE001
        logger.debug("读取 Cursor 桥接登录邮箱失败: %s", exc)
    _me_email_cache = (email, now)
    return email


def _resolve_account_by_active_api_key(
    store: Any,
    accounts: list[dict[str, Any]],
) -> tuple[str, str, str] | None:
    """将当前进程 CURSOR_API_KEY 映射到存了相同 Key 的用量账号。"""
    from cursor_usage_store import DEFAULT_ACCOUNT_ID

    active_key = os.environ.get("CURSOR_API_KEY", "").strip()
    if not active_key:
        return None
    matched: list[tuple[str, dict[str, Any], dict[str, str]]] = []
    for row in accounts:
        aid = str(row.get("id") or "").strip()
        if not aid:
            continue
        creds = store.get_account_credentials(aid)
        stored = (creds.get("cursorApiKey") or "").strip()
        if stored and stored == active_key:
            matched.append((aid, row, creds))
    if not matched:
        return None
    pick = matched[0]
    if len(matched) > 1:
        non_default = [item for item in matched if item[0] != DEFAULT_ACCOUNT_ID]
        if non_default:
            pick = non_default[0]
    aid, row, creds = pick
    email = (creds.get("cursorEmail") or "").strip().lower()
    label = str(row.get("label") or email or aid).strip()
    return aid, label, email


def resolve_bridge_usage_account() -> tuple[str, str, str]:
    """
    将桥接 Cursor 登录邮箱或当前 CURSOR_API_KEY 映射到用量库账号。
    返回 (account_id, label, email)；无匹配时回退首个已配置账号。
    """
    from cursor_usage_store import DEFAULT_ACCOUNT_ID, get_cursor_usage_store

    store = get_cursor_usage_store()
    accounts = store.list_accounts()
    login_email = bridge_login_email()
    if login_email:
        for row in accounts:
            aid = str(row.get("id") or "").strip()
            if not aid:
                continue
            creds = store.get_account_credentials(aid)
            cred_email = (creds.get("cursorEmail") or "").strip().lower()
            if cred_email and cred_email == login_email:
                label = str(row.get("label") or cred_email).strip()
                return aid, label, login_email
    by_key = _resolve_account_by_active_api_key(store, accounts)
    if by_key:
        return by_key
    if accounts:
        row = accounts[0]
        aid = str(row.get("id") or DEFAULT_ACCOUNT_ID).strip() or DEFAULT_ACCOUNT_ID
        creds = store.get_account_credentials(aid)
        label = str(row.get("label") or creds.get("cursorEmail") or aid).strip()
        email = (creds.get("cursorEmail") or login_email or "").strip()
        return aid, label, email
    return DEFAULT_ACCOUNT_ID, "默认账号", login_email


def fetch_account_month_requests(account_id: str) -> int | None:
    """成功返回 Cursor 网页 Included-request usage 已用次数；失败或不可用时返回 None。"""
    from cursor_usage import fetch_dashboard_included_request_usage

    aid = (account_id or "").strip()
    if not aid:
        return None
    try:
        return fetch_dashboard_included_request_usage(account_id=aid)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Included-request 用量查询异常 account=%s: %s", aid, exc)
        return None


def usage_account_public_name(*, label: str, account_id: str = "") -> str:
    """用户可见账号名（不含内部 account_id / 邮箱）。"""
    name = (label or "").strip()
    if name:
        return name
    return "未知账号"


def build_threshold_alert_message(
    *,
    account_id: str,
    label: str,
    email: str,
    requests: int,
    month_key: str,
    threshold: int,
) -> str:
    name = usage_account_public_name(label=label, account_id=account_id)
    email_line = f"邮箱：{email.strip()}\n" if (email or "").strip() else ""
    return (
        f"【Cursor 用量提醒】\n\n"
        f"账号：{name}\n"
        f"{email_line}"
        f"统计月：{month_key}\n"
        f"Included-request：{requests} 次（阈值 {threshold}）\n"
        f"请及时关注 Cursor 用量。"
    )


def _notify_super_admins(text: str) -> int:
    from web_admin_grants import list_super_admin_staff_ids
    from web_admin_notify import _can_notify_staff, send_robot_private_text

    sent = 0
    for admin_id in list_super_admin_staff_ids():
        if not _can_notify_staff(admin_id):
            continue
        try:
            send_robot_private_text(admin_id, text)
            sent += 1
        except Exception as exc:  # noqa: BLE001
            logger.warning("用量提醒私聊超管失败 admin=%s…: %s", admin_id[:12], exc)
    return sent


def maybe_notify_usage_threshold(
    *,
    account_id: str,
    label: str = "",
    email: str = "",
    requests: int,
    month_key: str | None = None,
    threshold: int = THRESHOLD,
) -> bool:
    """超阈值且本月未提醒时发送；返回 True 表示已发送。"""
    mk = month_key or _month_key_bj()
    aid = (account_id or "").strip()
    if not aid or requests <= threshold:
        return False
    if not _claim_monthly_notify(aid, mk):
        return False
    text = build_threshold_alert_message(
        account_id=aid,
        label=label,
        email=email,
        requests=requests,
        month_key=mk,
        threshold=threshold,
    )
    admins = _notify_super_admins(text)
    if admins <= 0:
        _release_monthly_notify(aid, mk)
        logger.warning(
            "Cursor 用量超阈值提醒发送失败，已回滚本月标记 account=%s month=%s requests=%s",
            aid,
            mk,
            requests,
        )
        return False
    logger.info(
        "Cursor 用量超阈值已提醒 account=%s month=%s requests=%s admins=%s",
        aid,
        mk,
        requests,
        admins,
    )
    return True


def _should_query_account(account_id: str) -> bool:
    aid = (account_id or "").strip()
    if not aid:
        return False
    now = time.monotonic()
    with _thread_lock:
        if aid in _inflight_accounts:
            return False
        last = _query_last_at.get(aid, 0.0)
        if now - last < _QUERY_COOLDOWN_S:
            return False
        _inflight_accounts.add(aid)
    return True


def _finish_query_account(account_id: str) -> None:
    aid = (account_id or "").strip()
    if not aid:
        return
    with _thread_lock:
        _query_last_at[aid] = time.monotonic()
        _inflight_accounts.discard(aid)


def _check_once() -> None:
    if _disabled():
        return
    try:
        account_id, label, email = resolve_bridge_usage_account()
    except Exception as exc:  # noqa: BLE001
        logger.debug("解析桥接用量账号失败: %s", exc)
        return
    if not _should_query_account(account_id):
        return
    try:
        requests = fetch_account_month_requests(account_id)
        if requests is None:
            return
        if not already_notified_this_month(account_id):
            maybe_notify_usage_threshold(
                account_id=account_id,
                label=label,
                email=email,
                requests=requests,
            )
        try:
            from cursor_usage_api_key_switch import maybe_auto_switch_cursor_api_key

            maybe_auto_switch_cursor_api_key(
                current_account_id=account_id,
                current_usage=requests,
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("思考时 API Key 轮换未执行: %s", exc)
    finally:
        _finish_query_account(account_id)


def spawn_maybe_check_on_thinking() -> None:
    """思考流中触发；失败静默，不阻塞 Agent。"""
    if _disabled():
        return

    def work() -> None:
        try:
            _check_once()
        except Exception as exc:  # noqa: BLE001
            logger.debug("思考时用量检查异常: %s", exc)

    threading.Thread(
        target=work,
        daemon=True,
        name="cursor-usage-threshold",
    ).start()