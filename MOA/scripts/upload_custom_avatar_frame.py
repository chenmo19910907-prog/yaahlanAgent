#!/usr/bin/env python3
"""测试环境上传定制头像框：Admin 清除当前定制 → yaahlan-web POST /v2/custom/uploadCustomAvatarFrame。"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

_REPO = Path(__file__).resolve().parents[2]
_SCRIPTS_DIR = Path(__file__).resolve().parent
_GIFT_DIR = _REPO / "Gift"
if str(_GIFT_DIR) not in sys.path:
    sys.path.insert(0, str(_GIFT_DIR))
if str(_SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPTS_DIR))

from gift.send_stage import (  # noqa: E402
    DEFAULT_PACKAGE_ID,
    StageGiftError,
    get_instance_ip,
    http_post,
    query_user_device,
)

from custom_avatar_frame_presets import (  # noqa: E402
    effect_url,
    frame_style_url,
    nameplate_url,
)

TEMPLATE = _REPO / "MOA/templates/装扮-上传定制头像框.json"
ADMIN = _REPO / "Admin/admin_execute.py"
BACKEND_PATH = "/v2/custom/uploadCustomAvatarFrame"


def _admin_json(argv: list[str]) -> dict[str, Any]:
    cmd = [sys.executable, str(ADMIN), *argv, "--output", "json"]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(_REPO))
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "admin_execute failed").strip())
    return json.loads(proc.stdout)


def clear_custom_avatar_frame(user_id: str, *, reset_cooldown: bool) -> dict[str, Any]:
    out: dict[str, Any] = {"userId": user_id, "steps": []}
    try:
        delete_resp = _admin_json(
            [
                "--delete-custom-prop",
                "--custom-prop-remote-id",
                user_id,
                "--custom-prop-type",
                "HEADER_FRAME",
            ]
        )
        out["steps"].append(
            {"action": "deleteCustomProp", "success": delete_resp.get("success"), "ec": delete_resp.get("ec")}
        )
    except RuntimeError as exc:
        out["steps"].append({"action": "deleteCustomProp", "success": False, "error": str(exc)})
    if reset_cooldown:
        reset_resp = _admin_json(
            [
                "--reset-custom-prop-cooldown",
                "--custom-prop-remote-id",
                user_id,
                "--custom-prop-type",
                "HEADER_FRAME",
            ]
        )
        out["steps"].append(
            {"action": "resetCoolDownProp", "success": reset_resp.get("success"), "ec": reset_resp.get("ec")}
        )
    return out


def _tunnel_example_composite() -> tuple[str, str] | None:
    """MOA 模板内抓包样例的 frameUrl / frameText（铭牌文案烘焙在 svga 内）。"""
    if not TEMPLATE.is_file():
        return None
    try:
        tpl = json.loads(TEMPLATE.read_text(encoding="utf-8"))
        body = (tpl.get("params") or [{}])[0].get("value") or {}
    except (json.JSONDecodeError, IndexError, KeyError, TypeError):
        return None
    frame_url = str(body.get("frameUrl") or "").strip()
    frame_text = str(body.get("frameText") or "").strip()
    if not frame_url or not frame_text:
        return None
    return frame_url, frame_text


def validate_composite_frame_text(*, frame_text: str, frame_url: str) -> None:
    """frameUrl 为 H5 合成产物，铭牌画面与合成时文案一致，不可只改 frameText。"""
    pair = _tunnel_example_composite()
    if not pair:
        return
    example_url, example_text = pair
    url = frame_url.strip()
    if url == example_url or (
        example_url.rsplit("/", 1)[-1].split(".", 1)[0] in url
        and "728E5985-8B14-4D0B-B365-8AE958417413" in url
    ):
        if frame_text.strip() != example_text:
            raise ValueError(
                f"frameUrl 为抓包合成资源（铭牌已烘焙为「{example_text}」），"
                f"与 --frame-text「{frame_text.strip()}」不一致；"
                "须在 H5 用目标铭牌文案重新合成后再传 frameUrl/preViewUrl"
            )


def validate_business_fields(
    *,
    name: str,
    frame_text: str,
    frame_style_id: str,
    nameplate_id: str,
    frame_url: str,
    preview_url: str,
) -> None:
    """与 H5 customizeAvatarFrame 一致：头像框名、样式、铭牌、铭牌文案均须具备。"""
    if not name.strip():
        raise ValueError("缺少头像框名（name）")
    if not frame_text.strip():
        raise ValueError("缺少铭牌文案（frameText）")
    validate_composite_frame_text(frame_text=frame_text, frame_url=frame_url)
    if not frame_style_id.strip():
        raise ValueError("缺少头像框样式 id（--frame-style-id）")
    if not nameplate_id.strip():
        raise ValueError("缺少铭牌 id（--nameplate-id）")
    if frame_style_url(frame_style_id) is None:
        raise ValueError(f"未知头像框样式 id: {frame_style_id}")
    if nameplate_url(nameplate_id) is None:
        raise ValueError(f"未知铭牌 id: {nameplate_id}")
    if not frame_url.strip() or not preview_url.strip():
        raise ValueError(
            "缺少 frameUrl/preViewUrl；须为 App 合成产物（含头像框样式+铭牌+可选特效），不可仅传特效 svga"
        )


def build_upload_body(
    user_id: str,
    *,
    name: str,
    frame_text: str,
    frame_url: str,
    preview_url: str,
    upload_level: str,
    area: str,
    lang: str,
) -> dict[str, Any]:
    device = query_user_device(user_id)
    os_type = (device.get("osType") or "android").lower()
    body: dict[str, Any] = {
        "userId": user_id,
        "uid": user_id,
        "_uid_": user_id,
        "name": name,
        "frameText": frame_text,
        "frameUrl": frame_url,
        "preViewUrl": preview_url,
        "uploadLevel": upload_level,
        "area": area,
        "lang": lang,
        "appId": "2005",
        "clientType": "2",
        "dataType": "json",
        "originRsp": 1,
        "netQuality": 4,
        "localTime": int(time.time() * 1000),
        "timeZone": "Asia/Shanghai",
        "country": "B1",
        "appVersion": device.get("appVersion") or "2.6.8",
        "osType": os_type,
        "os": os_type,
        "osVersion": device.get("rom") or "26.5.2",
        "rom": device.get("rom") or "26.5.2",
        "model": device.get("model") or "iPhone 12",
        "deviceId": device.get("deviceId") or "",
        "mmuid": device.get("deviceId") or "",
        "imsi": 0,
        "_version_": 1000,
    }
    return body


def upload_custom_avatar_frame(body: dict[str, Any], *, package_id: str = DEFAULT_PACKAGE_ID) -> dict[str, Any]:
    user_id = str(body["userId"])
    instance_ip = get_instance_ip()
    resp = http_post(instance_ip, BACKEND_PATH, user_id, package_id, body)
    return {"instance_ip": instance_ip, "response": resp}


def main() -> int:
    parser = argparse.ArgumentParser(description="测试环境上传定制头像框（先清除再上传）")
    parser.add_argument("--user-id", required=True, help="用户 userId")
    parser.add_argument("--name", required=True, help="头像框名（H5 avatarNickname → API name）")
    parser.add_argument("--frame-text", required=True, help="铭牌文案（H5 nickname → API frameText）")
    parser.add_argument("--frame-style-id", required=True, help="头像框样式 id，如 group-1-1")
    parser.add_argument("--nameplate-id", required=True, help="铭牌样式 id，如 nameplate-bottom-1")
    parser.add_argument(
        "--effect-id",
        default="",
        help="可选特效 id（如 vip89-1）；实际上传 frameUrl 须为含特效的合成 svga",
    )
    parser.add_argument("--frame-url", required=True, help="合成后 svga（frameUrl）")
    parser.add_argument("--preview-url", required=True, help="合成后预览图（preViewUrl）")
    parser.add_argument("--upload-level", default="all", help="uploadLevel，默认 all")
    parser.add_argument("--area", default="MENA")
    parser.add_argument("--lang", default="en")
    parser.add_argument("--skip-clear", action="store_true", help="跳过清除当前定制头像框")
    parser.add_argument(
        "--no-reset-cooldown",
        action="store_true",
        help="清除后不重置上传冷却（默认清除后会 resetCoolDownProp）",
    )
    parser.add_argument("--dry-run", action="store_true", help="仅组装 body，不 POST")
    args = parser.parse_args()

    user_id = str(args.user_id).strip()
    result: dict[str, Any] = {"userId": user_id, "ok": False}

    try:
        validate_business_fields(
            name=args.name,
            frame_text=args.frame_text,
            frame_style_id=args.frame_style_id,
            nameplate_id=args.nameplate_id,
            frame_url=args.frame_url,
            preview_url=args.preview_url,
        )
    except ValueError as exc:
        print(json.dumps({"ok": False, "step": "validate", "error": str(exc)}, ensure_ascii=False))
        return 1

    if args.effect_id and effect_url(args.effect_id) is None:
        print(
            json.dumps(
                {"ok": False, "step": "validate", "error": f"未知特效 id: {args.effect_id}"},
                ensure_ascii=False,
            )
        )
        return 1

    result["preset"] = {
        "frameStyleId": args.frame_style_id,
        "nameplateId": args.nameplate_id,
        "effectId": args.effect_id or None,
    }

    if not args.skip_clear:
        try:
            result["clear"] = clear_custom_avatar_frame(
                user_id, reset_cooldown=not args.no_reset_cooldown
            )
        except RuntimeError as exc:
            print(json.dumps({"ok": False, "step": "clear", "error": str(exc)}, ensure_ascii=False))
            return 1

    body = build_upload_body(
        user_id,
        name=args.name,
        frame_text=args.frame_text,
        frame_url=args.frame_url,
        preview_url=args.preview_url,
        upload_level=args.upload_level,
        area=args.area,
        lang=args.lang,
    )
    result["body"] = body

    if args.dry_run:
        result["ok"] = True
        result["dryRun"] = True
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    try:
        upload_result = upload_custom_avatar_frame(body)
    except StageGiftError as exc:
        print(json.dumps({"ok": False, "step": exc.step, "error": exc.message}, ensure_ascii=False))
        return 1

    resp = upload_result.get("response") or {}
    result["upload"] = upload_result
    result["ok"] = resp.get("success") is True or resp.get("ec") in (0, 200)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())