"""Agent 思考时检查桥接用量并在需要时轮换 API Key；仅在切换 Key 时钉钉提醒超管。"""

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
_BULK_CHECK_ACCOUNT_KEY = "__bulk_usage_alert_switch__"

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
    by_key = _resolve_account_by_active_api_key(store, accounts)
    if by_key:
        return by_key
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
    """用户可见账号名（不含内部 account_id）。"""
    name = (label or "").strip()
    if name:
        return name
    return "未知账号"


def lookup_usage_account_email(*, account_id: str = "", label: str = "") -> str:
    """按账号 id 或展示名读取已绑定 Cursor 邮箱。"""
    try:
        from cursor_usage_store import get_cursor_usage_store

        store = get_cursor_usage_store()
    except Exception as exc:  # noqa: BLE001
        logger.debug("读取用量账号邮箱失败: %s", exc)
        return ""
    aid = (account_id or "").strip()
    if aid:
        try:
            creds = store.get_account_credentials(aid)
        except Exception as exc:  # noqa: BLE001
            logger.debug("读取用量账号凭证失败 account=%s: %s", aid, exc)
            creds = {}
        email = str((creds or {}).get("cursorEmail") or "").strip()
        if email:
            return email
    want = (label or "").strip()
    if not want:
        return ""
    try:
        rows = store.list_accounts()
    except Exception as exc:  # noqa: BLE001
        logger.debug("列举用量账号失败: %s", exc)
        return ""
    for row in rows:
        if str(row.get("label") or "").strip() != want:
            continue
        rid = str(row.get("id") or "").strip()
        if not rid:
            continue
        try:
            creds = store.get_account_credentials(rid)
        except Exception as exc:  # noqa: BLE001
            logger.debug("读取用量账号凭证失败 account=%s: %s", rid, exc)
            continue
        email = str((creds or {}).get("cursorEmail") or "").strip()
        if email:
            return email
    return ""


def usage_account_alert_name(*, label: str, email: str = "") -> str:
    """切换提醒中的账号展示：姓名 + 邮箱。"""
    name = usage_account_public_name(label=label)
    addr = (email or "").strip()
    if addr and addr.lower() not in name.lower():
        return f"{name}（{addr}）"
    return name


def build_api_key_switch_alert_message(
    *,
    from_label: str,
    from_usage: int | None,
    to_label: str,
    to_usage: int | None,
    from_email: str = "",
    to_email: str = "",
    month_key: str | None = None,
) -> str:
    mk = month_key or _month_key_bj()
    prev_name = usage_account_alert_name(label=from_label, email=from_email)
    next_name = usage_account_alert_name(label=to_label, email=to_email)
    prev_req = f"{from_usage} 次" if from_usage is not None else "未能获取"
    next_req = f"{to_usage} 次" if to_usage is not None else "未能获取"
    return (
        f"【Cursor API Key 切换】\n\n"
        f"上个账号：{prev_name}，本月：{prev_req}\n"
        f"当前账号：{next_name}，本月：{next_req}\n"
        f"统计月：{mk}"
    )


def notify_api_key_switch(
    *,
    from_label: str,
    from_usage: int | None,
    to_label: str,
    to_usage: int | None,
    from_email: str = "",
    to_email: str = "",
    from_account_id: str = "",
    to_account_id: str = "",
    month_key: str | None = None,
) -> bool:
    """切换桥接 API Key 后通知超管；返回 True 表示至少成功私聊一位超管。"""
    if _disabled():
        return False
    prev_email = (from_email or "").strip() or lookup_usage_account_email(
        account_id=from_account_id,
        label=from_label,
    )
    next_email = (to_email or "").strip() or lookup_usage_account_email(
        account_id=to_account_id,
        label=to_label,
    )
    text = build_api_key_switch_alert_message(
        from_label=from_label,
        from_usage=from_usage,
        to_label=to_label,
        to_usage=to_usage,
        from_email=prev_email,
        to_email=next_email,
        month_key=month_key,
    )
    admins = _notify_super_admins(text)
    if admins <= 0:
        logger.warning(
            "Cursor API Key 切换提醒发送失败 from=%s to=%s",
            from_label,
            to_label,
        )
        return False
    logger.info(
        "Cursor API Key 切换已提醒 from=%s(%s) to=%s(%s) admins=%s",
        from_label,
        from_usage,
        to_label,
        to_usage,
        admins,
    )
    return True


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


def _usage_rows_to_map(rows: list[Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        aid = str(row.get("accountId") or "").strip()
        if aid:
            out[aid] = row
    return out


def run_usage_alerts_and_maybe_switch_api_key() -> None:
    """一次拉全账号 Included-request，按需轮换桥接 Key（切换成功时钉钉提醒）。"""
    if not _should_query_account(_BULK_CHECK_ACCOUNT_KEY):
        return
    try:
        from cursor_usage import list_accounts_included_request_usage
        from cursor_usage_api_key_switch import _included_used, maybe_auto_switch_cursor_api_key

        usage_by_id = _usage_rows_to_map(list_accounts_included_request_usage())
        if not usage_by_id:
            return

        try:
            bridge_id, _, _ = resolve_bridge_usage_account()
        except Exception as exc:  # noqa: BLE001
            logger.debug("解析桥接用量账号失败: %s", exc)
            return
        bridge_used = _included_used(usage_by_id.get(bridge_id))
        try:
            maybe_auto_switch_cursor_api_key(
                current_account_id=bridge_id,
                current_usage=bridge_used,
                usage_by_id=usage_by_id,
            )
        except Exception as exc:  # noqa: BLE001
            logger.debug("用量检查后 API Key 轮换未执行: %s", exc)
    finally:
        _finish_query_account(_BULK_CHECK_ACCOUNT_KEY)


def _check_once() -> None:
    run_usage_alerts_and_maybe_switch_api_key()


def spawn_maybe_check_on_thinking() -> None:
    """思考流中触发；失败静默，不阻塞 Agent。"""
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