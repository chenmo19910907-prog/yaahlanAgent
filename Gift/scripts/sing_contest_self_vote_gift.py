#!/usr/bin/env python3
"""歌唱大赛：房间内自送投票礼（1 个礼物 = 1 票，须 MSE allowSelfVote=true）。"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "platform" / "dingtalk_gateway"))

from repo_paths import (  # noqa: E402
    gift_execute_path,
    gift_module_dir,
    get_repo_root,
    moa_execute_path,
    moa_template,
    mse_execute_path,
)

sys.path.insert(0, str(gift_module_dir()))
from gift.send_stage import query_gift  # noqa: E402

DEFAULT_GIFT_ID = "2005063271"
MSE_CONFIG_KEY = "activityConfig.SingContest"
MSE_APP_KEY = "momo.bpm.biz.gameplatform.overseas-voga-mts-vas"


def run_json(cmd: list[str], *, timeout: int = 180) -> dict[str, Any]:
    proc = subprocess.run(
        cmd,
        cwd=str(get_repo_root()),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    text = (proc.stdout or "").strip()
    if not text:
        text = (proc.stderr or "").strip()
    prefer = "[" if "mse_execute.py" in " ".join(cmd) else "{"
    candidates = (prefer, "[" if prefer == "{" else "{")
    data = None
    for opener in candidates:
        start = text.find(opener)
        if start < 0:
            continue
        try:
            data, _ = json.JSONDecoder().raw_decode(text[start:])
            break
        except json.JSONDecodeError:
            continue
    if data is None:
        raise RuntimeError(f"命令无 JSON: {' '.join(cmd[-6:])} :: {text[-400:]}")
    if proc.returncode != 0 and not data.get("ok") and data.get("ec") not in (0, 200):
        raise RuntimeError(f"命令失败 exit={proc.returncode}: {text[-400:]}")
    return data


def fetch_vote_gift_id_from_mse() -> str:
    out = run_json(
        [
            sys.executable,
            str(mse_execute_path()),
            "--namespace",
            "Application",
            "--config-key",
            MSE_CONFIG_KEY,
            "--app-key",
            MSE_APP_KEY,
            "--cluster",
            "stage",
            "--env",
            "alpha",
            "--region",
            "alpha",
            "--grep",
            "giftIds",
            "--output",
            "json",
        ]
    )
    rows = out if isinstance(out, list) else out.get("data") or []
    if not rows:
        return DEFAULT_GIFT_ID
    raw = rows[0].get("configValue") or ""
    cfg = json.loads(raw) if isinstance(raw, str) else raw
    gift_ids = cfg.get("giftIds") or []
    if gift_ids:
        return str(gift_ids[0]).strip()
    return DEFAULT_GIFT_ID


def resolve_room_id(user_id: str, room_id: str | None) -> str:
    if room_id and str(room_id).strip():
        return str(room_id).strip()
    data = run_json(
        [
            sys.executable,
            str(moa_execute_path()),
            "--payload-file",
            str(moa_template("房间-创建房间.json")),
            "--room-create-user-id",
            user_id,
        ]
    )
    result = data.get("result") or data
    inner = result.get("result") or result
    rid = (inner.get("data") or {}).get("roomId")
    if not rid:
        raise RuntimeError(f"getUserCreateRoom 无 roomId: {data}")
    return str(rid)


def send_self_vote_gift(
    *,
    user_id: str,
    room_id: str,
    gift_id: str,
    num: int,
    dry_run: bool,
) -> dict[str, Any]:
    cmd = [
        sys.executable,
        str(gift_execute_path()),
        "--scene",
        "chatroom",
        "--sender",
        user_id,
        "--receivers",
        user_id,
        "--gift-id",
        gift_id,
        "--scene-id",
        room_id,
        "--num",
        str(num),
    ]
    if dry_run:
        cmd.insert(2, "--dry-run")
    return run_json(cmd)


def main() -> int:
    parser = argparse.ArgumentParser(description="歌唱大赛房间内自投投票礼（1 礼 = 1 票）")
    parser.add_argument("--user-id", required=True, help="选手/送礼人 userId（收礼人同为该 userId）")
    parser.add_argument("--room-id", default="", help="房间 ID；空则 MOA getUserCreateRoom")
    parser.add_argument("--num", type=int, default=1, help="礼物数量（= 增加票数）")
    parser.add_argument("--gift-id", default="", help="投票礼物 productId；空则读 MSE giftIds[0]")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    if args.num < 1:
        raise SystemExit("--num 须 >= 1")

    gift_id = (args.gift_id or "").strip() or fetch_vote_gift_id_from_mse()
    room_id = resolve_room_id(args.user_id, args.room_id or None)
    meta = query_gift(gift_id)
    gift_name = str(meta.get("productName") or gift_id)

    out = send_self_vote_gift(
        user_id=args.user_id,
        room_id=room_id,
        gift_id=gift_id,
        num=args.num,
        dry_run=args.dry_run,
    )

    summary = {
        "ok": out.get("ok", True),
        "userId": args.user_id,
        "roomId": room_id,
        "giftId": gift_id,
        "giftName": gift_name,
        "num": args.num,
        "voteRule": "1 gift = 1 vote (activityConfig.SingContest.giftIds, allowSelfVote)",
        "tunnelAlign": "/v2/gift/send chatroom sender=receivers=self",
        "dryRun": args.dry_run,
        "gift_execute": out,
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())