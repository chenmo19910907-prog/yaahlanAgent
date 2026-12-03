"""房内礼物连击：对齐抓包 /v2/gift/send ext.comboId + comboIndex。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
_GIFT_DIR = _REPO / "Gift"
if str(_GIFT_DIR) not in sys.path:
    sys.path.insert(0, str(_GIFT_DIR))

from gift.send_stage import StageGiftError, build_parser, run  # noqa: E402


def _template_defaults(payload_file: str | None) -> dict[str, Any]:
    if not payload_file:
        return {}
    path = Path(payload_file)
    if not path.is_file():
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    meta = data.get("_meta") if isinstance(data, dict) else None
    return meta if isinstance(meta, dict) else {}


def run_gift_room_combo(args: argparse.Namespace) -> int:
    meta = _template_defaults(getattr(args, "payload_file", None))
    sender = (args.gift_combo_sender or meta.get("senderExample") or "").strip()
    receiver = (args.gift_combo_receiver or meta.get("receiverExample") or "").strip()
    room_id = (args.gift_combo_room_id or meta.get("roomIdExample") or "").strip()
    gift_id = (args.gift_combo_gift_id or meta.get("giftId") or "").strip()
    total = args.gift_combo_total
    if total is None:
        total = int(meta.get("comboTotalExample") or 3)
    if not sender or not receiver or not room_id or not gift_id:
        print(
            "房内连击送礼须 --gift-combo-sender / --gift-combo-receiver / "
            "--gift-combo-room-id / --gift-combo-gift-id（或模板 _meta 示例）",
            file=sys.stderr,
        )
        return 2

    argv = [
        "--scene",
        "chatroom",
        "--sender",
        sender,
        "--receivers",
        receiver,
        "--gift-id",
        gift_id,
        "--scene-id",
        room_id,
        "--num",
        "1",
        "--combo-total",
        str(int(total)),
    ]
    if getattr(args, "gift_combo_dry_run", False):
        argv.append("--dry-run")
    if args.gift_combo_id:
        argv.extend(["--combo-id", args.gift_combo_id.strip()])
    gift_args = build_parser().parse_args(argv)
    try:
        run(gift_args)
    except StageGiftError as exc:
        print(json.dumps({"ok": False, "step": exc.step, "error": exc.message}, ensure_ascii=False))
        return 1
    return 0