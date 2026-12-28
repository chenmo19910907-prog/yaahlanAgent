"""当前桥接账号 Included-request 达到阶梯阈值时，轮换到下一个未达该档的账号 API Key。"""

from __future__ import annotations

import logging
import os
import threading
from typing import Any

logger = logging.getLogger("web-agent")

DEFAULT_STEP_SIZE = 100
DEFAULT_MAX_STEP = 400
DEFAULT_HIGH_WATER = 480
LAST_SWITCH_NAME = "cursor_api_key_last_switch.json"
_switch_lock = threading.Lock()


def _env_water(name: str, default: int) -> int:
    return max(1, int(os.environ.get(name, str(default)) or default))


STEP_SIZE = _env_water("CURSOR_USAGE_API_KEY_SWITCH_STEP", DEFAULT_STEP_SIZE)
# 100/200/300/400 阶梯上限；CURSOR_USAGE_API_KEY_SWITCH_LOW 兼容旧名
MAX_STEP = _env_water(
    "CURSOR_USAGE_API_KEY_SWITCH_MAX_STEP",
    _env_water("CURSOR_USAGE_API_KEY_SWITCH_LOW", DEFAULT_MAX_STEP),
)
HIGH_WATER = _env_water("CURSOR_USAGE_API_KEY_SWITCH_ABOVE", DEFAULT_HIGH_WATER)
# 兼容旧测试/引用：低水位即 400 档上限
LOW_WATER = MAX_STEP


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


def switch_step_thresholds() -> list[int]:
    """100/200/…/MAX_STEP 阶梯；MAX_STEP 小于 STEP 时仍保留 MAX_STEP 一档。"""
    step = max(1, int(STEP_SIZE))
    cap = max(1, int(MAX_STEP))
    out: list[int] = []
    n = step
    while n < cap:
        out.append(n)
        n += step
    out.append(cap)
    return out


def _bound_key_usages(
    usage_by_id: dict[str, dict[str, Any]],
) -> list[int]:
    from cursor_usage_store import get_cursor_usage_store

    store = get_cursor_usage_store()
    used_list: list[int] = []
    for row in store.list_accounts():
        aid = str(row.get("id") or "").strip()
        if not aid:
            continue
        creds = store.get_account_credentials(aid)
        if not (creds.get("cursorApiKey") or "").strip():
            continue
        used = _included_used(usage_by_id.get(aid))
        if used is not None:
            used_list.append(used)
    return used_list


def effective_switch_limits(
    usage_by_id: dict[str, dict[str, Any]] | None = None,
) -> tuple[int, int]:
    """
    返回 (当前账号切换阈值, 目标账号用量上限 exclusive)。
    按 100→200→300→400 取「仍有已绑 Key 账号未达该档」的最低档；
    全员已达 400 后改走 480 档。
    """
    if not usage_by_id:
        usage_by_id = _usage_map()
    used_list = _bound_key_usages(usage_by_id)
    for step in switch_step_thresholds():
        if any(used < step for used in used_list):
            return step, step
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


def _last_switch_path():
    from pathlib import Path

    try:
        from web_session_store import resolve_web_agent_data_dir

        return resolve_web_agent_data_dir() / LAST_SWITCH_NAME
    except Exception:  # noqa: BLE001
        return Path(__file__).resolve().parent / "data" / LAST_SWITCH_NAME


def mark_api_key_switched(*, from_account_id: str = "", to_account_id: str = "") -> None:
    """记录最近一次桥接账号切换，供本轮思考消耗跳过跨账号差值。"""
    import json
    import time

    path = _last_switch_path()
    payload = {
        "ts": time.time(),
        "fromAccountId": (from_account_id or "").strip(),
        "toAccountId": (to_account_id or "").strip(),
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    except OSError as exc:
        logger.debug("写入 API Key 切换时间失败: %s", exc)


def last_api_key_switch_ts() -> float:
    """最近一次桥接账号切换的 unix 时间；无记录返回 0。"""
    import json

    path = _last_switch_path()
    if not path.is_file():
        return 0.0
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, TypeError, ValueError):
        return 0.0
    if not isinstance(data, dict):
        return 0.0
    try:
        return float(data.get("ts") or 0.0)
    except (TypeError, ValueError):
        return 0.0


