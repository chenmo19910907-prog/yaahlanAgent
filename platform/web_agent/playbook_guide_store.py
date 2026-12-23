"""Playbook 使用说明：用户可编辑 Markdown，图片落 keynote/assets。"""

from __future__ import annotations

import base64
import json
import re
import uuid
from pathlib import Path
from typing import Any

WEB_AGENT_DIR = Path(__file__).resolve().parent
KEYNOTE_DIR = WEB_AGENT_DIR / "keynote"
GUIDE_DIR = WEB_AGENT_DIR / "data" / "playbook_guides"
REPO_ROOT = WEB_AGENT_DIR.parent.parent

_PLAYBOOK_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,127}$", re.I)
_SAFE_FILENAME_RE = re.compile(r"^[a-zA-Z0-9._-]+$")

# playbookId → 资源配置（扩展时在 registry userGuide 与此处对齐）
_GUIDE_SPECS: dict[str, dict[str, Any]] = {
    "bd_big_r_bd_reward_dispatch": {
        "asset_subdir": "bd_big_r_bd_reward/assets",
        "sync_doc": REPO_ROOT / "documents/Agency/BD大R挖猎-BD下发钻石美金奖励.md",
        "doc_title": "# 如何给挖猎大 R 用户的 BD 下发钻石和美金奖励",
        "doc_preamble": (
            "\n> **环境**：Stage 测试（开发者后台 + MOA）。"
            "规则对照 [`BD系统.md`](./BD系统.md) 第三节「大R 挖猎」、第五节「奖励与到账规则」。  \n"
            "> **截图**：`platform/web_agent/keynote/bd_big_r_bd_reward/assets/`"
            "（文中引用 `/keynote/bd_big_r_bd_reward/assets/…`）。\n\n---\n\n"
        ),
        "doc_section": "## 使用说明",
        "seed_from_sync_doc": True,
    },
    "bd_guild_bd_usd_reward_dispatch": {
        "asset_subdir": "bd_guild_bd_usd_reward/assets",
        "sync_doc": REPO_ROOT / "documents/Agency/BD公会挖猎-BD下发美金奖励.md",
        "doc_title": "# 如何给挖猎公会的 BD 下发美金奖励",
        "doc_preamble": (
            "\n> **环境**：Stage 测试（开发者后台 + MOA）。"
            "规则对照 [`BD系统.md`](./BD系统.md) 第三节「公会挖猎」、第五节「奖励与到账规则」。  \n"
            "> **截图**：`platform/web_agent/keynote/bd_guild_bd_usd_reward/assets/`"
            "（文中引用 `/keynote/bd_guild_bd_usd_reward/assets/…`）。\n\n---\n\n"
        ),
        "doc_section": "## 使用说明",
        "seed_from_sync_doc": True,
    },
}


def _validate_playbook_id(playbook_id: str) -> str:
    pid = str(playbook_id or "").strip()
    if not pid or not _PLAYBOOK_ID_RE.match(pid):
        raise ValueError("invalid playbookId")
    if pid not in _GUIDE_SPECS:
        raise ValueError("playbook guide not configured")
    return pid


def guide_spec(playbook_id: str) -> dict[str, Any]:
    return dict(_GUIDE_SPECS[_validate_playbook_id(playbook_id)])


def _guide_path(playbook_id: str) -> Path:
    _validate_playbook_id(playbook_id)
    return GUIDE_DIR / f"{playbook_id}.md"


def _extract_section_from_sync_doc(spec: dict[str, Any]) -> str:
    sync_path = spec.get("sync_doc")
    if not isinstance(sync_path, Path) or not sync_path.is_file():
        return ""
    text = sync_path.read_text(encoding="utf-8")
    section = str(spec.get("doc_section") or "").strip()
    if not section:
        return text.strip()
    idx = text.find(section)
    if idx < 0:
        return ""
    body = text[idx + len(section) :].strip()
    # 去掉后续其它 ## 节
    m = re.search(r"\n## ", body)
    if m:
        body = body[: m.start()].strip()
    return body


