#!/usr/bin/env python3
"""弹珠礼物：房内1对多、多档、多次、每档数量×收礼人数；Gift→Log draw→MOA 余额验钻。"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

_BJ = ZoneInfo("Asia/Shanghai")
REPO = Path(__file__).resolve().parents[2]
DRAW_RE = re.compile(
    r"orderId=([^,]+), productId=\d+,sendUid=(\d+), receiveUid=(\d+), "
    r"drawIndex=(\d+), diamond=([\d.]+),trajectoryId=([^\s]+)"
)
DEFAULT_TIERS = [
    ("2000", "2005063239", 2000),
    ("5000", "2005063238", 5000),
    ("20000", "2005063212", 20000),
]


def run(cmd: list[str], timeout: int = 120) -> tuple[int, str]:
    p = subprocess.run(
        cmd,
        cwd=str(REPO),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    return p.returncode, (p.stdout or "") + (p.stderr or "")


def json_out(text: str) -> dict[str, Any]:
    i, j = text.find("{"), text.rfind("}")
    if i < 0 or j < i:
        return {}
    return json.loads(text[i : j + 1])


def query_diamond(uid: str) -> int | None:
    rc, out = run(
        [
            "python3",
            "MOA/moa_execute.py",
            "--payload-file",
            "MOA/templates/钻石-查询余额.json",
            "--diamond-query-user-id",
            uid,
        ]
    )
    if rc != 0:
        return None
    data = json_out(out)
    if "diamonds" in data:
        return int(data["diamonds"])
    raw = data.get("raw") or data.get("result") or {}
    if isinstance(raw, dict):
        inner = raw.get("result") if isinstance(raw.get("result"), dict) else raw
        val = inner.get("data")
        if val is not None:
            return int(float(val))
    return None


def send_gift(
    sender: str,
    receivers: list[str],
    room: str,
    gift_id: str,
    num: int,
) -> dict[str, Any]:
    rc, out = run(
        [
            "python3",
            "Gift/gift_execute.py",
            "--scene",
            "chatroom",
            "--sender",
            sender,
            "--receivers",
            ",".join(receivers),
            "--gift-id",
            gift_id,
            "--scene-id",
            room,
            "--num",
            str(num),
        ],
        timeout=90,
    )
    data = json_out(out)
    data["_rc"] = rc
    return data


def fetch_draws(sender: str, receivers: set[str], gift_id: str) -> list[dict[str, Any]]:
    rc, out = run(
        [
            "python3",
            "Log/log_execute.py",
            "--hours",
            "1",
            "--phrase",
            "pinball draw success",
            "--phrase",
            sender,
            "--output",
            "json",
            "--size",
            "300",
        ],
        timeout=90,
    )
    if rc != 0:
        return []
    data = json_out(out)
    hits = data.get("hits") or []
    out_rows: list[dict[str, Any]] = []
    for h in hits:
        line = h.get("line") or ""
        m = DRAW_RE.search(line)
        if not m:
            continue
        oid, su, ru, di, diam, tid = m.groups()
        if su != sender or ru not in receivers:
            continue
        pid_m = re.search(r"productId=(\d+)", line)
        pid = pid_m.group(1) if pid_m else ""
        if pid != gift_id:
            continue
        out_rows.append(
            {
                "orderId": oid,
                "receiveUid": ru,
                "productId": pid,
                "drawIndex": int(di),
                "diamond": float(diam),
                "trajectoryId": tid,
                "timeBeijing": h.get("timeBeijing"),
            }
        )
    return out_rows


def wait_new_order(
    sender: str,
    receivers: set[str],
    seen: set[str],
    t0: float,
    gift_id: str,
    need_draws: int,
    retries: int = 24,
) -> list[dict[str, Any]]:
    min_tb = datetime.fromtimestamp(t0 - 2, tz=_BJ).strftime("%Y-%m-%d %H:%M:%S")
    for _ in range(retries):
        time.sleep(3.0)
        rows = fetch_draws(sender, receivers, gift_id)
        by_oid: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            if (r.get("timeBeijing") or "") < min_tb[:16]:
                continue
            by_oid.setdefault(r["orderId"], []).append(r)
        candidates = [
            (oid, parts)
            for oid, parts in by_oid.items()
            if oid not in seen and parts
        ]
        if not candidates:
            continue
        candidates.sort(key=lambda x: min(p.get("timeBeijing") or "" for p in x[1]))
        oid, _ = candidates[0]
        parts: list[dict[str, Any]] = []
        for _w in range(16):
            time.sleep(2.0)
            parts = [r for r in fetch_draws(sender, receivers, gift_id) if r["orderId"] == oid]
            parts.sort(key=lambda x: (x["receiveUid"], x["drawIndex"]))
            if len(parts) >= need_draws:
                break
        if len(parts) < need_draws:
            continue
        seen.add(oid)
        return parts
    return []


def reward_by_uid(draws: list[dict[str, Any]], receivers: list[str]) -> dict[str, float]:
    acc: dict[str, float] = {u: 0.0 for u in receivers}
    for d in draws:
        acc[d["receiveUid"]] = acc.get(d["receiveUid"], 0.0) + d["diamond"]
    return acc


def expected_sender_delta(
    sender: str,
    total_reward: float,
    cost: int,
    by_uid: dict[str, float],
) -> float:
    self_rw = by_uid.get(sender, 0.0)
    return -cost + total_reward + self_rw


def expected_receiver_delta(
    uid: str,
    sender: str,
    total_reward: float,
    cost: int,
    by_uid: dict[str, float],
) -> float:
    if uid == sender:
        return expected_sender_delta(sender, total_reward, cost, by_uid)
    return by_uid.get(uid, 0.0)


def _eq_delta(actual: int | None, expected: float | None) -> bool:
    if actual is None or expected is None:
        return False
    return actual == int(round(expected))


def run_verify(
    sender: str,
    receivers: list[str],
    room: str,
    num: int,
    repeat_per_tier: int,
    out: Path,
) -> int:
    rcv_set = set(receivers)
    seen_orders: set[str] = set()
    results: list[dict[str, Any]] = []
    fail = 0
    ok = 0
    need_draws = num * len(receivers)

    for tier_name, gift_id, unit_price in DEFAULT_TIERS:
        for n in range(1, repeat_per_tier + 1):
            case_id = f"{tier_name}#{n}"
            cost = unit_price * num * len(receivers)
            before_s = query_diamond(sender)
            before_r = {u: query_diamond(u) for u in receivers}
            if before_s is None or any(before_r[u] is None for u in receivers):
                results.append(
                    {"case": case_id, "pass": False, "error": "query_diamond_before_failed"}
                )
                fail += 1
                continue

            t0 = time.time()
            gift = send_gift(sender, receivers, room, gift_id, num)
            ec = (gift.get("response") or {}).get("ec")
            if ec not in (0, 200, "0", "200"):
                results.append(
                    {
                        "case": case_id,
                        "pass": False,
                        "error": "gift_send_failed",
                        "gift": gift,
                    }
                )
                fail += 1
                continue

            draws = wait_new_order(sender, rcv_set, seen_orders, t0, gift_id, need_draws)
            time.sleep(4.0)
            after_s = query_diamond(sender)
            after_r = {u: query_diamond(u) for u in receivers}

            total_reward = sum(d["diamond"] for d in draws) if draws else None
            by_uid = reward_by_uid(draws, receivers) if draws else {}
            delta_s = (after_s - before_s) if after_s is not None and before_s is not None else None
            delta_r = {
                u: (after_r[u] - before_r[u])
                if after_r[u] is not None and before_r[u] is not None
                else None
                for u in receivers
            }

            exp_delta_s = (
                expected_sender_delta(sender, total_reward, cost, by_uid)
                if total_reward is not None
                else None
            )
            exp_delta_r = {
                u: expected_receiver_delta(u, sender, total_reward or 0, cost, by_uid)
                if total_reward is not None
                else None
                for u in receivers
            }

            traj_all = (
                " | ".join(
                    f"{d['receiveUid']}:{d['trajectoryId']}({d['diamond']:g})"
                    for d in draws
                )
                if draws
                else None
            )

            pass_case = (
                total_reward is not None
                and draws
                and len(draws) >= need_draws
                and _eq_delta(delta_s, exp_delta_s)
                and all(_eq_delta(delta_r[u], exp_delta_r[u]) for u in receivers)
            )

            if pass_case:
                ok += 1
            else:
                fail += 1

            results.append(
                {
                    "case": case_id,
                    "tier": tier_name,
                    "unit_price": unit_price,
                    "num": num,
                    "receiver_count": len(receivers),
                    "cost": cost,
                    "pass": pass_case,
                    "trajectories": traj_all,
                    "reward_total": total_reward,
                    "reward_by_receiver": by_uid,
                    "before": {"sender": before_s, **{f"r_{u}": before_r[u] for u in receivers}},
                    "after": {"sender": after_s, **{f"r_{u}": after_r[u] for u in receivers}},
                    "delta": {"sender": delta_s, **{f"r_{u}": delta_r[u] for u in receivers}},
                    "expected": {
                        "sender": exp_delta_s,
                        **{f"r_{u}": exp_delta_r[u] for u in receivers},
                    },
                    "draw_count": len(draws),
                }
            )
            print(
                f"{case_id}: {'PASS' if pass_case else 'FAIL'} "
                f"draws={len(draws)}/{need_draws} reward={total_reward} cost={cost} "
                f"Δs={delta_s}/{exp_delta_s} "
                + " ".join(
                    f"Δ{u[-3:]}={delta_r[u]}/{exp_delta_r.get(u)}"
                    for u in receivers
                ),
                flush=True,
            )

    summary = {
        "sender": sender,
        "receivers": receivers,
        "room": room,
        "num_per_send": num,
        "repeat_per_tier": repeat_per_tier,
        "total": len(results),
        "pass": ok,
        "fail": fail,
        "results": results,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"pass": ok, "fail": fail, "out": str(out)}, ensure_ascii=False))
    return 0 if fail == 0 else 1


def main() -> int:
    ap = argparse.ArgumentParser(description="弹珠礼物多人多次多档验钻")
    ap.add_argument("--sender", default="100465989")
    ap.add_argument("--receivers", default="100079102,100465989,100006869")
    ap.add_argument("--room-id", default="83652563")
    ap.add_argument("--num", type=int, default=3)
    ap.add_argument("--repeat-per-tier", type=int, default=3)
    ap.add_argument(
        "--out",
        default="",
        help="结果 JSON 路径，默认 .tmp/pinball_multi_verify_result.json",
    )
    args = ap.parse_args()
    receivers = [x.strip() for x in args.receivers.split(",") if x.strip()]
    if not receivers:
        print("receivers 不能为空", file=sys.stderr)
        return 2
    out = Path(args.out) if args.out else REPO / ".tmp/pinball_multi_verify_result.json"
    return run_verify(
        args.sender,
        receivers,
        args.room_id,
        args.num,
        args.repeat_per_tier,
        out,
    )


if __name__ == "__main__":
    raise SystemExit(main())