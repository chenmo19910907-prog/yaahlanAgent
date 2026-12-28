"""操作记录：解析 registry 命令并重跑（跳过 Agent）。"""

from __future__ import annotations

import json
import os
import re
import sys
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

WEB_AGENT_DIR = Path(__file__).resolve().parent
REPO_ROOT = WEB_AGENT_DIR.parents[1]
_MCP_DIR = REPO_ROOT / "platform" / "mcp"
if str(_MCP_DIR) not in sys.path:
    sys.path.insert(0, str(_MCP_DIR))

from catalog import (  # noqa: E402
    Capability,
    build_capability_argv,
    extract_parameters,
    get_capability,
    get_module,
    load_catalog,
)
from runner import run_argv  # noqa: E402

from admin_call_labels import _admin_operation_name_for_path  # noqa: E402
from web_agent_audit_context import (  # noqa: E402
    BATCH_KEY_ENV,
    CALLER_NAME_ENV,
    CALLER_STAFF_ENV,
    RUN_ID_ENV,
)
from web_moa_call_log import (  # noqa: E402
    _clean_user_id_token,
    _load_entries,
    _lookup_moa_template_url_method,
    _method_operation_name,
    _parse_param_labels_from_description,
    _parse_params_summary,
    _primary_user_id,
    collapse_batch_params_summary,
    format_operation_display,
    format_moa_interface_display,
    record_tool_call,
)

_PROMPT_PLACEHOLDER_RE = re.compile(r"<([^>|]+)(?:\|([^>]+))?>")

_TEMPLATE_JSON_RE = re.compile(r"MOA/templates/([^`\s]+\.json)")
_METHOD_IN_COMMAND_RE = re.compile(r"--method\s+(\S+)")
_CAMEL_TO_KEBAB_RE = re.compile(r"([a-z0-9])([A-Z])")
_METHOD_WITH_SERVICE_URL_RE = re.compile(
    r"^([a-zA-Z][a-zA-Z0-9_]*)\s*[（(]\s*(/service/[^）)]+)\s*[）)]\s*$"
)
_DIAMOND_PROVIDE_OP_RE = re.compile(
    r"给\s*(\d{6,12})\s*(?:发|增加)\s*([\d.]+)\s*(万)?\s*钻石",
    re.I,
)


def _normalize_entry_http_fields(
    entry: dict[str, Any],
) -> tuple[str, str]:
    meth = str(entry.get("method") or "").strip()
    svc = str(entry.get("serviceUrl") or "").strip()
    m = _METHOD_WITH_SERVICE_URL_RE.match(meth)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    if not svc:
        iface = str(entry.get("moaInterface") or "").strip()
        m2 = _METHOD_WITH_SERVICE_URL_RE.match(iface)
        if m2:
            return m2.group(1).strip(), m2.group(2).strip()
    return meth, svc


def _find_inferred_moa_capability(
    caps: list[Capability], entry: dict[str, Any]
) -> Capability | None:
    op = str(entry.get("operation") or "").strip()
    is_agent_turn = str(entry.get("operationKey") or "").startswith("agent-turn#")
    if not is_agent_turn and not op:
        return None
    if not is_agent_turn and "钻石" not in op and "风控" not in op:
        return None
    if "钻石" in op:
        provide = [c for c in caps if c.module_id == "moa" and c.name == "钻石-发放"]
        if len(provide) == 1:
            return provide[0]
    account = str(entry.get("accountSummary") or "").strip()
    if "风控" in op and account.isdigit():
        release = [
            c
            for c in caps
            if c.module_id == "risk"
            and c.id in ("release_recharge_risk", "release_activity_risk")
        ]
        if len(release) == 1:
            return release[0]
    return None


def _admin_path_api_tail(service_url: str) -> str:
    raw = (service_url or "").strip()
    if not raw:
        return ""
    if "://" in raw:
        raw = urlparse(raw).path or raw
    raw = raw.rstrip("/")
    return raw.rsplit("/", 1)[-1] if raw else ""


def _camel_tail_to_cli_flag(tail: str) -> str:
    if not tail:
        return ""
    kebab = _CAMEL_TO_KEBAB_RE.sub(r"\1-\2", tail).lower()
    return f"--{kebab}"


def _online_admin_registry_name(test_admin_registry_name: str) -> str:
    name = (test_admin_registry_name or "").strip()
    if name.startswith("用户-"):
        return f"Admin-{name[3:]}"
    return ""


_BATCH_OP_PREFIX_RE = re.compile(r"^(?:\d{6,11}\s+等\s+\d+\s*个账号\s+)?批量\s+\d+\s*项\s*·\s*")
_RISK_OP_PREFIX_RE = re.compile(r"^风控\s+")


def _strip_batch_operation_prefix(op: str) -> str:
    text = (op or "").strip()
    if not text:
        return ""
    text = _BATCH_OP_PREFIX_RE.sub("", text).strip()
    return text


def _prepend_unique_name(names: list[str], name: str) -> None:
    label = (name or "").strip()
    if not label:
        return
    names[:] = [label] + [n for n in names if n != label]


def _operation_name_variants(op: str, *, module_ids: list[str]) -> list[str]:
    o = _strip_batch_operation_prefix(op)
    if not o:
        return []
    variants: list[str] = []
    if _RISK_OP_PREFIX_RE.match(o):
        variants.append(_RISK_OP_PREFIX_RE.sub("", o).strip())
    if o.startswith("Admin /"):
        path = o[len("Admin ") :].strip()
        named = _admin_operation_name_for_path(path)
        if named:
            variants.append(named)
            if "online" in module_ids:
                online_name = _online_admin_registry_name(named)
                if online_name:
                    variants.append(online_name)
    if "online" in module_ids or "admin" in module_ids:
        if o.startswith("Admin 用户-"):
            variants.append(f"Admin-{o[len('Admin 用户-') :]}")
        m = re.match(r"^Admin\s+(.+)$", o)
        if m:
            rest = m.group(1).strip()
            if rest and not rest.startswith("/"):
                variants.append(rest)
                mapped = _online_admin_registry_name(rest)
                if mapped:
                    variants.append(mapped)
    return variants


def _capability_matches_admin_service_url(cap: Capability, service_url: str) -> bool:
    tail = _admin_path_api_tail(service_url)
    if not tail:
        return False
    if tail in (cap.description or ""):
        return True
    flag = _camel_tail_to_cli_flag(tail)
    return bool(flag and flag in (cap.command or ""))