def load_guide_markdown(playbook_id: str) -> str:
    pid = _validate_playbook_id(playbook_id)
    spec = _GUIDE_SPECS[pid]
    path = _guide_path(pid)
    if path.is_file():
        return path.read_text(encoding="utf-8")
    if spec.get("seed_from_sync_doc"):
        seeded = _extract_section_from_sync_doc(spec)
        if seeded:
            GUIDE_DIR.mkdir(parents=True, exist_ok=True)
            path.write_text(seeded, encoding="utf-8")
            return seeded
    return ""


def save_guide_markdown(playbook_id: str, markdown: str) -> None:
    pid = _validate_playbook_id(playbook_id)
    spec = _GUIDE_SPECS[pid]
    body = str(markdown or "")
    GUIDE_DIR.mkdir(parents=True, exist_ok=True)
    _guide_path(pid).write_text(body, encoding="utf-8")
    sync_path = spec.get("sync_doc")
    if isinstance(sync_path, Path):
        title = str(spec.get("doc_title") or "").strip()
        preamble = str(spec.get("doc_preamble") or "")
        section = str(spec.get("doc_section") or "## 使用说明").strip()
        out = f"{title}{preamble}\n{section}\n\n{body.strip()}\n"
        sync_path.parent.mkdir(parents=True, exist_ok=True)
        sync_path.write_text(out, encoding="utf-8")


def _asset_dir(playbook_id: str) -> Path:
    spec = guide_spec(playbook_id)
    sub = str(spec.get("asset_subdir") or "").strip().strip("/")
    if not sub or ".." in sub.split("/"):
        raise ValueError("invalid asset subdir")
    root = KEYNOTE_DIR.resolve()
    target = (KEYNOTE_DIR / sub).resolve()
    if not str(target).startswith(str(root)):
        raise ValueError("invalid asset path")
    target.mkdir(parents=True, exist_ok=True)
    return target


def save_guide_asset(
    playbook_id: str,
    *,
    filename: str = "",
    data: bytes | None = None,
    data_base64: str = "",
    mime: str = "",
) -> dict[str, str]:
    pid = _validate_playbook_id(playbook_id)
    raw = data
    if raw is None:
        b64 = str(data_base64 or "").strip()
        if b64:
            if "," in b64 and b64.startswith("data:"):
                b64 = b64.split(",", 1)[1]
            raw = base64.b64decode(b64)
    if not raw:
        raise ValueError("empty asset data")
    name = str(filename or "").strip()
    if not name:
        ext = ".png"
        mt = str(mime or "").lower()
        if "jpeg" in mt or "jpg" in mt:
            ext = ".jpg"
        elif "gif" in mt:
            ext = ".gif"
        elif "webp" in mt:
            ext = ".webp"
        name = f"paste_{uuid.uuid4().hex[:12]}{ext}"
    if not _SAFE_FILENAME_RE.match(name):
        raise ValueError("invalid filename")
    dest_dir = _asset_dir(pid)
    dest = dest_dir / name
    if dest.exists():
        stem = dest.stem
        suffix = dest.suffix
        dest = dest_dir / f"{stem}_{uuid.uuid4().hex[:6]}{suffix}"
    dest.write_bytes(raw)
    spec = guide_spec(pid)
    sub = str(spec.get("asset_subdir") or "").strip().strip("/")
    url = f"/keynote/{sub}/{dest.name}"
    return {"url": url, "filename": dest.name}


def normalize_guide_save_body(body: Any) -> dict[str, Any] | None:
    if not isinstance(body, dict):
        return None
    playbook_id = str(body.get("playbookId") or body.get("playbook_id") or "").strip()
    if not playbook_id:
        return None
    markdown = body.get("markdown")
    if markdown is not None and not isinstance(markdown, str):
        return None
    return {"playbook_id": playbook_id, "markdown": str(markdown or "")}


def normalize_guide_asset_body(body: Any) -> dict[str, Any] | None:
    if not isinstance(body, dict):
        return None
    playbook_id = str(body.get("playbookId") or body.get("playbook_id") or "").strip()
    if not playbook_id:
        return None
    out: dict[str, Any] = {"playbook_id": playbook_id}
    if "filename" in body:
        out["filename"] = str(body.get("filename") or "").strip()
    if "mime" in body:
        out["mime"] = str(body.get("mime") or "").strip()
    if "data_base64" in body:
        out["data_base64"] = str(body.get("data_base64") or "")
    return out