#!/usr/bin/env python3
"""从 testcase-kb 账号池剔除 133111111 号段（profiles + userIds 池）。"""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "Admin"))
sys.path.insert(0, str(REPO_ROOT / "Admin" / "scripts"))

from admin.user_pool_kb_exclude import (  # noqa: E402
    excluded_user_ids_from_profiles,
    is_kb_excluded_profile_record,
)
from admin_project_paths import (  # noqa: E402
    admin_user_pool_paths,
    testcase_kb_root,
)

KB_ROOT = testcase_kb_root()
LEGACY, INACTIVE, ACTIVE = admin_user_pool_paths()
PROFILES = KB_ROOT / "admin_user_pool_profiles.json"


def _purge_profiles() -> tuple[int, set[str]]:
    if not PROFILES.is_file():
        return 0, set()
    payload = json.loads(PROFILES.read_text(encoding="utf-8"))
    records = list(payload.get("records") or [])
    kept: list[dict] = []
    removed_uids: set[str] = set()
    removed = 0
    for row in records:
        if not isinstance(row, dict):
            kept.append(row)
            continue
        if is_kb_excluded_profile_record(row):
            removed += 1
            uid = str(row.get("userId") or "").strip()
            if uid:
                removed_uids.add(uid)
            continue
        kept.append(row)
    if removed == 0:
        return 0, removed_uids
    with_phone = sum(1 for r in kept if isinstance(r, dict) and str(r.get("phone") or "").strip())
    payload["records"] = kept
    payload["count"] = len(kept)
    payload["withPhone"] = with_phone
    payload["withoutPhone"] = len(kept) - with_phone
    PROFILES.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return removed, removed_uids


def _purge_pool(path: Path, exclude: set[str]) -> int:
    if not path.is_file() or not exclude:
        return 0
    payload = json.loads(path.read_text(encoding="utf-8"))
    raw = payload.get("userIds")
    if not isinstance(raw, list):
        return 0
    before = len(raw)
    payload["userIds"] = [str(u).strip() for u in raw if str(u).strip() not in exclude]
    removed = before - len(payload["userIds"])
    if removed == 0:
        return 0
    payload["count"] = len(payload["userIds"])
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return removed


def main() -> int:
    profile_removed, uids = _purge_profiles()
    uids |= excluded_user_ids_from_profiles(PROFILES)
    pool_removed = 0
    for path in (INACTIVE, ACTIVE, LEGACY):
        pool_removed += _purge_pool(path, uids)
    print(
        json.dumps(
            {
                "profilesRemoved": profile_removed,
                "excludedUserIds": len(uids),
                "poolUserIdsRemoved": pool_removed,
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())