def _module_ids_for_entry(entry: dict[str, Any]) -> list[str]:
    env = str(entry.get("environment") or "test").strip().lower()
    src = str(entry.get("source") or "moa").strip().lower()
    ids: list[str] = []
    if src == "risk":
        ids.append("risk")
    elif src == "admin":
        if env == "online":
            ids.extend(["online", "admin"])
        else:
            ids.append("admin")
    elif src == "moa":
        if env == "online":
            ids.append("online")
        ids.extend(["moa", "moa-generative"])
    else:
        fallback = {"moa": "moa", "admin": "admin", "risk": "risk"}.get(src, "")
        if fallback:
            ids.append(fallback)
    seen: set[str] = set()
    ordered: list[str] = []
    for mid in ids:
        if mid and mid not in seen:
            seen.add(mid)
            ordered.append(mid)
    return ordered


def _module_id_for_entry(entry: dict[str, Any]) -> str:
    mids = _module_ids_for_entry(entry)
    return mids[0] if mids else ""


_RISK_REGISTRY_ID_ALIASES = {
    "risk_menu_operate": "generic_menu_operate",
}


def _risk_registry_id_from_entry(entry: dict[str, Any]) -> str:
    svc = str(entry.get("serviceUrl") or "").strip()
    if svc.startswith("/risk/"):
        tail = svc[len("/risk/") :].strip("/")
        if tail:
            return _RISK_REGISTRY_ID_ALIASES.get(tail, tail)
    iface = str(entry.get("moaInterface") or "").strip()
    m = re.match(r"^风控\s*[·.]\s*(\S+)\s*$", iface)
    if m:
        return m.group(1).strip()
    op_key = str(entry.get("operationKey") or "")
    m = re.match(r"^risk#/risk/([^#]+)#", op_key)
    if m:
        return m.group(1).strip()
    return ""


def _find_risk_capability(caps: list[Capability], entry: dict[str, Any]) -> Capability | None:
    rid = _risk_registry_id_from_entry(entry)
    if not rid:
        return None
    matches = [c for c in caps if c.id == rid]
    if len(matches) == 1:
        return matches[0]
    if matches:
        return _disambiguate(matches, entry)
    cli_flag = f"--{rid.replace('_', '-')}"
    flag_matches = [c for c in caps if cli_flag in (c.command or "")]
    if len(flag_matches) == 1:
        return flag_matches[0]
    if flag_matches:
        return _disambiguate(flag_matches, entry)
    return None


def _capabilities_for_module(module_id: str) -> list[Capability]:
    _, caps = load_catalog()
    return [c for c in caps.values() if c.module_id == module_id]


def _caps_by_module_index() -> dict[str, list[Capability]]:
    _, caps = load_catalog()
    index: dict[str, list[Capability]] = {}
    for cap in caps.values():
        index.setdefault(cap.module_id, []).append(cap)
    return index


def _capabilities_for_entry(
    entry: dict[str, Any],
    *,
    caps_by_module: dict[str, list[Capability]] | None = None,
) -> list[Capability]:
    module_ids = _module_ids_for_entry(entry)
    if not module_ids:
        return []
    if caps_by_module is not None:
        out: list[Capability] = []
        for mid in module_ids:
            out.extend(caps_by_module.get(mid, ()))
        return out
    _, caps = load_catalog()
    return [c for c in caps.values() if c.module_id in module_ids]


def _capability_matches_moa_service_url(cap: Capability, service_url: str, method: str) -> bool:
    svc = (service_url or "").strip()
    meth = (method or "").strip()
    if not svc:
        return False
    command = cap.command or ""
    if svc in command and (not meth or meth in command or f"--method {meth}" in command):
        return True
    tail = svc.rstrip("/").rsplit("/", 1)[-1]
    desc = cap.description or ""
    if tail and meth:
        return tail in desc and meth in desc
    return False


def _find_generative_capability(caps: list[Capability], entry: dict[str, Any]) -> Capability | None:
    svc = str(entry.get("serviceUrl") or "").strip()
    meth = str(entry.get("method") or "").strip()
    op = _strip_batch_operation_prefix(str(entry.get("operation") or ""))
    if op.startswith("生成式MOA-"):
        matches = [c for c in caps if c.name == op]
        if len(matches) == 1:
            return matches[0]
        if matches:
            return _disambiguate(matches, entry)
    gen_caps = [c for c in caps if c.module_id == "moa-generative"]
    if not gen_caps:
        return None
    if svc and meth:
        url_matches = [c for c in gen_caps if _capability_matches_moa_service_url(c, svc, meth)]
        if len(url_matches) == 1:
            return url_matches[0]
        if url_matches:
            return _disambiguate(url_matches, entry)
    if meth:
        method_matches = [c for c in gen_caps if _capability_matches_method(c, meth)]
        if method_matches:
            picked = _disambiguate(method_matches, entry)
            if picked:
                return picked
    if svc and meth and svc.startswith("/service/"):
        fallback = [c for c in gen_caps if c.id == "moa_generative_workflow_run"]
        if fallback:
            return fallback[0]
    return None


def _capability_matches_method(cap: Capability, method: str) -> bool:
    meth = (method or "").strip()
    if not meth:
        return False
    command = cap.command or ""
    if _METHOD_IN_COMMAND_RE.search(command):
        for m in _METHOD_IN_COMMAND_RE.finditer(command):
            if m.group(1).strip() == meth:
                return True
    tpl_m = _TEMPLATE_JSON_RE.search(command)
    if tpl_m:
        _, tpl_method = _lookup_moa_template_url_method(tpl_m.group(1))
        if tpl_method == meth:
            return True
    desc = cap.description or ""
    return bool(re.search(rf"(?<![\w.-]){re.escape(meth)}(?![\w.-])", desc))


def _disambiguate(matches: list[Capability], entry: dict[str, Any]) -> Capability | None:
    if not matches:
        return None
    if len(matches) == 1:
        return matches[0]
    svc = str(entry.get("serviceUrl") or "")
    meth = str(entry.get("method") or "")
    if meth.upper() in ("POST", "GET", "PUT", "DELETE", "PATCH"):
        meth = ""
    if svc or meth:
        narrowed = [
            c
            for c in matches
            if (not svc or svc in c.command) and (not meth or meth in c.command)
        ]
        if len(narrowed) == 1:
            return narrowed[0]
        if narrowed:
            matches = narrowed
    if svc:
        desc_hits = [
            c
            for c in matches
            if svc in (c.description or "") or svc.rsplit("/", 1)[-1] in (c.description or "")
        ]
        if len(desc_hits) == 1:
            return desc_hits[0]
        if desc_hits:
            matches = desc_hits
    if meth:
        method_hits = [c for c in matches if _capability_matches_method(c, meth)]
        if len(method_hits) == 1:
            return method_hits[0]
        if method_hits:
            matches = method_hits
    non_deprecated = [c for c in matches if "弃用" not in (c.description or "")]
    if len(non_deprecated) == 1:
        return non_deprecated[0]
    if non_deprecated:
        matches = non_deprecated
    return matches[0]