def apply_bridge_cursor_api_key(
    api_key: str,
    *,
    target_account_id: str = "",
    target_label: str = "",
    from_account_id: str = "",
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
    mark_api_key_switched(
        from_account_id=from_account_id,
        to_account_id=target_account_id,
    )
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
        from cursor_usage_threshold_notify import (
            fetch_account_month_requests,
            notify_api_key_switch,
            resolve_bridge_usage_account,
        )

        from_id, from_label, from_email = resolve_bridge_usage_account()
        from_usage = fetch_account_month_requests(from_id)
        to_usage = fetch_account_month_requests(aid)
        to_email = (creds.get("cursorEmail") or "").strip()
        apply_bridge_cursor_api_key(
            api_key,
            target_account_id=aid,
            target_label=label,
            from_account_id=from_id,
        )
        notify_api_key_switch(
            from_label=from_label,
            from_usage=from_usage,
            from_email=from_email,
            from_account_id=from_id,
            to_label=label,
            to_usage=to_usage,
            to_email=to_email,
            to_account_id=aid,
        )
        return {"accountId": aid, "label": label, "alreadyActive": False}


def maybe_auto_switch_cursor_api_key(
    *,
    current_account_id: str = "",
    current_usage: int | None = None,
    usage_by_id: dict[str, dict[str, Any]] | None = None,
) -> dict[str, Any] | None:
    """
    当前账号达到有效阶梯时轮换 Key：优先切到未达该档的账号；
    全员达 100 后再用到 200，以此类推至 400；全员超过 400 后达到 480 再切。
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

            aid, label, from_email = resolve_bridge_usage_account()
            if (current_account_id or "").strip():
                aid = (current_account_id or "").strip()
            usage_map = usage_by_id
            used = current_usage
            if used is None and usage_map is not None:
                used = _included_used(usage_map.get(aid))
            if used is None:
                used = fetch_account_month_requests(aid)
            if used is None:
                if usage_map is None:
                    usage_map = _usage_map()
                used = _included_used(usage_map.get(aid))
            first_step = switch_step_thresholds()[0]
            if used is not None and used < first_step:
                return None
            if usage_map is None:
                usage_map = _usage_map()
            usage_by_id = usage_map
            switch_above, pick_under = effective_switch_limits(usage_by_id)
            if used is None or used < switch_above:
                return None
            picked = pick_next_account_under_limit(
                current_account_id=aid,
                usage_by_id=usage_by_id,
                limit_exclusive=pick_under,
            )
            if picked is None:
                logger.warning(
                    "Included-request 已 %s（≥%s），无可用账号（用量<%s 且已绑 Key）",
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
            next_email = (
                store.get_account_credentials(next_id).get("cursorEmail") or ""
            ).strip()
            if (current_account_id or "").strip():
                from_email = (
                    store.get_account_credentials(aid).get("cursorEmail") or from_email or ""
                ).strip()
            apply_bridge_cursor_api_key(
                api_key,
                target_account_id=next_id,
                target_label=next_label,
                from_account_id=aid,
            )
            try:
                from cursor_usage_threshold_notify import notify_api_key_switch

                notify_api_key_switch(
                    from_label=label,
                    from_usage=used,
                    from_email=from_email,
                    from_account_id=aid,
                    to_label=next_label,
                    to_usage=next_used,
                    to_email=next_email,
                    to_account_id=next_id,
                )
            except Exception as exc:  # noqa: BLE001
                logger.debug("切换后钉钉提醒未发送: %s", exc)
            return {
                "fromAccountId": aid,
                "fromLabel": label,
                "fromUsage": used,
                "toAccountId": next_id,
                "toLabel": next_label,
                "toUsage": next_used,
                "switchTier": "high" if switch_above >= HIGH_WATER else str(switch_above),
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