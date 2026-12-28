"""VIP体验卡-后台下发：可选用 userId 清单（仅录入后可选）。"""

from __future__ import annotations

import json
import re
import threading
from pathlib import Path
from typing import Any

WEB_AGENT_DIR = Path(__file__).resolve().parent
ADMIN_VIP_TRY_USER_IDS_PATH = WEB_AGENT_DIR / "config" / "admin_vip_try_user_ids.json"
_USER_ID_RE = re.compile(r"^\d{5,12}$")
_LOCK = threading.Lock()


def normalize_user_id(raw: Any) -> str | None:
    uid = str(raw or "").strip()
    if not uid or not _USER_ID_RE.match(uid):
        return None
    return uid


def _normalize_phone(raw: Any) -> str:
    return str(raw or "").strip()


def _load_payload(path: Path) -> tuple[list[str], dict[str, str]]:
    if not path.is_file():
        return [], {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return [], {}
    raw_ids = data.get("userIds") if isinstance(data, dict) else data
    if not isinstance(raw_ids, list):
        raw_ids = []
    phones_raw = data.get("phones") if isinstance(data, dict) else {}
    phones: dict[str, str] = {}
    if isinstance(phones_raw, dict):
        for key, val in phones_raw.items():
            uid = normalize_user_id(key)
            phone = _normalize_phone(val)
            if uid and phone:
                phones[uid] = phone
    out: list[str] = []
    seen: set[str] = set()
    for item in raw_ids:
        uid = normalize_user_id(item)
        if uid and uid not in seen:
            seen.add(uid)
            out.append(uid)
    return out, phones


def load_admin_vip_try_user_ids(path: Path | None = None) -> list[str]:
    ids, _phones = _load_payload(path or ADMIN_VIP_TRY_USER_IDS_PATH)
    return ids


def load_admin_vip_try_user_phones(path: Path | None = None) -> dict[str, str]:
    _ids, phones = _load_payload(path or ADMIN_VIP_TRY_USER_IDS_PATH)
    return phones


def format_admin_vip_try_user_option_label(user_id: str, phone: str = "") -> str:
    uid = str(user_id or "").strip()
    phone_text = _normalize_phone(phone)
    return f"{uid} ({phone_text})" if phone_text else uid


def load_admin_vip_try_user_options(path: Path | None = None) -> list[dict[str, str]]:
    ids, phones = _load_payload(path or ADMIN_VIP_TRY_USER_IDS_PATH)
    return [
        {
            "value": uid,
            "label": format_admin_vip_try_user_option_label(uid, phones.get(uid, "")),
            "phone": phones.get(uid, ""),
        }
        for uid in ids
    ]


def save_admin_vip_try_user_ids(
    user_ids: list[str],
    path: Path | None = None,
    phones: dict[str, str] | None = None,
) -> list[str]:
    target = path or ADMIN_VIP_TRY_USER_IDS_PATH
    cleaned: list[str] = []
    seen: set[str] = set()
    for item in user_ids:
        uid = normalize_user_id(item)
        if uid and uid not in seen:
            seen.add(uid)
            cleaned.append(uid)
    existing_phones = load_admin_vip_try_user_phones(target) if phones is None else {}
    source_phones = phones if phones is not None else existing_phones
    cleaned_phones: dict[str, str] = {}
    for uid in cleaned:
        phone = _normalize_phone(source_phones.get(uid, ""))
        if phone:
            cleaned_phones[uid] = phone
    payload: dict[str, Any] = {"version": 1, "userIds": cleaned}
    if cleaned_phones:
        payload["phones"] = cleaned_phones
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return cleaned


def add_admin_vip_try_user_id(raw: Any, path: Path | None = None) -> list[str]:
    uid = normalize_user_id(raw)
    if not uid:
        raise ValueError("userId 须为 5-12 位数字")
    target = path or ADMIN_VIP_TRY_USER_IDS_PATH
    with _LOCK:
        ids = load_admin_vip_try_user_ids(target)
        if uid not in ids:
            ids.append(uid)
            save_admin_vip_try_user_ids(ids, target)
        return ids


def is_allowed_admin_vip_try_user_id(raw: Any, path: Path | None = None) -> bool:
    uid = normalize_user_id(raw)
    if not uid:
        return False
    return uid in load_admin_vip_try_user_ids(path)