def find_capability_for_entry(
    entry: dict[str, Any],
    *,
    caps_by_module: dict[str, list[Capability]] | None = None,
) -> Capability | None:
    module_ids = _module_ids_for_entry(entry)
    if not module_ids:
        return None
    caps = _capabilities_for_entry(entry, caps_by_module=caps_by_module)
    if not caps:
        return None

    meth, svc = _normalize_entry_http_fields(entry)
    norm_entry = dict(entry)
    if meth:
        norm_entry["method"] = meth
    if svc:
        norm_entry["serviceUrl"] = svc
    op = _strip_batch_operation_prefix(str(entry.get("operation") or ""))
    src = str(entry.get("source") or "moa").strip().lower()
    names: list[str] = []
    if op:
        names.append(op)
        for variant in _operation_name_variants(op, module_ids=module_ids):
            if variant not in names:
                names.append(variant)
    if meth and meth != "POST":
        reg_name = _method_operation_name(meth)
        if reg_name and reg_name not in names:
            names.append(reg_name)
    if src == "admin":
        path_name = _admin_operation_name_for_path(str(norm_entry.get("serviceUrl") or ""))
        if path_name:
            _prepend_unique_name(names, path_name)
        if "online" in module_ids and path_name:
            online_name = _online_admin_registry_name(path_name)
            if online_name:
                _prepend_unique_name(names, online_name)

    for mid in module_ids:
        mod_caps = [c for c in caps if c.module_id == mid]
        for name in names:
            matches = [c for c in mod_caps if c.name == name]
            if matches:
                picked = _disambiguate(matches, norm_entry)
                if picked:
                    return picked

    if not svc:
        svc = str(norm_entry.get("serviceUrl") or "").strip()
    if svc and meth and meth != "POST":
        url_matches = [c for c in caps if svc in c.command and meth in c.command]
        if len(url_matches) == 1:
            return url_matches[0]
        if url_matches:
            return _disambiguate(url_matches, norm_entry)
    if meth and meth != "POST":
        method_matches = [c for c in caps if _capability_matches_method(c, meth)]
        if method_matches:
            picked = _disambiguate(method_matches, norm_entry)
            if picked:
                return picked
    if svc and src == "admin":
        admin_url_matches = [c for c in caps if _capability_matches_admin_service_url(c, svc)]
        if len(admin_url_matches) == 1:
            return admin_url_matches[0]
        if admin_url_matches:
            picked = _disambiguate(admin_url_matches, norm_entry)
            if picked:
                return picked
    if src == "moa":
        picked = _find_generative_capability(caps, norm_entry)
        if picked:
            return picked
    if src == "risk":
        picked = _find_risk_capability(caps, norm_entry)
        if picked:
            return picked
    if src == "moa":
        picked = _find_inferred_moa_capability(caps, norm_entry)
        if picked:
            return picked
    return None


def _raw_params_from_entry(entry: dict[str, Any]) -> dict[str, str]:
    """重跑只取首个账号：批量/多段 paramsSummary 折叠为单账号参数。"""
    params_summary = str(entry.get("paramsSummary") or "")
    account = str(entry.get("accountSummary") or "").strip()
    method = str(entry.get("method") or "")
    call_count = max(int(entry.get("callCount") or 1), 1)
    if call_count > 1:
        params_summary = collapse_batch_params_summary(
            params_summary,
            method=method,
            call_count=call_count,
            account_summary=account,
        )
    raw = dict(_parse_params_summary(params_summary))
    uid = _primary_user_id(params=raw, account_summary=account)
    if not uid and raw.get("1"):
        uid = _clean_user_id_token(str(raw.get("1") or ""))
    if uid:
        raw["userId"] = uid
        if raw.get("1") and _clean_user_id_token(str(raw["1"])) == uid:
            raw.pop("1", None)
    return raw


def _canonical_param_key(name: str) -> str:
    return (name or "").split("|")[0].strip()


def _capability_param_maps(
    cap: Capability,
) -> tuple[dict[str, str], dict[str, str]]:
    """别名 → registry 占位主键；占位主键 → 展示标签（中文等）。"""
    alias_to_canon: dict[str, str] = {}
    canon_to_label: dict[str, str] = {}
    placeholders = extract_parameters(cap.command)
    for ph in placeholders:
        keys = [k.strip() for k in ph.split("|") if k.strip()]
        if not keys:
            continue
        canon = keys[0]
        for k in keys:
            alias_to_canon[k] = canon

    for prompt in cap.prompts or []:
        for match in _PROMPT_PLACEHOLDER_RE.finditer(str(prompt)):
            key = match.group(1).strip()
            label = (match.group(2) or "").strip()
            if not key:
                continue
            canon = _canonical_param_key(key)
            alias_to_canon[key] = canon
            alias_to_canon[canon] = canon
            if label and label != canon:
                alias_to_canon[label] = canon
                canon_to_label.setdefault(canon, label)

    desc_labels = _parse_param_labels_from_description(cap.description or "")
    for idx, label in enumerate(desc_labels):
        label = label.strip()
        if not label or idx >= len(placeholders):
            continue
        canon = _canonical_param_key(placeholders[idx])
        alias_to_canon[label] = canon
        if label != canon:
            canon_to_label.setdefault(canon, label)

    command = cap.command or ""
    if "<assetId>" in command and "device-asset" in command:
        alias_to_canon.setdefault("device", "assetId")
        alias_to_canon.setdefault("deviceName", "assetId")

    return alias_to_canon, canon_to_label


def _normalize_raw_params(raw: dict[str, str], cap: Capability | None) -> dict[str, str]:
    if not cap:
        return dict(raw)
    alias_to_canon, _ = _capability_param_maps(cap)
    out: dict[str, str] = {}
    for key, val in raw.items():
        k = str(key or "").strip()
        v = str(val if val is not None else "").strip()
        if not k:
            continue
        canon = alias_to_canon.get(k, _canonical_param_key(k))
        if v and not out.get(canon):
            out[canon] = v
        elif v:
            out[canon] = v
    return out


