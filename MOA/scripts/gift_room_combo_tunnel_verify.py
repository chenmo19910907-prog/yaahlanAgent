#!/usr/bin/env python3
"""对照 Tunnel 抓包校验房内连击 ext 字段（dry-run）。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TPL = ROOT / "MOA/templates/礼物-房内连击送礼.json"
META = json.loads(TPL.read_text(encoding="utf-8")).get("_meta") or {}


def main() -> int:
    cmd = [
        sys.executable,
        str(ROOT / "Gift/gift_execute.py"),
        "--scene",
        "chatroom",
        "--sender",
        str(META.get("senderExample")),
        "--receivers",
        str(META.get("receiverExample")),
        "--scene-id",
        str(META.get("roomIdExample")),
        "--gift-id",
        str(META.get("giftId")),
        "--combo-total",
        str(META.get("comboTotalExample", 3)),
        "--combo-id",
        str(META.get("comboIdExample")),
        "--dry-run",
    ]
    out = subprocess.check_output(cmd, text=True)
    data = json.loads(out)
    reqs = data.get("requests") or []
    if len(reqs) != int(META.get("comboTotalExample", 3)):
        print(f"FAIL: requests={len(reqs)}", file=sys.stderr)
        return 1
    for i, req in enumerate(reqs, start=1):
        ext = json.loads(req["ext"])
        need = (
            ext.get("source") == "chatroom"
            and ext.get("comboIndex") == i
            and ext.get("comboId") == META.get("comboIdExample")
            and ext.get("giftNum") == 1
            and ext.get("receiverIds") == META.get("receiverExample")
            and ext.get("room_id") == META.get("roomIdExample")
        )
        if not need:
            print(f"FAIL comboIndex={i} ext={ext}", file=sys.stderr)
            return 1
    print(json.dumps({"ok": True, "hits": len(reqs), "comboId": META.get("comboIdExample")}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())