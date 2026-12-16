#!/usr/bin/env python3
"""歌唱大赛 H5 投票弹窗：votePreview（可选）+ castVote 投票。"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "MOA" / "scripts"))

from sing_contest_list_stage_contestants import (  # noqa: E402
    _business,
    _run_generative,
    resolve_current_stage,
)

SERVICE = "/service/vas/external/sing-contest"
HTTP_CAST = "/yaahlan/activity/singContest/castVote"
HTTP_PREVIEW = "/yaahlan/activity/singContest/votePreview"
_CAST_VOTE_URL_MARK = "singContest/castVote"


def _safe_json_loads(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def _request_body_from_tunnel_item(item: dict[str, Any]) -> dict[str, Any] | None:
    req = item.get("request")
    if isinstance(req, dict):
        for key in ("body", "requestBody", "param", "data", "json"):
            inner = _safe_json_loads(req.get(key))
            if inner:
                return inner
        if "userId" in req:
            return req
    parsed = _safe_json_loads(req)
    if parsed:
        return parsed
    return None


def fetch_tunnel_item_from_url(
    tunnel_url: str,
    voter_user_id: str,
    *,
    window_sec: int = 120,
) -> dict[str, Any]:
    sys.path.insert(0, str(REPO / "Tunnel"))
    from tunnel.client import fetch_request_by_browser_url
    from tunnel.env import load_local_env

    load_local_env(str(REPO / "Tunnel"))
    item = fetch_request_by_browser_url(
        tunnel_url,
        momoid=str(voter_user_id).strip(),
        window_sec=window_sec,
    )
    body = _request_body_from_tunnel_item(item)
    if not body:
        raise RuntimeError("Tunnel 条目中无法解析 request body")
    resp = _safe_json_loads(item.get("response"))
    return {
        "tunnelRequestId": item.get("_id"),
        "tunnelTime": item.get("time"),
        "tunnelUrl": str(item.get("url") or ""),
        "requestBody": body,
        "response": resp,
        "rawItem": item,
    }


def fetch_cast_vote_from_tunnel(
    voter_user_id: str,
    *,
    since_sec: int = 3600,
    keyword: str = "castVote",
) -> dict[str, Any]:
    sys.path.insert(0, str(REPO / "Tunnel"))
    from tunnel.client import list_requests, normalize_request_list, tunnel_success
    from tunnel.env import load_local_env

    load_local_env(str(REPO / "Tunnel"))
    base_url = os.environ.get("TUNNEL_BASE_URL", "https://tunnel.wemomo.com").strip()
    start_time = int(time.time()) - int(since_sec)
    payload = list_requests(
        base_url=base_url,
        momoid=str(voter_user_id).strip(),
        start_time=start_time,
        keyword=keyword,
        auto_refresh=True,
    )
    if not tunnel_success(payload.get("ec")):
        raise RuntimeError(f"Tunnel ec={payload.get('ec')} em={payload.get('em')}")
    items = normalize_request_list(payload)
    for item in sorted(items, key=lambda x: str(x.get("time", "")), reverse=True):
        url = str(item.get("url") or "")
        if _CAST_VOTE_URL_MARK not in url and keyword not in url:
            continue
        body = _request_body_from_tunnel_item(item)
        if not body:
            continue
        resp = _safe_json_loads(item.get("response"))
        return {
            "tunnelRequestId": item.get("_id"),
            "tunnelTime": item.get("time"),
            "tunnelUrl": url,
            "requestBody": body,
            "response": resp,
        }
    raise RuntimeError(f"Tunnel 近 {since_sec}s 无 {_CAST_VOTE_URL_MARK} 抓包（momoid={voter_user_id}）")


def cast_vote_from_tunnel_body(body: dict[str, Any]) -> dict[str, Any]:
    resp = _run_generative(method="castVote", body=body)
    data = _business(resp)
    return {
        "ok": True,
        "httpPath": HTTP_CAST,
        "moa": {"url": SERVICE, "method": "castVote"},
        "request": body,
        "data": data,
    }


def _base_h5(user_id: str, *, stage: str) -> dict[str, Any]:
    return {
        "userId": str(user_id).strip(),
        "lang": "en",
        "appVersion": "999",
        "area": "MENA",
        "stage": stage,
    }


def cast_vote(
    voter_user_id: str,
    contestant_user_id: str,
    *,
    stage: str,
    vote_num: int = 1,
) -> dict[str, Any]:
    body = {
        **_base_h5(voter_user_id, stage=stage),
        "remoteUserId": str(contestant_user_id).strip(),
        "voteNum": int(vote_num),
    }
    resp = _run_generative(method="castVote", body=body)
    data = _business(resp)
    return {
        "ok": True,
        "httpPath": HTTP_CAST,
        "moa": {"url": SERVICE, "method": "castVote"},
        "request": body,
        "data": data,
    }


def vote_preview(
    voter_user_id: str,
    contestant_user_id: str,
    *,
    stage: str,
    vote_num: int = 1,
) -> dict[str, Any]:
    body = {
        **_base_h5(voter_user_id, stage=stage),
        "targetUserId": str(contestant_user_id).strip(),
        "voteNum": int(vote_num),
    }
    resp = _run_generative(method="votePreview", body=body)
    data = _business(resp)
    return {
        "ok": True,
        "httpPath": HTTP_PREVIEW,
        "moa": {"url": SERVICE, "method": "votePreview"},
        "request": body,
        "data": data,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="歌唱大赛投票弹窗 castVote（默认 100465989→100079102 1票）")
    parser.add_argument("--voter-user-id", default="100465989", help="投票人 userId")
    parser.add_argument(
        "--contestant-user-id",
        "--remote-user-id",
        dest="contestant_user_id",
        default="100079102",
        help="被投选手 userId（castVote 字段 remoteUserId）",
    )
    parser.add_argument("--vote-num", type=int, default=1, help="投票数，默认 1")
    parser.add_argument("--stage", default="", help="赛段 type；空则 homePage 取 currentStage")
    parser.add_argument("--preview", action="store_true", help="仅 votePreview，不 castVote")
    parser.add_argument("--skip-preview", action="store_true", help="跳过 votePreview，直接 castVote")
    parser.add_argument(
        "--from-tunnel",
        action="store_true",
        help="从 Tunnel 拉最近 castVote 抓包 body 再 MOA 试跑（须 tunnel_login_session）",
    )
    parser.add_argument(
        "--tunnel-url",
        default="",
        help="浏览器 Tunnel 单条链接（/request/<_id>?req_time=...），按抓包 body MOA 试跑",
    )
    parser.add_argument("--tunnel-since", type=int, default=3600, help="--from-tunnel 回溯秒数，默认 3600")
    args = parser.parse_args()

    stage = (args.stage or "").strip() or resolve_current_stage(args.voter_user_id)
    out: dict[str, Any] = {
        "voterUserId": args.voter_user_id,
        "contestantUserId": args.contestant_user_id,
        "stage": stage,
        "voteNum": args.vote_num,
    }

    try:
        tunnel_url = (args.tunnel_url or "").strip()
        if tunnel_url or args.from_tunnel:
            if tunnel_url:
                out["tunnel"] = fetch_tunnel_item_from_url(tunnel_url, args.voter_user_id)
            else:
                out["tunnel"] = fetch_cast_vote_from_tunnel(
                    args.voter_user_id,
                    since_sec=args.tunnel_since,
                )
            body = out["tunnel"]["requestBody"]
            out["stage"] = str(body.get("stage") or out["stage"])
            out["contestantUserId"] = str(
                body.get("remoteUserId") or body.get("targetUserId") or out["contestantUserId"]
            )
            out["cast"] = cast_vote_from_tunnel_body(body)
            out["ok"] = True
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        if not args.skip_preview:
            out["preview"] = vote_preview(
                args.voter_user_id,
                args.contestant_user_id,
                stage=stage,
                vote_num=args.vote_num,
            )
        if args.preview:
            out["ok"] = True
            print(json.dumps(out, ensure_ascii=False, indent=2))
            return 0
        out["cast"] = cast_vote(
            args.voter_user_id,
            args.contestant_user_id,
            stage=stage,
            vote_num=args.vote_num,
        )
        out["ok"] = True
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 0
    except Exception as exc:  # noqa: BLE001
        out["ok"] = False
        out["error"] = str(exc)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())