#!/usr/bin/env python3
"""查询语音房当前在房用户（voga-mts-room-backdoor / roomUserDao）。"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
MOA = REPO / "MOA" / "moa_execute.py"
ADMIN = REPO / "Admin" / "admin_execute.py"
BACKDOOR_TPL = REPO / "MOA" / "templates" / "房间经验值-backdoor.json"


def _parse_moa_stdout(text: str) -> dict[str, Any]:
    m = re.search(r"\{[\s\S]*\}$", text.strip())
    if not m:
        raise RuntimeError("无法解析 MOA 响应")
    data = json.loads(m.group())
    if not isinstance(data, dict):
        raise RuntimeError("MOA 响应不是 JSON 对象")
    return data


def _inner_result(resp: dict[str, Any]) -> Any:
    outer = resp.get("result")
    if isinstance(outer, dict) and "result" in outer:
        return outer.get("result")
    return outer


def _run_backdoor(room_id: str, method: str, *, timeout_ms: int = 60_000) -> Any:
    rid = room_id.strip().replace('"', "")
    if not rid.isdigit():
        raise ValueError(f"roomId 须为数字: {room_id!r}")
    expr = f'return context.getBean("roomUserDao").{method}("{rid}");'
    proc = subprocess.run(
        [
            sys.executable,
            str(MOA),
            "--payload-file",
            str(BACKDOOR_TPL),
            "--service-url",
            "/service/voga-mts-room-backdoor",
            "--moa-method",
            "execute",
            "--moa-time",
            str(timeout_ms),
            "--expr",
            expr,
            "--no-auto-sync-registry",
        ],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        timeout=max(30, timeout_ms // 1000 + 15),
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "MOA 调用失败").strip())
    parsed = _parse_moa_stdout(proc.stdout)
    biz = parsed.get("result")
    if isinstance(biz, dict) and biz.get("ec") not in (0, "0", None):
        raise RuntimeError(f"backdoor ec={biz.get('ec')} em={biz.get('em')}")
    return _inner_result(parsed)


def _admin_user_profile(user_id: str) -> dict[str, str]:
    proc = subprocess.run(
        [sys.executable, str(ADMIN), "--query-user-id", user_id],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        return {"userId": user_id, "nickname": "", "phone": "", "error": proc.stderr or proc.stdout or "查询失败"}
    m = re.search(r"\{[\s\S]*\}$", proc.stdout.strip())
    if not m:
        return {"userId": user_id, "nickname": "", "phone": ""}
    try:
        data = json.loads(m.group())
    except json.JSONDecodeError:
        return {"userId": user_id, "nickname": "", "phone": ""}
    rec = data.get("data") or data.get("result") or data
    if not isinstance(rec, dict):
        return {"userId": user_id, "nickname": "", "phone": ""}
    phone = str(rec.get("phone") or "").strip()
    if "|" in phone:
        phone = phone.split("|", 1)[-1].strip()
    return {
        "userId": user_id,
        "nickname": str(rec.get("nickname") or rec.get("nickName") or rec.get("name") or ""),
        "phone": phone,
    }


def _user_id_list(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, list):
        out: list[str] = []
        for item in raw:
            if isinstance(item, str) and item.strip():
                out.append(item.strip())
            elif isinstance(item, dict):
                el = item.get("element") or item.get("userId")
                if el is not None and str(el).strip():
                    out.append(str(el).strip())
        return out
    return []


def main() -> int:
    parser = argparse.ArgumentParser(description="查询房间在房用户（stage backdoor + 可选 Admin 资料）")
    parser.add_argument("--room-id", required=True, help="房间 roomId（chatroom scene-id）")
    parser.add_argument("--no-profile", action="store_true", help="不查 Admin 昵称/手机号")
    parser.add_argument("--json", action="store_true", help="仅输出 JSON")
    args = parser.parse_args()

    room_id = str(args.room_id).strip()
    user_ids = _user_id_list(_run_backdoor(room_id, "getInRoomUserList"))
    count_raw = _run_backdoor(room_id, "queryInRoomUserCount")
    try:
        count = int(count_raw)
    except (TypeError, ValueError):
        count = len(user_ids)

    users: list[dict[str, str]] = []
    if not args.no_profile:
        for uid in user_ids:
            users.append(_admin_user_profile(uid))
    else:
        users = [{"userId": uid, "nickname": "", "phone": ""} for uid in user_ids]

    payload = {
        "roomId": room_id,
        "inRoomCount": count,
        "userIds": user_ids,
        "users": users,
    }

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    print(f"**roomId={room_id}（stage）在房 {count} 人**")
    print("| userId | 昵称 | 手机号 |")
    print("|--------|------|--------|")
    for u in users:
        print(f"| {u.get('userId', '')} | {u.get('nickname', '')} | {u.get('phone', '')} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())