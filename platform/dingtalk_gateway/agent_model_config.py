"""钉钉网关 Agent 默认模型（与 Cursor Agent Router 的 auto 对齐）。"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from env_loader import GATEWAY_DIR

WEB_AGENT_CONFIG = GATEWAY_DIR.parent / "web_agent" / "config.json"
GATEWAY_CONFIG = GATEWAY_DIR / "config" / "gateway.json"
_FALLBACK = "auto"


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}
    return data if isinstance(data, dict) else {}


def _allowed_model_ids() -> set[str]:
    for path in (GATEWAY_CONFIG, WEB_AGENT_CONFIG):
        cfg = _read_json(path)
        models = cfg.get("agentModels")
        if isinstance(models, list):
            ids = {str(item.get("id", "")).strip() for item in models if isinstance(item, dict)}
            ids.discard("")
            if ids:
                return ids
    return {_FALLBACK, "composer-2.5", "composer-2"}


@lru_cache(maxsize=1)
def dingtalk_default_agent_model() -> str:
    """钉钉群 Agent 默认模型（思考与回复共用同一 Cursor Agent）。"""
    cfg = _read_json(GATEWAY_CONFIG)
    raw = str(cfg.get("defaultAgentModel") or "").strip()
    if not raw:
        web = _read_json(WEB_AGENT_CONFIG)
        raw = str(web.get("defaultAgentModel") or "").strip()
    allowed = _allowed_model_ids()
    if raw in allowed:
        return raw
    return _FALLBACK if _FALLBACK in allowed else next(iter(allowed))