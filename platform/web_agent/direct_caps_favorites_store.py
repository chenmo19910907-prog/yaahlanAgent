"""直达能力「常用」列表（全局，服务端持久化）。"""

from __future__ import annotations

import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

WEB_AGENT_DIR = Path(__file__).resolve().parent
DIRECT_CAPS_FAVORITES_PATH = WEB_AGENT_DIR / "config" / "direct_caps_favorites.json"
DIRECT_CAPS_FAVORITES_BACKUP_DIR = WEB_AGENT_DIR / "data" / "direct_caps_favorites_backups"
DIRECT_CAPS_FAVORITES_SYNC_PENDING_PATH = WEB_AGENT_DIR / "data" / "direct_caps_favorites_sync_pending.json"
DIRECT_CAPS_FAVORITES_BACKUP_KEEP = 30

_KEY_ENTRY_RE = re.compile(r"^e:[^\s]+$")
_KEY_CAP_RE = re.compile(r"^c:[^:\s]+:[^:\s]+$")


def _normalize_key(raw: Any) -> str | None:
    key = str(raw or "").strip()
    if not key:
        return None
    if _KEY_ENTRY_RE.match(key) or _KEY_CAP_RE.match(key):
        return key
    return None


def load_direct_caps_favorites(path: Path | None = None) -> dict[str, Any]:
    target = path or DIRECT_CAPS_FAVORITES_PATH
    if not target.is_file():
        return {"version": 1, "keys": []}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"version": 1, "keys": []}
        keys_raw = data.get("keys")
        if not isinstance(keys_raw, list):
            return {"version": 1, "keys": []}
        keys: list[str] = []
        seen: set[str] = set()
        for item in keys_raw:
            key = _normalize_key(item)
            if key and key not in seen:
                seen.add(key)
                keys.append(key)
        return {"version": 1, "keys": keys}
    except (OSError, json.JSONDecodeError):
        return {"version": 1, "keys": []}


def normalize_direct_caps_favorites_payload(data: Any) -> dict[str, Any] | None:
    if not isinstance(data, dict):
        return None
    keys_raw = data.get("keys")
    if not isinstance(keys_raw, list):
        return None
    keys: list[str] = []
    seen: set[str] = set()
    for item in keys_raw:
        key = _normalize_key(item)
        if key and key not in seen:
            seen.add(key)
            keys.append(key)
    if len(keys) > 500:
        return None
    return {"version": 1, "keys": keys}


def _backup_direct_caps_favorites_file(target: Path) -> None:
    if not target.is_file():
        return
    DIRECT_CAPS_FAVORITES_BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_path = DIRECT_CAPS_FAVORITES_BACKUP_DIR / f"direct_caps_favorites_{ts}.json"
    shutil.copy2(target, backup_path)
    backups = sorted(DIRECT_CAPS_FAVORITES_BACKUP_DIR.glob("direct_caps_favorites_*.json"))
    overflow = len(backups) - DIRECT_CAPS_FAVORITES_BACKUP_KEEP
    if overflow > 0:
        for old in backups[:overflow]:
            old.unlink(missing_ok=True)


def save_direct_caps_favorites(data: dict[str, Any], path: Path | None = None) -> None:
    target = path or DIRECT_CAPS_FAVORITES_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    if target == DIRECT_CAPS_FAVORITES_PATH:
        _backup_direct_caps_favorites_file(target)
    target.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def resolve_direct_caps_favorite_keys(keys: list[str]) -> list[str]:
    """将失效的 e: 操作记录键解析为稳定的 c: 能力键并去重。"""
    from web_call_log_replay import (  # noqa: PLC0415
        _caps_by_module_index,
        find_capability_for_entry,
        get_entry_by_id,
    )

    caps_by_module = _caps_by_module_index()
    out: list[str] = []
    seen: set[str] = set()
    for item in keys:
        key = _normalize_key(item)
        if not key:
            continue
        resolved = key
        if key.startswith("e:"):
            ent = get_entry_by_id(key[2:])
            if ent:
                cap = find_capability_for_entry(ent, caps_by_module=caps_by_module)
                if cap is not None:
                    resolved = f"c:{cap.module_id}:{cap.id}"
        if resolved in seen:
            continue
        seen.add(resolved)
        out.append(resolved)
    return out


def favorite_keys_for_response() -> list[str]:
    raw = list(load_direct_caps_favorites().get("keys") or [])
    return resolve_direct_caps_favorite_keys(raw)


def load_direct_caps_favorites_sync_pending() -> dict[str, Any]:
    target = DIRECT_CAPS_FAVORITES_SYNC_PENDING_PATH
    if not target.is_file():
        return {"pending": False}
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"pending": False}
        return {"pending": bool(data.get("pending")), "requested_at": data.get("requested_at") or ""}
    except (OSError, json.JSONDecodeError):
        return {"pending": False}


def request_direct_caps_favorites_sync(*, staff_id: str = "") -> None:
    DIRECT_CAPS_FAVORITES_SYNC_PENDING_PATH.parent.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).isoformat()
    payload = {"version": 1, "pending": True, "requested_at": ts, "staff_id": str(staff_id or "").strip()}
    DIRECT_CAPS_FAVORITES_SYNC_PENDING_PATH.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


def clear_direct_caps_favorites_sync_pending() -> None:
    if not DIRECT_CAPS_FAVORITES_SYNC_PENDING_PATH.is_file():
        return
    DIRECT_CAPS_FAVORITES_SYNC_PENDING_PATH.unlink(missing_ok=True)