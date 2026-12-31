#!/usr/bin/env python3
"""把 Web 会话历史按当前分类回填到空的耗时桶。"""

from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from duration_history import (
    DEFAULT_AGENT_KIND,
    HISTORY_PATH,
    KIND_FALLBACKS,
    MAX_RECORDS_PER_KIND,
    MIN_AGENT_OK_DURATION_S,
    DurationHistoryStore,
    classify_task_kind,
)
from env_loader import GATEWAY_DIR

logger = logging.getLogger("dingtalk-gateway")

WEB_MESSAGES_DIR = GATEWAY_DIR.parent / "web_agent" / "data" / "messages"
MAX_BACKFILL_DURATION_S = 1800.0
MIN_KIND_SAMPLES = 3
INTERRUPTED_PREFIX = "⚠️"


def _parse_ts(raw: object) -> float | None:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return None


def _iter_web_turns(messages_dir: Path) -> list[tuple[str, float, str]]:
    turns: list[tuple[str, float, str]] = []
    if not messages_dir.is_dir():
        return turns
    for path in messages_dir.glob("*.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, list):
            continue
        pending_prompt = ""
        pending_ts: float | None = None
        for item in payload:
            if not isinstance(item, dict):
                continue
            role = str(item.get("role") or "")
            if role == "user":
                pending_prompt = str(item.get("content") or "").strip()
                pending_ts = _parse_ts(item.get("timestamp"))
                continue
            if role != "assistant" or not pending_prompt or pending_ts is None:
                continue
            reply = str(item.get("content") or "")
            end_ts = _parse_ts(item.get("timestamp"))
            prompt = pending_prompt
            start_ts = pending_ts
            pending_prompt = ""
            pending_ts = None
            if end_ts is None:
                continue
            if reply.lstrip().startswith(INTERRUPTED_PREFIX):
                continue
            duration = end_ts - start_ts
            if duration < MIN_AGENT_OK_DURATION_S or duration > MAX_BACKFILL_DURATION_S:
                continue
            turns.append((prompt, duration, str(item.get("timestamp") or "")))
    turns.sort(key=lambda row: row[2])
    return turns


def kinds_missing_samples(store: DurationHistoryStore) -> list[str]:
    missing: list[str] = []
    for kind in KIND_FALLBACKS:
        if store.kind_sample_count(kind) < MIN_KIND_SAMPLES:
            missing.append(kind)
    if store.kind_sample_count(DEFAULT_AGENT_KIND) < MIN_KIND_SAMPLES:
        missing.append(DEFAULT_AGENT_KIND)
    return missing


def backfill_empty_kinds_from_web_messages(
    store: DurationHistoryStore | None = None,
    *,
    messages_dir: Path = WEB_MESSAGES_DIR,
) -> dict[str, int]:
    """仅给当前样本数为 0 的分类回填历史耗时，不改已有桶。"""
    target = store or DurationHistoryStore()
    missing = set(kinds_missing_samples(target))
    if not missing:
        return {}
    buckets: dict[str, list[tuple[float, str]]] = {kind: [] for kind in missing}
    for prompt, duration, recorded_at in _iter_web_turns(messages_dir):
        kind = classify_task_kind(prompt)
        if kind not in buckets:
            continue
        buckets[kind].append((duration, recorded_at))
    filled: dict[str, int] = {}
    for kind, rows in buckets.items():
        if not rows:
            continue
        recent = rows[-MAX_RECORDS_PER_KIND:]
        for duration, _recorded_at in recent:
            target.record(kind, duration, status="ok")
        filled[kind] = min(len(recent), MAX_RECORDS_PER_KIND)
        logger.info("耗时分类回填 %s：%s 条", kind, filled[kind])
    return filled


def ensure_duration_kind_backfill() -> dict[str, int]:
    store = DurationHistoryStore(path=HISTORY_PATH)
    return backfill_empty_kinds_from_web_messages(store)


def main() -> int:
    filled = ensure_duration_kind_backfill()
    if not filled:
        print("[OK] duration kind backfill: nothing to fill")
        return 0
    for kind, count in sorted(filled.items()):
        print(f"[OK] {kind}: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
