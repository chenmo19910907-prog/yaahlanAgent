#!/usr/bin/env python3
"""歌唱大赛 H5：查询指定赛段参赛选手榜（getAllContestants）。"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
SERVICE = "/service/vas/external/sing-contest"
PAGED_STAGES = frozenset({"sign", "sea"})


def _run_generative(*, method: str, body: dict[str, Any]) -> dict[str, Any]:
    proc = subprocess.run(
        [
            sys.executable,
            str(REPO / "MOA-generative/scripts/run_generative_moa.py"),
            "--url",
            SERVICE,
            "--method",
            method,
            "--body-json",
            json.dumps(body, ensure_ascii=False, separators=(",", ":")),
            "--timeout-ms",
            "30000",
            "--strict",
            "0",
        ],
        cwd=str(REPO),
        capture_output=True,
        text=True,
        timeout=90,
    )
    raw = (proc.stdout or "").strip()
    if not raw:
        raw = (proc.stderr or "").strip()
    if proc.returncode != 0:
        raise RuntimeError(raw[-800:] or "MOA 调用失败")
    start = raw.find("{")
    if start < 0:
        raise RuntimeError(f"无 JSON 输出: {raw[-400:]}")
    return json.loads(raw[start:])


def _business(resp: dict[str, Any]) -> dict[str, Any]:
    biz = resp.get("business")
    if not isinstance(biz, dict):
        biz = (resp.get("raw") or {}).get("result") or {}
    if not isinstance(biz, dict):
        raise RuntimeError("无法解析 business 响应")
    ec = biz.get("ec")
    if ec not in (0, 200, "0", "200"):
        raise RuntimeError(f"业务失败 ec={ec} em={biz.get('em')}")
    data = biz.get("data")
    if not isinstance(data, dict):
        raise RuntimeError("response.data 不是对象")
    return data


def _h5_body(
    user_id: str,
    *,
    stage: str,
    last_offset: str = "",
    voted_contestants: int = 0,
    keyword: str = "",
    page_size: int = 20,
) -> dict[str, Any]:
    body: dict[str, Any] = {
        "userId": str(user_id).strip(),
        "lang": "en",
        "appVersion": "999",
        "area": "MENA",
        "stage": stage,
        "lastOffset": last_offset if last_offset is not None else "",
        "votedContestants": int(voted_contestants),
        "pageSize": page_size,
    }
    if keyword:
        body["keyword"] = keyword.strip()
    return body


def resolve_current_stage(user_id: str) -> str:
    data = _business(_run_generative(method="homePage", body=_h5_body(user_id, stage="")))
    stage = str(data.get("currentStage") or "").strip()
    if not stage:
        raise RuntimeError("homePage 未返回 currentStage")
    return stage


def fetch_contestants_page(
    user_id: str,
    *,
    stage: str,
    last_offset: str = "",
    voted_contestants: int = 0,
    keyword: str = "",
    page_size: int = 20,
) -> dict[str, Any]:
    return _business(
        _run_generative(
            method="getAllContestants",
            body=_h5_body(
                user_id,
                stage=stage,
                last_offset=last_offset,
                voted_contestants=voted_contestants,
                keyword=keyword,
                page_size=page_size,
            ),
        )
    )


def fetch_all_contestants(
    user_id: str,
    *,
    stage: str,
    voted_contestants: int = 0,
    keyword: str = "",
    page_size: int = 20,
    max_pages: int = 50,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    last_meta: dict[str, Any] = {}
    offset = ""
    for _ in range(max_pages):
        page = fetch_contestants_page(
            user_id,
            stage=stage,
            last_offset=offset,
            voted_contestants=voted_contestants,
            keyword=keyword,
            page_size=page_size,
        )
        last_meta = page
        chunk = page.get("contestants") or []
        if isinstance(chunk, list):
            rows.extend(chunk)
        has_next = int(page.get("hasNext") or 0)
        if stage not in PAGED_STAGES or has_next != 1:
            break
        offset = str(page.get("nextOffset") or "")
        if not offset:
            break
    return rows, last_meta


def main() -> int:
    parser = argparse.ArgumentParser(description="歌唱大赛 H5 参赛选手榜 getAllContestants")
    parser.add_argument("--user-id", required=True, help="观看用户 userId（对齐 H5 登录态）")
    parser.add_argument("--stage", help="赛段 type：sea/advance80to40/…；省略且 --auto-stage 时走 homePage")
    parser.add_argument(
        "--auto-stage",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="未指定 --stage 时从 homePage.currentStage 解析（默认开启）",
    )
    parser.add_argument("--last-offset", default="", help="分页偏移，首页传空")
    parser.add_argument("--voted-only", action="store_true", help="仅返回我投票过的选手")
    parser.add_argument("--keyword", default="", help="昵称/userId 搜索")
    parser.add_argument("--page-size", type=int, default=20)
    parser.add_argument("--all-pages", action="store_true", help="sign/sea 等分页赛段拉全量")
    args = parser.parse_args()

    user_id = str(args.user_id).strip()
    stage = str(args.stage or "").strip()
    if not stage:
        if not args.auto_stage:
            raise SystemExit("须指定 --stage 或启用 --auto-stage")
        stage = resolve_current_stage(user_id)

    voted = 1 if args.voted_only else 0
    if args.all_pages:
        contestants, meta = fetch_all_contestants(
            user_id,
            stage=stage,
            voted_contestants=voted,
            keyword=args.keyword,
            page_size=args.page_size,
        )
        out = {
            "ok": True,
            "userId": user_id,
            "stage": stage,
            "total": len(contestants),
            "advanceTitle": meta.get("advanceTitle"),
            "disuseTitle": meta.get("disuseTitle"),
            "contestants": contestants,
            "httpPath": "/yaahlan/activity/singContest/getAllContestants",
            "moa": {"url": SERVICE, "method": "getAllContestants"},
        }
    else:
        data = fetch_contestants_page(
            user_id,
            stage=stage,
            last_offset=args.last_offset,
            voted_contestants=voted,
            keyword=args.keyword,
            page_size=args.page_size,
        )
        contestants = data.get("contestants") or []
        out = {
            "ok": True,
            "userId": user_id,
            "stage": stage,
            "hasNext": data.get("hasNext"),
            "nextOffset": data.get("nextOffset"),
            "count": len(contestants) if isinstance(contestants, list) else 0,
            "advanceTitle": data.get("advanceTitle"),
            "disuseTitle": data.get("disuseTitle"),
            "contestants": contestants,
            "httpPath": "/yaahlan/activity/singContest/getAllContestants",
            "moa": {"url": SERVICE, "method": "getAllContestants"},
        }

    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1) from exc