def _lookup_param_value(
    raw: dict[str, str],
    ph: str,
    alias_to_canon: dict[str, str],
) -> str:
    keys = [k.strip() for k in ph.split("|") if k.strip()]
    for k in keys:
        if raw.get(k):
            return raw[k]
    canon = keys[0] if keys else _canonical_param_key(ph)
    for key, val in raw.items():
        if not val:
            continue
        if alias_to_canon.get(key.strip()) == canon:
            return val
    if "userId" in keys:
        return raw.get("userId") or raw.get("userid") or raw.get("momoId") or ""
    return ""


def _merged_replay_params(
    entry: dict[str, Any],
    cap: Capability | None,
    params_rows: list[dict[str, Any]],
) -> dict[str, str]:
    base = _normalize_raw_params(_raw_params_from_entry(entry), cap)
    edited = _params_dict_from_rows(params_rows)
    for key, val in edited.items():
        if val.strip():
            base[key] = val
    return base


def params_rows_for_entry(entry: dict[str, Any], cap: Capability | None) -> list[dict[str, str]]:
    raw = _normalize_raw_params(_raw_params_from_entry(entry), cap)
    rows: list[dict[str, str]] = []
    seen: set[str] = set()

    if cap:
        alias_to_canon, canon_to_label = _capability_param_maps(cap)
        for ph in extract_parameters(cap.command):
            keys = [k.strip() for k in ph.split("|") if k.strip()]
            val = _lookup_param_value(raw, ph, alias_to_canon)
            row_key = keys[0] if keys else _canonical_param_key(ph)
            if row_key in seen:
                continue
            seen.add(row_key)
            label = canon_to_label.get(row_key) or row_key
            placeholder = (canon_to_label.get(row_key) or label or row_key).strip()
            rows.append(
                {
                    "key": row_key,
                    "label": label,
                    "value": val,
                    "placeholder": placeholder,
                    "editable": True,
                }
            )
        return _decorate_replay_rows(cap, rows)

    for key, val in raw.items():
        if key in seen:
            continue
        seen.add(key)
        rows.append({"key": key, "label": key, "value": val, "placeholder": "", "editable": True})
    return _decorate_replay_rows(cap, rows)


_ADMIN_VIP_TRY_CAPABILITY_ID = "admin_vip_try_dispatch"


def _is_admin_vip_try_capability(cap: Capability | None) -> bool:
    return bool(cap and cap.module_id == "admin" and cap.id == _ADMIN_VIP_TRY_CAPABILITY_ID)


def _replay_environment_for_cap(cap: Capability | None, default_env: str) -> str:
    if _is_admin_vip_try_capability(cap):
        return "online"
    return default_env


