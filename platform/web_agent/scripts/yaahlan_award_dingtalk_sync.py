#!/usr/bin/env python3
"""评优稿 DingTalk ↔ 仓库 Markdown：以在线手动删改为准，避免整篇覆写回滚。"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

_REPO = Path(__file__).resolve().parents[3]
_META = _REPO / "platform/web_agent/config/dingtalk_doc_N7dx2rn0.json"
_DEFAULT_MD = _REPO / "platform/web_agent/config/yaahlan_agent_award_draft.md"


def _load_meta() -> dict:
    if not _META.is_file():
        raise SystemExit(f"缺少配置: {_META}")
    return json.loads(_META.read_text(encoding="utf-8"))


def _md_path(meta: dict) -> Path:
    rel = (meta.get("markdown_file") or "").strip()
    return (_REPO / rel) if rel else _DEFAULT_MD


def _extract_text_from_asl(elem, lines: list[str], in_list: bool) -> bool:
    """极简 ASL → Markdown（段落/标题/列表）。"""
    if isinstance(elem, str):
        t = elem.strip()
        if t:
            lines.append(t)
        return in_list
    if not isinstance(elem, list) or not elem:
        return in_list
    tag = elem[0] if elem else ""
    if tag == "h" and len(elem) > 1:
        attrs = elem[1] if isinstance(elem[1], dict) else {}
        level = int(attrs.get("level", 2) or 2)
        level = max(1, min(level, 4))
        buf: list[str] = []

        def collect(x):
            if isinstance(x, str):
                buf.append(x)
            elif isinstance(x, list):
                for y in x:
                    collect(y)

        for i in range(2, len(elem)):
            collect(elem[i])
        text = "".join(buf).strip()
        if text:
            lines.append("#" * level + " " + text)
            lines.append("")
        return False
    if tag == "p":
        buf: list[str] = []

        def collect(x):
            if isinstance(x, str):
                buf.append(x)
            elif isinstance(x, list) and x and x[0] != "img":
                for y in x:
                    collect(y)

        for i in range(2, len(elem)):
            collect(elem[i])
        text = "".join(buf).strip()
        if text:
            if in_list:
                lines.append(f"- {text}")
            else:
                lines.append(text)
                lines.append("")
        return in_list
    if tag in ("ul", "ol"):
        for i in range(2, len(elem)):
            _extract_text_from_asl(elem[i], lines, True)
        lines.append("")
        return False
    if tag == "li":
        for i in range(2, len(elem)):
            _extract_text_from_asl(elem[i], lines, True)
        return True
    for i in range(1, len(elem)):
        in_list = _extract_text_from_asl(elem[i], lines, in_list)
    return in_list


def _asl_to_markdown(content: dict) -> str:
    main_key = content.get("main")
    parts = content.get("parts") or {}
    main_part = parts.get(main_key) if main_key else None
    if not isinstance(main_part, dict):
        return ""
    data = main_part.get("data") or {}
    body = data.get("body") or []
    lines: list[str] = []
    for block in body:
        _extract_text_from_asl(block, lines, False)
    text = "\n".join(lines)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text + "\n" if text else ""


def cmd_pull() -> int:
    meta = _load_meta()
    node_id = meta["node_id"]
    out_path = _md_path(meta)

    if str(_REPO / "scripts") not in sys.path:
        sys.path.insert(0, str(_REPO / "scripts"))
    if str(_REPO / "platform/mcp_notable_read") not in sys.path:
        sys.path.insert(0, str(_REPO / "platform/mcp_notable_read"))

    try:
        import httpx
        from dingtalk_kb_source import resolve_dingtalk_cookie
        from notable_client import USER_AGENT, fetch_dentry_key_from_mainsite
    except ImportError as exc:
        print(f"[FAIL] 依赖缺失: {exc}", file=sys.stderr)
        return 1

    cookie = resolve_dingtalk_cookie()

    import asyncio

    async def _fetch_content() -> dict:
        dentry_key = await fetch_dentry_key_from_mainsite(node_id, cookie)
        headers = {
            "cookie": cookie,
            "user-agent": USER_AGENT,
            "a-dentry-key": dentry_key,
            "content-type": "application/json",
            "origin": "https://alidocs.dingtalk.com",
            "referer": f"https://alidocs.dingtalk.com/i/nodes/{node_id}",
        }
        async with httpx.AsyncClient(verify=False, timeout=90.0) as client:
            resp = await client.post(
                "https://alidocs.dingtalk.com/api/document/data",
                headers=headers,
                json={"fetchBody": True},
            )
            if resp.status_code in (401, 403):
                raise RuntimeError("DINGTALK_COOKIE 无效或已过期")
            resp.raise_for_status()
            payload = resp.json()
        data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
        doc_content = data.get("documentContent") if isinstance(data.get("documentContent"), dict) else {}
        checkpoint = doc_content.get("checkpoint") if isinstance(doc_content.get("checkpoint"), dict) else {}
        raw = checkpoint.get("content")
        if isinstance(raw, str) and raw.strip().startswith("{"):
            return json.loads(raw)
        raise RuntimeError("checkpoint 无内联 content")

    try:
        content = asyncio.run(_fetch_content())
    except Exception as exc:
        print(
            "[FAIL] 无法读取在线文档（多为 DINGTALK_COOKIE 过期）。"
            "请在浏览器登录 alidocs 后更新 Cookie（.cursor/.mcp.secrets.json 或 "
            "~/.dingtalk_doc_cookie），再执行 pull。\n"
            f"详情: {exc}",
            file=sys.stderr,
        )
        return 2

    md = ""
    if content:
        md = _asl_to_markdown(content)

    if not md.strip():
        print(
            "[FAIL] 未能从 checkpoint 解析正文；请勿用仓库旧稿整篇 push 覆盖在线手工修改。",
            file=sys.stderr,
        )
        return 3

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(md, encoding="utf-8")
    meta["last_pull_at"] = __import__("datetime").datetime.now().astimezone().isoformat()
    meta["last_pull_bytes"] = len(md.encode("utf-8"))
    _META.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[OK] 已同步 {len(md)} 字符 → {out_path.relative_to(_REPO)}")
    return 0


def cmd_push() -> int:
    meta = _load_meta()
    md_path = _md_path(meta)
    if not md_path.is_file():
        print(f"[FAIL] 本地稿不存在: {md_path}", file=sys.stderr)
        return 1
    if not meta.get("last_pull_at"):
        print(
            "[FAIL] 尚未 pull 过在线正文；禁止 push，避免用旧模板覆盖你的手工删改。"
            "请先: python3 platform/web_agent/scripts/yaahlan_award_dingtalk_sync.py pull",
            file=sys.stderr,
        )
        return 2

    gw = _REPO / "platform/dingtalk_gateway"
    if str(gw) not in sys.path:
        sys.path.insert(0, str(gw))

    from alidocs_doc_overwrite import overwrite_markdown  # noqa: E402

    doc_key = meta["doc_key"]
    content = md_path.read_text(encoding="utf-8")
    import asyncio

    try:
        asyncio.run(overwrite_markdown(doc_key=doc_key, markdown=content))
    except Exception as exc:
        print(f"[FAIL] 覆写失败: {exc}", file=sys.stderr)
        return 3
    print(f"[OK] 已 push → {meta.get('url', doc_key)}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="评优稿 DingTalk 同步（先 pull，再改，再 push）")
    parser.add_argument("action", choices=("pull", "push"))
    args = parser.parse_args()
    if args.action == "pull":
        return cmd_pull()
    return cmd_push()


if __name__ == "__main__":
    raise SystemExit(main())