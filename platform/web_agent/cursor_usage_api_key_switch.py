"""当前桥接账号 Included-request 超限时，轮换到下一个用量较低的账号 API Key。"""

from __future__ import annotations

import logging
import os
import threading
from typing import Any

logger = logging.getLogger("web-agent")

DEFAULT_LOW_WATER = 400
DEFAULT_HIGH_WATER = 480
_switch_lock = threading.Lock()


def _env_water(name: str, default: int) -> int:
    return max(1, int(os.environ.get(name, str(default)) or default))


LOW_WATER = _env_water("CURSOR_USAGE_API_KEY_SWITCH_LOW", DEFAULT_LOW_WATER)
HIGH_WATER = _env_water("CURSOR_USAGE_API_KEY_SWITCH_ABOVE", DEFAULT_HIGH_WATER)


def _disabled() -> bool:
    return os.environ.get("CURSOR_USAGE_API_KEY_SWITCH_DISABLE", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def _round_robin_account_ids(
    account_rows: list[dict[str, Any]],
    *,
    after_account_id: str,
) -> list[str]:
    ids = [str(row.get("id") or "").strip() for row in account_rows]
    ids = [x for x in ids if x]
    if not ids:
        return []
    anchor = (after_account_id or "").strip()
    if anchor not in ids:
        return ids
    idx = ids.index(anchor)
    return ids[idx + 1 :] + ids[: idx + 1]


def _usage_map() -> dict[str, dict[str, Any]]:
    from cursor_usage import list_accounts_included_request_usage

    rows = list_accounts_included_request_usage()
    out: dict[str, dict[str, Any]] = {}
    for row in rows:
        aid = str(row.get("accountId") or "").strip()
        if aid:
            out[aid] = row
    return out


def _included_used(row: dict[str, Any] | None) -> int | None:
    if not row:
        return None
    if str(row.get("includedStatus") or "") != "ok":
        return None
    try:
        return int(row.get("includedRequestsUsed"))
    except (TypeError, ValueError):
        return None


def effective_switch_limits(
    usage_by_id: dict[str, dict[str, Any]] | None = None,
) -> tuple[int, int]:
    """
    返回 (当前账号切换阈值, 目标账号用量上限 exclusive)。
    存在任一已绑 Key 且用量 < LOW_WATER 的账号时走 400 档；否则走 480 档。
    """
    from cursor_usage_store import get_cursor_usage_store

    store = get_cursor_usage_store()
    if not usage_by_id:
        usage_by_id = _usage_map()
    for row in store.list_accounts():
        aid = str(row.get("id") or "").strip()
        if not aid:
            continue
        creds = store.get_account_credentials(aid)
        if not (creds.get("cursorApiKey") or "").strip():
            continue
        used = _included_used(usage_by_id.get(aid))
        if used is not None and used < LOW_WATER:
            return LOW_WATER, LOW_WATER
    return HIGH_WATER, HIGH_WATER


def pick_next_account_under_limit(
    *,
    current_account_id: str,
    usage_by_id: dict[str, dict[str, Any]] | None = None,
    limit_exclusive: int | None = None,
) -> tuple[str, str, int] | None:
    """返回 (account_id, api_key, used)；按绑定列表顺序从当前账号之后轮询。"""
    from cursor_usage_store import get_cursor_usage_store

    store = get_cursor_usage_store()
    accounts = store.list_accounts()
    if not usage_by_id:
        usage_by_id = _usage_map()
    if limit_exclusive is None:
        limit_exclusive = effective_switch_limits(usage_by_id)[1]
    for aid in _round_robin_account_ids(accounts, after_account_id=current_account_id):
        if aid == (current_account_id or "").strip():
            continue
        creds = store.get_account_credentials(aid)
        api_key = (creds.get("cursorApiKey") or "").strip()
        if not api_key:
            continue
        used = _included_used(usage_by_id.get(aid))
        if used is None or used >= limit_exclusive:
            continue
        return aid, api_key, used
    return None


def apply_bridge_cursor_api_key(
    api_key: str,
    *,
    target_account_id: str = "",
    target_label: str = "",
) -> None:
    """写入 gateway .env.local 的 CURSOR_API_KEY，并清空内存 Agent 句柄。"""
    key = (api_key or "").strip()
    if not key:
        raise ValueError("api_key 不能为空")
    import sys
    from pathlib import Path

    gateway_dir = Path(__file__).resolve().parents[1] / "dingtalk_gateway"
    if str(gateway_dir) not in sys.path:
        sys.path.insert(0, str(gateway_dir))
    from env_loader import update_env_local
    from user_agent_pool import get_user_agent_pool

    update_env_local("CURSOR_API_KEY", key)
    get_user_agent_pool().clear_live_agents()
    label = (target_label or "").strip() or target_account_id or "?"
    logger.info(
        "已切换桥接 CURSOR_API_KEY 至账号 %s（%s）",
        label,
        (target_account_id or "").strip() or "-",
    )


def manual_switch_cursor_api_key(account_id: str) -> dict[str, Any]:
    """手动将桥接 CURSOR_API_KEY 切到指定用量账号。"""
    aid = (account_id or "").strip()
    if not aid:
        raise ValueError("accountId 不能为空")
    with _switch_lock:
        from cursor_usage_store import get_cursor_usage_store

        store = get_cursor_usage_store()
        creds = store.get_account_credentials(aid)
        api_key = (creds.get("cursorApiKey") or "").strip()
        if not api_key:
            raise ValueError("该账号未配置 Cursor API Key")
        label = aid
        for row in store.list_accounts():
            if str(row.get("id") or "").strip() == aid:
                label = str(row.get("label") or aid).strip()
                break
        active_key = os.environ.get("CURSOR_API_KEY", "").strip()
        if active_key == api_key:
            return {"accountId": aid, "label": label, "alreadyActive": True}
        apply_bridge_cursor_api_key(
            api_key,
            target_account_id=aid,
            target_label=label,
        )
        return {"accountId": aid, "label": label, "alreadyActive": False}


def maybe_auto_switch_cursor_api_key(
    *,
    current_account_id: str = "",
    current_usage: int | None = None,
) -> dict[str, Any] | None:
    """
    用量超过有效阈值时轮换 Key：优先 400（另有账号 <400）；全员 ≥400 时用 480。
    成功返回摘要 dict；无需切换或失败返回 None。
    """
    if _disabled():
        return None
    with _switch_lock:
        try:
            from cursor_usage_threshold_notify import (
                fetch_account_month_requests,
                resolve_bridge_usage_account,
            )

            aid, label, _email = resolve_bridge_usage_account()
            if (current_account_id or "").strip():
                aid = (current_account_id or "").strip()
            used = current_usage
            if used is None:
                used = fetch_account_month_requests(aid)
            usage_by_id = _usage_map()
            switch_above, pick_under = effective_switch_limits(usage_by_id)
            if used is None or used <= switch_above:
                return None
            picked = pick_next_account_under_limit(
                current_account_id=aid,
                usage_by_id=usage_by_id,
                limit_exclusive=pick_under,
            )
            if picked is None:
                logger.warning(
                    "Included-request 已 %s（>%s），无可用账号（用量<%s 且已绑 Key）",
                    used,
                    switch_above,
                    pick_under,
                )
                return None
            from cursor_usage_store import get_cursor_usage_store

            active_key = os.environ.get("CURSOR_API_KEY", "").strip()
            store = get_cursor_usage_store()
            store_labels = {
                str(r.get("id") or ""): str(r.get("label") or "") for r in store.list_accounts()
            }
            next_id, api_key, next_used = picked
            next_label = store_labels.get(next_id, next_id)
            if active_key and active_key == api_key:
                alt = pick_next_account_under_limit(
                    current_account_id=next_id,
                    usage_by_id=usage_by_id,
                    limit_exclusive=pick_under,
                )
                if alt is None:
                    logger.warning(
                        "Included-request 已 %s，仅找到与当前相同的 API Key，无法轮换",
                        used,
                    )
                    return None
                next_id, api_key, next_used = alt
                next_label = store_labels.get(next_id, next_id)
                if active_key == api_key:
                    return None
            apply_bridge_cursor_api_key(
                api_key,
                target_account_id=next_id,
                target_label=next_label,
            )
            return {
                "fromAccountId": aid,
                "fromLabel": label,
                "fromUsage": used,
                "toAccountId": next_id,
                "toLabel": next_label,
                "toUsage": next_used,
                "switchTier": "low" if switch_above <= LOW_WATER else "high",
                "switchAbove": switch_above,
                "pickUnder": pick_under,
            }
        except Exception as exc:  # noqa: BLE001
            logger.warning("自动切换 Cursor API Key 失败: %s", exc)
            return None


def spawn_maybe_auto_switch_on_thinking() -> None:
    """思考流后台触发，不阻塞 Agent。"""
    if _disabled():
        return

    def work() -> None:
        try:
            maybe_auto_switch_cursor_api_key()
        except Exception as exc:  # noqa: BLE001
            logger.debug("思考时 API Key 轮换异常: %s", exc)

    threading.Thread(
        target=work,
        daemon=True,
        name="cursor-usage-api-key-switch",
    ).start()