def _decorate_replay_rows(
    cap: Capability | None,
    rows: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not _is_admin_vip_try_capability(cap):
        return rows
    from admin_vip_try_user_ids_store import (
        load_admin_vip_try_user_ids,
        load_admin_vip_try_user_options,
    )

    allowed = load_admin_vip_try_user_ids()
    allowed_set = set(allowed)
    option_rows = load_admin_vip_try_user_options()
    out: list[dict[str, Any]] = []
    for row in rows:
        key = str(row.get("key") or "").strip()
        if key in {"dayNum", "vip-try-day-num", "daynum"}:
            continue
        item = dict(row)
        if key in {"userId", "vip-try-user-id", "userid"}:
            item["widget"] = "select"
            item["options"] = list(option_rows)
            item["placeholder"] = "请选择已录入 userId"
            val = str(item.get("value") or "").strip()
            item["value"] = val if val in allowed_set else ""
        elif key in {"level", "vip-try-level"}:
            item["widget"] = "number"
            item["min"] = 1
            item["max"] = 10
            item["placeholder"] = "1-10"
        out.append(item)
    return out


def _validate_admin_vip_try_replay_params(cap: Capability, raw: dict[str, str]) -> None:
    if not _is_admin_vip_try_capability(cap):
        return
    from admin_vip_try_user_ids_store import is_allowed_admin_vip_try_user_id

    normalized = _normalize_raw_params(raw, cap)
    user_id = (
        normalized.get("userId")
        or normalized.get("vip-try-user-id")
        or raw.get("userId")
        or ""
    ).strip()
    if not is_allowed_admin_vip_try_user_id(user_id):
        raise ValueError("userId 只能从已录入列表中选择")
    level_raw = (
        normalized.get("level")
        or normalized.get("vip-try-level")
        or raw.get("level")
        or ""
    ).strip()
    try:
        level = int(level_raw)
    except (TypeError, ValueError) as exc:
        raise ValueError("VIP 等级须为 1-10") from exc
    if not 1 <= level <= 10:
        raise ValueError("VIP 等级须为 1-10")


def _params_dict_from_rows(rows: list[dict[str, Any]]) -> dict[str, str]:
    out: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        key = str(row.get("key") or "").strip()
        val = str(row.get("value") if row.get("value") is not None else "").strip()
        if key:
            out[key] = val
    return out


def _build_substitute_params(cap: Capability, raw: dict[str, str]) -> dict[str, str]:
    normalized = _normalize_raw_params(raw, cap)
    alias_to_canon, _ = _capability_param_maps(cap)
    out: dict[str, str] = {}
    for ph in extract_parameters(cap.command):
        val = _lookup_param_value(normalized, ph, alias_to_canon)
        if not val and "userId" in ph:
            val = normalized.get("thirdUid") or ""
        if not val:
            keys = [k.strip() for k in ph.split("|") if k.strip()]
            raise ValueError(f"缺少参数：{keys[0] if keys else ph}")
        out[ph] = val
    return out


def _subprocess_env_for_audit(
    *,
    batch_key: str,
    run_id: str,
    operator_staff_id: str,
    operator_name: str,
) -> dict[str, str]:
    env = os.environ.copy()
    env[BATCH_KEY_ENV] = batch_key
    env[RUN_ID_ENV] = run_id
    env[CALLER_STAFF_ENV] = operator_staff_id
    env[CALLER_NAME_ENV] = operator_name
    env["WEB_AGENT_DIRECT_CAP"] = "1"
    return env


def _format_replay_params_summary(
    raw: dict[str, str],
    cap: Capability | None,
    entry: dict[str, Any],
) -> str:
    if not raw:
        return str(entry.get("paramsSummary") or "")
    _, canon_to_label = _capability_param_maps(cap) if cap else ({}, {})
    parts: list[str] = []
    for key, val in raw.items():
        k = str(key or "").strip()
        v = str(val if val is not None else "").strip()
        if not k or not v:
            continue
        label = canon_to_label.get(k) or k
        parts.append(f"{label}={v}")
    return "，".join(parts) if parts else str(entry.get("paramsSummary") or "")


_RESULT_ROW_PRIORITY = (
    "userId",
    "registered",
    "fullNumber",
    "mobile",
    "areaCode",
    "balance",
    "diamondNum",
    "diamond",
    "gold",
    "roomId",
    "familyId",
    "level",
    "currentExp",
    "updatedFamilyCount",
    "ec",
    "em",
    "msg",
    "message",
)


def _scalar_display_value(value: Any, *, max_len: int = 320) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "是" if value else "否"
    if isinstance(value, (int, float)):
        return str(value)
    if isinstance(value, str):
        text = value.strip()
    else:
        try:
            text = json.dumps(value, ensure_ascii=False)
        except (TypeError, ValueError):
            text = str(value)
    text = text.strip()
    if len(text) > max_len:
        return text[: max_len - 1] + "…"
    return text


def _result_rows_from_parsed(data: Any) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    if isinstance(data, dict):
        seen: set[str] = set()
        for key in _RESULT_ROW_PRIORITY:
            if key not in data:
                continue
            val = _scalar_display_value(data[key])
            if not val:
                continue
            rows.append({"label": key, "value": val})
            seen.add(key)
        for key, raw in data.items():
            k = str(key or "").strip()
            if not k or k in seen or k == "data":
                continue
            val = _scalar_display_value(raw)
            if not val:
                continue
            rows.append({"label": k, "value": val})
            if len(rows) >= 12:
                break
    elif data is not None:
        rows.append({"label": "输出", "value": _scalar_display_value(data, max_len=500)})
    return rows


def _replay_display_summary(ok: bool, rows: list[dict[str, str]], fallback: str) -> str:
    if not ok:
        return fallback
    by_label = {r["label"]: r["value"] for r in rows}
    uid = by_label.get("userId")
    if uid is not None:
        if uid and uid.lower() not in ("null", "none"):
            return f"成功 · userId={uid}"
        reg = by_label.get("registered")
        if reg == "否":
            return "成功 · 未注册"
    balance = by_label.get("balance") or by_label.get("diamondNum") or by_label.get("diamond")
    if balance:
        who = by_label.get("userId") or ""
        prefix = f"{who} " if who else ""
        return f"成功 · {prefix}余额={balance}".strip()
    if rows:
        first = rows[0]
        return f"成功 · {first['label']}={first['value']}"
    return fallback


def _build_replay_result_view(run: dict[str, Any], *, ok: bool, fallback_summary: str) -> dict[str, Any]:
    stdout = (run.get("stdout") or "").strip()
    stderr = (run.get("stderr") or "").strip()
    rows = _result_rows_from_parsed(run.get("data"))
    if not rows and stdout:
        rows = [{"label": "输出", "value": _scalar_display_value(stdout, max_len=600)}]
    if not ok and not rows:
        err = stderr or stdout
        if err:
            rows = [{"label": "错误", "value": _scalar_display_value(err, max_len=400)}]
    display_summary = _replay_display_summary(ok, rows, fallback_summary)
    return {
        "resultRows": rows,
        "displaySummary": display_summary,
        "stdoutTail": stdout[-2000:],
        "stderrTail": stderr[-2000:],
    }


def _replay_run_already_logged(run_id: str) -> bool:
    rid = (run_id or "").strip()
    if not rid:
        return False
    for item in _load_entries():
        if str(item.get("runId") or "").strip() == rid:
            return True
    return False


def _record_replay_call_log(
    *,
    entry: dict[str, Any],
    cap: Capability,
    merged_raw: dict[str, str],
    batch_key: str,
    run_id: str,
    operator_staff_id: str,
    operator_name: str,
    ok: bool,
    detail_tail: str,
) -> None:
    if _replay_run_already_logged(run_id):
        return
    src = str(entry.get("source") or "moa").strip().lower()
    env = str(entry.get("environment") or "test").strip() or "test"
    meth = str(entry.get("method") or "").strip()
    service_url = str(entry.get("serviceUrl") or "").strip()
    params_summary = _format_replay_params_summary(merged_raw, cap, entry)
    account = str(entry.get("accountSummary") or "").strip()
    uid = _primary_user_id(params=merged_raw, account_summary=account)
    if uid:
        account = uid
    op_base = (cap.name or str(entry.get("operation") or "")).strip()
    operation = format_operation_display(
        op_base,
        method=meth,
        params_summary=params_summary,
        account_summary=account,
        call_count=1,
    )
    iface = format_moa_interface_display(service_url=service_url, method=meth)
    response: dict[str, Any]
    if ok:
        response = {"ec": 200, "result": {"ec": 0}}
    elif src == "admin":
        response = {"ec": 500, "status": 1, "msg": (detail_tail or "")[:120]}
    else:
        response = {"ec": 500, "result": {"ec": -1}, "msg": (detail_tail or "")[:120]}
    record_tool_call(
        source=src,
        response=response,
        operation=operation,
        account_summary=account,
        service_url=service_url,
        method=meth,
        params_summary=params_summary,
        interface_display=iface,
        batch_key=batch_key,
        run_id=run_id,
        operator_staff_id=operator_staff_id,
        operator_name=operator_name,
        environment=env,
        record_on_failure=True,
        operation_key=f"web-replay#{run_id}",
    )


def _can_replay_capability(cap: Capability | None) -> tuple[bool, str]:
    if cap is None:
        return False, "未匹配到工具台 registry 能力，暂不支持直接运行"
    if "&&" in (cap.command or ""):
        return False, "该能力命令含多段 shell（&&），请在本机终端执行"
    return True, ""


def _capability_has_params(cap: Capability | None) -> bool:
    if cap is None:
        return False
    return bool(extract_parameters(cap.command or ""))


_CRUD_DIRECT_KEYWORDS = (
    "查询",
    "列表查询",
    "查看",
    "新增",
    "添加",
    "创建",
    "修改",
    "更新",
    "设置",
    "变更",
    "删除",
    "移除",
)
_CRUD_QUERY_PHRASE_RE = re.compile(r"按[^，,；;（(]+查")
_CRUD_BLOCK_SUBSTR = ("审查", "排查", "检查")


def _is_crud_direct_capability_name(name: str) -> bool:
    """直达能力仅展示名称语义为增删改查的 registry 能力。"""
    text = (name or "").strip()
    if not text:
        return False
    if any(kw in text for kw in _CRUD_DIRECT_KEYWORDS):
        return True
    if _CRUD_QUERY_PHRASE_RE.search(text):
        return True
    if text.endswith("列表") and not any(x in text for x in ("批量", "互关", "添加到", "任务用户")):
        return True
    if "查" not in text:
        return False
    if any(bad in text for bad in _CRUD_BLOCK_SUBSTR):
        return False
    return text.endswith("查") or bool(re.search(r"[-－]查", text))


def _is_crud_direct_capability(cap: Capability | None) -> bool:
    return cap is not None and _is_crud_direct_capability_name(cap.name or "")


def _is_direct_replay_capability(cap: Capability | None) -> tuple[bool, str]:
    can_replay, reason = _can_replay_capability(cap)
    if not can_replay:
        return False, reason
    if not _capability_has_params(cap):
        return False, "该能力无可填参数，请从工具台或 Agent 执行"
    return True, ""


_REPLAYABLE_CAPS_CACHE: dict[str, Any] = {"token": None, "payload": None}
_REGISTRY_DIRECT_CAPS_AGG_CACHE: tuple[tuple[Any, int], dict[str, dict[str, Any]]] | None = None
_CATEGORY_PREFIX_RE = re.compile(r"^([^（(]+)")
_TOP_LEVEL_CACHE: tuple[list[dict[str, Any]], list[str]] | None = None


def _category_label(category: str) -> str:
    match = _CATEGORY_PREFIX_RE.match((category or "").strip())
    return (match.group(1).strip() if match else (category or "").strip()) or "未分类"


def _parse_top_level_rules(sources: dict[str, Any]) -> list[dict[str, Any]]:
    raw = sources.get("top_level_rules")
    if not isinstance(raw, list):
        return []
    rules: list[dict[str, Any]] = []
    for entry in raw:
        if not isinstance(entry, dict):
            continue
        group = str(entry.get("group", "")).strip()
        if not group:
            continue
        prefixes = [str(p).strip() for p in entry.get("prefixes", []) if str(p).strip()]
        names = [str(n).strip() for n in entry.get("names", []) if str(n).strip()]
        keywords = [str(k).strip() for k in entry.get("keywords", []) if str(k).strip()]
        rules.append({"group": group, "prefixes": prefixes, "names": names, "keywords": keywords})
    return rules


def _resolve_top_level(label: str, rules: list[dict[str, Any]]) -> str:
    text = (label or "").strip()
    if not text:
        return "未分类"
    for rule in rules:
        if text in rule["names"]:
            return rule["group"]
        if any(text.startswith(prefix) for prefix in rule["prefixes"]):
            return rule["group"]
        if any(keyword in text for keyword in rule["keywords"]):
            return rule["group"]
    return text


def _top_level_config() -> tuple[list[dict[str, Any]], list[str]]:
    global _TOP_LEVEL_CACHE
    if _TOP_LEVEL_CACHE is not None:
        return _TOP_LEVEL_CACHE
    try:
        from project.loader import load_sources  # noqa: WPS433

        sources = load_sources()
        rules = _parse_top_level_rules(sources)
        order_raw = sources.get("top_level_order")
        order = [str(x).strip() for x in order_raw if str(x).strip()] if isinstance(order_raw, list) else []
    except Exception:
        rules, order = [], []
    _TOP_LEVEL_CACHE = (rules, order)
    return _TOP_LEVEL_CACHE


def _functional_group_for_cap(cap: Capability, environment: str) -> str:
    env = str(environment or "test").strip().lower()
    mod = get_module(cap.module_id)
    if env == "online" or (mod is not None and str(mod.env or "").strip().lower() == "online"):
        return "线上环境"
    rules, _ = _top_level_config()
    cat_label = _category_label(cap.category or "")
    group = _resolve_top_level(cat_label, rules)
    if group != cat_label:
        return group
    name_group = _resolve_top_level(str(cap.name or "").strip(), rules)
    if name_group != str(cap.name or "").strip():
        return name_group
    return group


def _replayable_caps_cache_token() -> tuple[Any, int]:
    from web_moa_call_log import LOG_PATH

    try:
        mtime_ns = LOG_PATH.stat().st_mtime_ns
    except OSError:
        mtime_ns = None
    _, caps = load_catalog()
    replayable = sum(
        1 for cap in caps.values() if _is_direct_replay_capability(cap)[0]
    )
    return mtime_ns, replayable


def _cap_registry_source(module_id: str) -> str:
    mid = str(module_id or "").strip().lower()
    if mid in ("admin", "moa", "moa-generative", "workflow", "risk", "tunnel", "gift", "mse", "online"):
        return mid or "moa"
    return mid or "moa"


def _cap_list_row(
    cap: Capability,
    *,
    call_count: int = 0,
    sample_entry_id: str = "",
    environment: str = "",
    source: str = "",
    last_ts: str = "",
) -> dict[str, Any]:
    mod = get_module(cap.module_id)
    env = str(environment or "").strip() or (str(mod.env or "test").strip() if mod else "test")
    env = _replay_environment_for_cap(cap, env)
    src = str(source or "").strip().lower() or _cap_registry_source(cap.module_id)
    return {
        "registryModuleId": cap.module_id,
        "functionalGroup": _functional_group_for_cap(cap, env),
        "category": str(cap.category or "").strip() or "其他",
        "capabilityId": cap.id,
        "capabilityName": cap.name or "",
        "source": src,
        "environment": env,
        "callCount": int(call_count or 0),
        "sampleEntryId": str(sample_entry_id or "").strip(),
        "lastTs": str(last_ts or ""),
        "fromRegistryOnly": not str(sample_entry_id or "").strip(),
    }


def _registry_direct_caps_agg() -> dict[str, dict[str, Any]]:
    """Registry 中带参可直连能力（不扫操作记录）。"""
    global _REGISTRY_DIRECT_CAPS_AGG_CACHE
    token = _replayable_caps_cache_token()
    if _REGISTRY_DIRECT_CAPS_AGG_CACHE is not None and _REGISTRY_DIRECT_CAPS_AGG_CACHE[0] == token:
        return _REGISTRY_DIRECT_CAPS_AGG_CACHE[1]
    agg: dict[str, dict[str, Any]] = {}
    _, caps = load_catalog()
    for cap in caps.values():
        can_replay, _ = _is_direct_replay_capability(cap)
        if not can_replay:
            continue
        key = f"{cap.module_id}\0{cap.id}"
        agg[key] = _cap_list_row(cap, call_count=0, sample_entry_id="")
    _REGISTRY_DIRECT_CAPS_AGG_CACHE = (token, agg)
    return agg


def _merge_registry_replayable_caps(agg: dict[str, dict[str, Any]]) -> None:
    """能力自生长：registry 新增且可直连的能力自动并入列表（无日志亦展示）。"""
    for key, row in _registry_direct_caps_agg().items():
        if key not in agg:
            agg[key] = row


def _sort_direct_cap_items(
    items: list[dict[str, Any]],
    group_order: list[str],
    *,
    keyword: str = "",
) -> list[dict[str, Any]]:
    kw = str(keyword or "").strip().lower()
    if kw:
        items = [
            item
            for item in items
            if kw in str(item.get("capabilityName") or "").lower()
            or kw in str(item.get("functionalGroup") or "").lower()
            or kw in str(item.get("category") or "").lower()
        ]

    def _group_rank(group: str) -> int:
        g = str(group or "").strip()
        if g in group_order:
            return group_order.index(g)
        return len(group_order) + 1

    return sorted(
        items,
        key=lambda x: (
            _group_rank(str(x.get("functionalGroup") or "")),
            -int(x.get("callCount") or 0),
            str(x.get("capabilityName") or ""),
        ),
    )


def list_replayable_capabilities(
    *,
    limit: int = 200,
    keyword: str = "",
    fast: bool = False,
) -> dict[str, Any]:
    """操作记录 + registry 可直连能力并集（按 module+capability 去重）。"""
    limit = max(1, min(int(limit or 200), 2000))
    kw = str(keyword or "").strip().lower()
    if fast and not kw:
        _, group_order = _top_level_config()
        items = _sort_direct_cap_items(list(_registry_direct_caps_agg().values()), group_order)
        return {
            "total": len(items),
            "items": items[:limit],
            "functionalGroupOrder": group_order,
            "listPhase": "registry",
        }
    cache_token = _replayable_caps_cache_token()
    if (
        _REPLAYABLE_CAPS_CACHE.get("token") == cache_token
        and _REPLAYABLE_CAPS_CACHE.get("payload") is not None
        and not kw
    ):
        payload = _REPLAYABLE_CAPS_CACHE["payload"]
        items = list(payload.get("items") or [])
        if limit < len(items):
            items = items[:limit]
        return {
            "total": int(payload.get("total") or 0),
            "items": items,
            "functionalGroupOrder": payload.get("functionalGroupOrder") or [],
        }

    _, group_order = _top_level_config()
    agg: dict[str, dict[str, Any]] = {}
    caps_by_module = _caps_by_module_index()
    for entry in _load_entries():
        if not isinstance(entry, dict):
            continue
        cap = find_capability_for_entry(entry, caps_by_module=caps_by_module)
        can_replay, _ = _is_direct_replay_capability(cap)
        if not can_replay or cap is None:
            continue
        key = f"{cap.module_id}\0{cap.id}"
        call_count = max(int(entry.get("callCount") or 1), 1)
        ts = str(entry.get("ts") or entry.get("timestamp") or entry.get("createdAt") or "")
        eid = str(entry.get("id") or "").strip()
        if not eid:
            continue
        row = agg.get(key)
        if row is None:
            env = str(entry.get("environment") or "test").strip() or "test"
            agg[key] = _cap_list_row(
                cap,
                call_count=call_count,
                sample_entry_id=eid,
                environment=env,
                source=str(entry.get("source") or "").strip().lower() or "moa",
                last_ts=ts,
            )
            continue
        row["callCount"] = int(row.get("callCount") or 0) + call_count
        if ts >= str(row.get("lastTs") or ""):
            row["lastTs"] = ts
            row["sampleEntryId"] = eid

    _merge_registry_replayable_caps(agg)

    items = _sort_direct_cap_items(list(agg.values()), group_order, keyword=kw)
    full = {
        "total": len(agg),
        "items": items,
        "functionalGroupOrder": group_order,
        "listPhase": "full",
    }
    if not kw:
        _REPLAYABLE_CAPS_CACHE["token"] = cache_token
        _REPLAYABLE_CAPS_CACHE["payload"] = full
    return {
        "total": full["total"],
        "items": items[:limit],
        "functionalGroupOrder": group_order,
        "listPhase": "full",
    }


def warm_replayable_capabilities_cache(*, limit: int = 2000) -> None:
    """进程内预热直达能力列表（操作记录 + registry），打开弹窗可走缓存。"""
    list_replayable_capabilities(limit=max(1, min(int(limit or 2000), 2000)), fast=False)


def get_entry_by_id(entry_id: str) -> dict[str, Any] | None:
    eid = str(entry_id or "").strip()
    if not eid:
        return None
    for item in _load_entries():
        if str(item.get("id") or "") == eid:
            return item
    return None


def _replay_spec_payload(
    *,
    cap: Capability | None,
    rows: list[dict[str, Any]],
    entry_id: str = "",
    operation: str = "",
    source: str = "",
    environment: str = "test",
    replay_hint: str = "",
) -> dict[str, Any]:
    can_replay, reason = _can_replay_capability(cap)
    return {
        "entryId": entry_id,
        "operation": operation or (cap.name if cap else ""),
        "source": source,
        "environment": environment,
        "canReplay": can_replay,
        "reason": reason,
        "replayHint": replay_hint,
        "moduleId": cap.module_id if cap else "",
        "registryModuleId": cap.module_id if cap else "",
        "capabilityId": cap.id if cap else "",
        "capabilityName": cap.name if cap else "",
        "paramsRows": rows,
    }


def replay_spec_for_capability(module_id: str, capability_id: str) -> dict[str, Any]:
    mid = str(module_id or "").strip()
    cid = str(capability_id or "").strip()
    if not mid or not cid:
        raise ValueError("缺少 moduleId / capabilityId")
    cap = get_capability(mid, cid)
    if cap is None:
        raise ValueError("未找到 registry 能力")
    mod = get_module(mid)
    env = str(mod.env or "test").strip() if mod else "test"
    env = _replay_environment_for_cap(cap, env)
    rows = params_rows_for_entry({}, cap)
    for row in rows:
        row["value"] = ""
    rows = _decorate_replay_rows(cap, rows)
    return _replay_spec_payload(
        cap=cap,
        rows=rows,
        operation=cap.name,
        source=_cap_registry_source(mid),
        environment=env,
        replay_hint="",
    )


def replay_spec(entry_id: str) -> dict[str, Any]:
    entry = get_entry_by_id(entry_id)
    if entry is None:
        raise ValueError("未找到操作记录")
    cap = find_capability_for_entry(entry)
    rows = params_rows_for_entry(entry, cap)
    call_count = max(int(entry.get("callCount") or 1), 1)
    replay_hint = ""
    if call_count > 1:
        replay_hint = f"原记录含 {call_count} 次调用，运行仅对首个账号执行 1 次"
    return _replay_spec_payload(
        cap=cap,
        rows=rows,
        entry_id=entry_id,
        operation=str(entry.get("operation") or ""),
        source=str(entry.get("source") or ""),
        environment=str(entry.get("environment") or "test"),
        replay_hint=replay_hint,
    )


def replay_spec_resolve(*, entry_id: str = "", module_id: str = "", capability_id: str = "") -> dict[str, Any]:
    eid = str(entry_id or "").strip()
    if eid:
        return replay_spec(eid)
    return replay_spec_for_capability(module_id, capability_id)


def _execute_replay_core(
    *,
    cap: Capability,
    entry: dict[str, Any],
    params_rows: list[dict[str, Any]],
    operator_staff_id: str,
    operator_name: str,
    session_id: str = "",
    timeout_sec: int = 180,
    batch_key_hint: str = "",
) -> dict[str, Any]:
    can_replay, reason = _can_replay_capability(cap)
    if not can_replay:
        raise ValueError(reason or "暂不支持直接运行")
    if str(entry.get("environment") or "").strip().lower() == "online":
        from web_admin_permission import has_admin_permission

        if not has_admin_permission(staff_id=operator_staff_id, permission="online"):
            raise ValueError("线上环境运行需要管理员 online 权限")

    raw = _merged_replay_params(entry, cap, params_rows)
    _validate_admin_vip_try_replay_params(cap, raw)
    sub_params = _build_substitute_params(cap, raw)
    argv = build_capability_argv(cap.module_id, cap.id, sub_params)

    hint = str(batch_key_hint or uuid.uuid4().hex[:12])
    batch_key = f"web:replay:{hint}:{uuid.uuid4().hex[:8]}"
    run_id = uuid.uuid4().hex[:12]
    sid = str(session_id or "").strip()
    if sid:
        batch_key = f"web:{sid}"

    try:
        from web_agent_audit_context import publish_audit_context

        publish_audit_context(
            batch_key=batch_key,
            run_id=run_id,
            operator_staff_id=operator_staff_id,
            operator_name=operator_name,
            source="web-replay",
        )
    except Exception:  # noqa: BLE001
        pass

    sub_env = _subprocess_env_for_audit(
        batch_key=batch_key,
        run_id=run_id,
        operator_staff_id=operator_staff_id,
        operator_name=operator_name,
    )
    result = run_argv(
        argv,
        timeout_sec=max(30, min(int(timeout_sec or 180), 600)),
        env=sub_env,
    )
    ok = bool(result.get("ok"))
    summary = "成功" if ok else f"失败（exit {result.get('exit_code')}）"
    tail = (result.get("stderr") or result.get("stdout") or "")[-400:]
    view = _build_replay_result_view(result, ok=ok, fallback_summary=summary)
    try:
        _record_replay_call_log(
            entry=entry,
            cap=cap,
            merged_raw=raw,
            batch_key=batch_key,
            run_id=run_id,
            operator_staff_id=operator_staff_id,
            operator_name=operator_name,
            ok=ok,
            detail_tail=tail,
        )
    except Exception:  # noqa: BLE001
        pass
    return {
        "ok": ok,
        "summary": summary,
        "displaySummary": view["displaySummary"],
        "resultRows": view["resultRows"],
        "exitCode": result.get("exit_code"),
        "argv": result.get("argv"),
        "stdoutTail": view["stdoutTail"],
        "stderrTail": view["stderrTail"],
        "detailTail": tail,
        "moduleId": cap.module_id,
        "capabilityId": cap.id,
        "capabilityName": cap.name,
    }


def execute_replay_for_capability(
    *,
    module_id: str,
    capability_id: str,
    params_rows: list[dict[str, Any]],
    operator_staff_id: str,
    operator_name: str,
    session_id: str = "",
    timeout_sec: int = 180,
) -> dict[str, Any]:
    cap = get_capability(module_id, capability_id)
    if cap is None:
        raise ValueError("未找到 registry 能力")
    mod = get_module(module_id)
    env = str(mod.env or "test").strip() if mod else "test"
    env = _replay_environment_for_cap(cap, env)
    entry = {
        "id": "",
        "source": _cap_registry_source(module_id),
        "environment": env,
        "operation": cap.name,
        "paramsSummary": "",
        "callCount": 1,
    }
    return _execute_replay_core(
        cap=cap,
        entry=entry,
        params_rows=params_rows,
        operator_staff_id=operator_staff_id,
        operator_name=operator_name,
        session_id=session_id,
        timeout_sec=timeout_sec,
        batch_key_hint=f"{module_id[:6]}-{capability_id[:6]}",
    )


def execute_replay(
    *,
    entry_id: str,
    params_rows: list[dict[str, Any]],
    operator_staff_id: str,
    operator_name: str,
    session_id: str = "",
    timeout_sec: int = 180,
) -> dict[str, Any]:
    entry = get_entry_by_id(entry_id)
    if entry is None:
        raise ValueError("未找到操作记录")
    cap = find_capability_for_entry(entry)
    if cap is None:
        raise ValueError("未匹配到可运行能力")
    return _execute_replay_core(
        cap=cap,
        entry=entry,
        params_rows=params_rows,
        operator_staff_id=operator_staff_id,
        operator_name=operator_name,
        session_id=session_id,
        timeout_sec=timeout_sec,
        batch_key_hint=entry_id[:12],
    )


def execute_replay_resolve(
    *,
    entry_id: str = "",
    module_id: str = "",
    capability_id: str = "",
    params_rows: list[dict[str, Any]],
    operator_staff_id: str,
    operator_name: str,
    session_id: str = "",
    timeout_sec: int = 180,
) -> dict[str, Any]:
    eid = str(entry_id or "").strip()
    if eid:
        return execute_replay(
            entry_id=eid,
            params_rows=params_rows,
            operator_staff_id=operator_staff_id,
            operator_name=operator_name,
            session_id=session_id,
            timeout_sec=timeout_sec,
        )
    return execute_replay_for_capability(
        module_id=module_id,
        capability_id=capability_id,
        params_rows=params_rows,
        operator_staff_id=operator_staff_id,
        operator_name=operator_name,
        session_id=session_id,
        timeout_sec=timeout_sec,
    )
