"""账号池知识库排除：133111111 号段（团队保留测试号，不入池、不自动选取）。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .cancel_user import normalize_phone_digits

# 11 位手机号以该前缀开头（133111111xx，约 99 个团队专用号）
KB_EXCLUDE_PHONE_PREFIX = "133111111"


def is_kb_excluded_phone(phone: Any) -> bool:
    digits = normalize_phone_digits(phone)
    if digits is None:
        return False
    text = str(digits)
    return len(text) == 11 and text.startswith(KB_EXCLUDE_PHONE_PREFIX)


def is_kb_excluded_phone_sort(phone_sort: Any) -> bool:
    if phone_sort is None:
        return False
    try:
        value = int(phone_sort)
    except (TypeError, ValueError):
        return False
    text = str(value)
    return len(text) == 11 and text.startswith(KB_EXCLUDE_PHONE_PREFIX)


def is_kb_excluded_profile_record(record: dict[str, Any]) -> bool:
    if not isinstance(record, dict):
        return False
    if is_kb_excluded_phone_sort(record.get("phoneSort")):
        return True
    return is_kb_excluded_phone(record.get("phone"))


def excluded_user_ids_from_profiles(path: Path) -> set[str]:
    if not path.is_file():
        return set()
    payload = json.loads(path.read_text(encoding="utf-8"))
    records = payload.get("records") if isinstance(payload, dict) else None
    if not isinstance(records, list):
        return set()
    out: set[str] = set()
    for row in records:
        if not isinstance(row, dict):
            continue
        if not is_kb_excluded_profile_record(row):
            continue
        uid = str(row.get("userId") or "").strip()
        if uid:
            out.add(uid)
    return out


def filter_user_ids_not_excluded(user_ids: list[str], exclude: set[str]) -> list[str]:
    if not exclude:
        return list(user_ids)
    return [uid for uid in user_ids if str(uid).strip() not in exclude]