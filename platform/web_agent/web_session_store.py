"""Web Agent 会话与消息历史（落盘，重启可恢复）。"""

from __future__ import annotations

import fcntl
import hashlib
import json
import logging
import os
import re
import shutil
import threading
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from typing import Any


_TAIL_SIDECAR_MAX = 120
_TAIL_SIDECAR_SMALL_FILE_BYTES = 65_536
_OPEN_API_ORIGIN_PROBE = 1
_SESSIONS_BACKUP_KEEP = 30
_COMPACT_JSON = (",", ":")


def compute_sessions_list_etag(
    sessions: list[dict[str, Any]],
    *,
    query: str = "",
    scope: str = "all",
    lite: bool = False,
    offset: int = 0,
    limit: int | None = None,
    total: int | None = None,
) -> str:
    """会话列表指纹，供 /api/sessions 返回 ETag。"""
    parts = [query.strip(), scope.strip(), "1" if lite else "0"]
    if limit is not None:
        parts.append(f"p:{int(offset)}:{int(limit)}:{int(total if total is not None else len(sessions))}")
    for item in sessions:
        parts.append(
            "|".join(
                [
                    str(item.get("id") or ""),
                    str(item.get("updated_at") or ""),
                    str(item.get("message_count") or 0),
                    str(item.get("messages_mtime") or 0),
                    "1" if item.get("running") else "0",
                    "1" if item.get("pinned") else "0",
                    str(item.get("title") or ""),
                    str(item.get("latest_preview") or ""),
                    ",".join(item.get("web_collaborator_ids") or []),
                    str(item.get("shared_conversation_badge") or ""),
                    "1" if item.get("is_collaborator") else "0",
                    "1" if item.get("read_only") else "0",
                    "1" if item.get("open_api_session") else "0",
                ]
            )
        )
    digest = hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:16]
    return f'W/"{digest}"'


def estimate_messages_page_meta(
    message_count: int,
    *,
    tail: int | None = None,
    before: str = "",
    limit: int | None = None,
) -> dict[str, Any] | None:
    """由 index message_count 估算分页 meta，供 meta-only ETag 304（before 分页需读盘）。"""
    if (before or "").strip():
        return None
    total = max(0, int(message_count or 0))
    tail_n = int(tail or 0)
    if tail_n > 0:
        return {
            "total": total,
            "has_older": total > tail_n,
            "offset": max(0, total - tail_n),
        }
    cap = int(limit or 0)
    if cap > 0:
        return {
            "total": total,
            "has_older": total > cap,
            "offset": 0,
        }
    return {"total": total, "has_older": False, "offset": 0}


def compute_messages_page_etag(
    session_id: str,
    *,
    messages_mtime: float = 0.0,
    message_count: int = 0,
    tail: int | None = None,
    before: str = "",
    limit: int | None = None,
    total: int = 0,
    has_older: bool = False,
    offset: int = 0,
    messages: list[dict[str, Any]] | None = None,
) -> str:
    """消息分页指纹，供 GET /messages 返回 ETag（仅 meta，不读消息正文）。"""
    del messages  # 兼容旧调用；指纹由 index mtime/count + 分页参数决定
    parts = [
        str(session_id or ""),
        f"{messages_mtime:.6f}",
        str(int(message_count or 0)),
        str(tail or ""),
        str(before or ""),
        str(limit or ""),
        str(total),
        "1" if has_older else "0",
        str(offset),
    ]
    digest = hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()[:16]
    return f'W/"{digest}"'


def paginate_sessions_list(
    sessions: list[dict[str, Any]],
    *,
    offset: int = 0,
    limit: int | None = None,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """对已排序的会话列表切片，并返回分页 meta。"""
    total = len(sessions)
    off = max(0, int(offset or 0))
    if limit is None:
        return sessions, {
            "total": total,
            "offset": 0,
            "limit": total,
            "has_more": False,
        }
    cap = max(1, min(100, int(limit)))
    page = sessions[off : off + cap]
    return page, {
        "total": total,
        "offset": off,
        "limit": cap,
        "has_more": off + cap < total,
    }


def sort_sessions_for_display(sessions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """置顶优先；未置顶中思考中优先于其余，组内按 updated_at 降序。"""
    pinned = [s for s in sessions if s.get("pinned")]
    unpinned = [s for s in sessions if not s.get("pinned")]
    pinned.sort(key=lambda s: str(s.get("pinned_at") or ""))
    running = [s for s in unpinned if s.get("running")]
    idle = [s for s in unpinned if not s.get("running")]
    by_updated = lambda s: str(s.get("updated_at") or "")
    running.sort(key=by_updated, reverse=True)
    idle.sort(key=by_updated, reverse=True)
    return pinned + running + idle


logger = logging.getLogger("web-agent")

WEB_AGENT_DIR = Path(__file__).resolve().parent


def resolve_web_agent_data_dir() -> Path:
    """会话/消息落盘根目录；可通过 WEB_AGENT_DATA_DIR 指向 NFS 等共享存储。"""
    raw = os.environ.get("WEB_AGENT_DATA_DIR", "").strip()
    if raw:
        return Path(raw).expanduser().resolve()
    return WEB_AGENT_DIR / "data"


DATA_DIR = resolve_web_agent_data_dir()
SESSIONS_INDEX = DATA_DIR / "sessions.json"
MESSAGES_DIR = DATA_DIR / "messages"
SESSIONS_BACKUP_DIR = DATA_DIR / "sessions_backups"


def _atomic_write_text(path: Path, text: str) -> None:
    """原子写盘，避免进程中断导致 JSON 半写损坏。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
    try:
        tmp.write_text(text, encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _backup_sessions_index(index_path: Path) -> None:
    if not index_path.is_file():
        return
    backup_dir = index_path.parent / "sessions_backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    backup_path = backup_dir / f"sessions_{ts}.json"
    shutil.copy2(index_path, backup_path)
    backups = sorted(backup_dir.glob("sessions_*.json"))
    overflow = len(backups) - _SESSIONS_BACKUP_KEEP
    if overflow > 0:
        for old in backups[:overflow]:
            old.unlink(missing_ok=True)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def dingtalk_session_id(dingtalk_key: str) -> str:
    digest = hashlib.sha256(dingtalk_key.encode("utf-8")).hexdigest()[:16]
    return f"dt{digest}"


def open_api_session_id(client_key: str) -> str:
    """Open API 调用方固定会话 id（同一 Token / 员工续聊同一会话）。"""
    digest = hashlib.sha256((client_key or "").encode("utf-8")).hexdigest()[:16]
    return f"oa{digest}"


def parse_dingtalk_user_id(dingtalk_key: str) -> str:
    """从 conversation_key 解析钉钉用户标识（staff_id / sender_id）。"""
    key = (dingtalk_key or "").strip()
    if not key:
        return ""
    if key.startswith("dm:"):
        return key[3:].strip()
    marker = ":user:"
    if marker in key:
        return key.rsplit(marker, 1)[-1].strip()
    return ""


def _title_from_text(text: str) -> str:
    body = (text or "").strip()
    if not body:
        return "新对话"
    return body[:40] + ("…" if len(body) > 40 else "")


def _normalize_custom_title(text: str) -> str:
    body = (text or "").strip()
    if not body:
        return ""
    if len(body) > 80:
        return body[:80]
    return body


def _latest_user_prompt(messages: list[ChatMessage]) -> str:
    for msg in reversed(messages):
        if msg.role == "user":
            content = (msg.content or "").strip()
            if content:
                return content
    return ""


def _turn_already_synced(
    messages: list[ChatMessage], prompt: str, reply: str = ""
) -> bool:
    text = (prompt or "").strip()
    body = (reply or "").strip()
    if not text or not messages:
        return False
    if messages[-1].role != "assistant":
        return False
    for msg in reversed(messages[:-1]):
        if msg.role == "user":
            if msg.content != text:
                return False
            if body:
                return messages[-1].content.strip() == body
            return True
    return False


def _latest_message_timestamp(messages: list[ChatMessage]) -> str:
    best = ""
    best_dt: datetime | None = None
    for msg in messages:
        ts = (msg.timestamp or "").strip()
        if not ts:
            continue
        try:
            dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        except ValueError:
            continue
        if best_dt is None or dt > best_dt:
            best_dt = dt
            best = ts
    return best or _now_iso()


def _preview_from_messages(messages: list[ChatMessage]) -> str:
    if not messages:
        return ""
    text = (messages[-1].content or "").strip().replace("\n", " ")
    if len(text) > 56:
        return text[:56] + "…"
    return text


def _normalize_search_query(query: str) -> str:
    return " ".join((query or "").strip().split()).casefold()


def _snippet_around(text: str, query: str, *, max_len: int = 80) -> str:
    plain = " ".join((text or "").split())
    if not plain:
        return ""
    q = _normalize_search_query(query)
    if not q:
        return plain[:max_len] + ("…" if len(plain) > max_len else "")
    lower = plain.casefold()
    idx = lower.find(q)
    if idx < 0:
        return plain[:max_len] + ("…" if len(plain) > max_len else "")
    start = max(0, idx - 24)
    end = min(len(plain), idx + len(q) + 36)
    chunk = plain[start:end].strip()
    prefix = "…" if start > 0 else ""
    suffix = "…" if end < len(plain) else ""
    return f"{prefix}{chunk}{suffix}"


def _session_people_blob(
    meta: SessionMeta,
    known_labels: dict[str, str] | None,
) -> str:
    labels = known_labels or {}
    parts: list[str] = []
    if meta.source == "dingtalk":
        parts.extend([meta.dingtalk_label, meta.dingtalk_owner_id])
        owner_id = (meta.dingtalk_owner_id or "").strip()
        if owner_id:
            parts.append(labels.get(owner_id, ""))
    else:
        parts.extend([meta.web_owner_label, meta.web_owner_id])
        owner_id = (meta.web_owner_id or "").strip()
        if owner_id:
            parts.append(labels.get(owner_id, ""))
        for uid in meta.web_collaborator_ids:
            collab_id = (uid or "").strip()
            if not collab_id:
                continue
            parts.append(collab_id)
            parts.append(labels.get(collab_id, ""))
    return " ".join(part.strip() for part in parts if part and part.strip())


@dataclass(frozen=True)
class SessionSearchHit:
    snippet: str
    message_timestamp: str = ""


@dataclass(frozen=True)
class SearchIndexEntry:
    role: str
    timestamp: str
    blob: str


def _message_search_blob(msg: ChatMessage) -> str:
    content = (msg.content or "").strip().replace("\n", " ")
    author = (msg.author_label or msg.author_id or "").strip()
    tag = (msg.source_tag or "").strip()
    parts: list[str] = []
    if tag:
        parts.append(tag)
    parts.append(content)
    if author:
        parts.append(author)
    return " ".join(part for part in parts if part)


def _scroll_message_timestamp(messages: list[ChatMessage], query: str) -> str:
    q = _normalize_search_query(query)
    if not q:
        return ""
    for msg in reversed(messages):
        blob = _message_search_blob(msg)
        if blob and q in blob.casefold():
            return (msg.timestamp or "").strip()
    for msg in messages:
        if msg.role == "user" and (msg.content or "").strip():
            return (msg.timestamp or "").strip()
    if messages:
        return (messages[0].timestamp or "").strip()
    return ""


def _search_entries_from_messages(messages: list[ChatMessage]) -> list[SearchIndexEntry]:
    entries: list[SearchIndexEntry] = []
    for msg in messages:
        blob = _message_search_blob(msg)
        if not blob:
            continue
        entries.append(
            SearchIndexEntry(
                role=msg.role,
                timestamp=(msg.timestamp or "").strip(),
                blob=blob,
            )
        )
    return entries


def _scroll_timestamp_from_entries(entries: list[SearchIndexEntry], query: str) -> str:
    q = _normalize_search_query(query)
    if not q:
        return ""
    for entry in reversed(entries):
        if entry.blob and q in entry.blob.casefold():
            return entry.timestamp
    for entry in entries:
        if entry.role == "user" and entry.blob:
            return entry.timestamp
    if entries:
        return entries[0].timestamp
    return ""


def list_message_search_hits(
    entries: list[SearchIndexEntry],
    query: str,
    *,
    limit: int = 50,
) -> list[SessionSearchHit]:
    """按时间倒序返回本会话内全部正文命中（用于顶栏会话内搜索）。"""
    q = _normalize_search_query(query)
    if not q:
        return []
    safe_limit = max(1, min(int(limit or 50), 200))
    hits: list[SessionSearchHit] = []
    for entry in reversed(entries):
        if not entry.blob or q not in entry.blob.casefold():
            continue
        role_tag = "问" if entry.role == "user" else "答"
        hits.append(
            SessionSearchHit(
                snippet=f"{role_tag} · {_snippet_around(entry.blob, q)}",
                message_timestamp=entry.timestamp,
            )
        )
        if len(hits) >= safe_limit:
            break
    return hits


def session_matches_search_entries(
    entries: list[SearchIndexEntry],
    query: str,
) -> SessionSearchHit | None:
    """在搜索侧车条目中匹配正文；不读全量 messages JSON。"""
    q = _normalize_search_query(query)
    if not q:
        return None
    for entry in reversed(entries):
        if not entry.blob or q not in entry.blob.casefold():
            continue
        role_tag = "问" if entry.role == "user" else "答"
        return SessionSearchHit(
            snippet=f"{role_tag} · {_snippet_around(entry.blob, q)}",
            message_timestamp=entry.timestamp,
        )
    return None


def session_matches_metadata(
    meta: SessionMeta,
    query: str,
    *,
    known_labels: dict[str, str] | None = None,
) -> SessionSearchHit | None:
    """仅匹配标题 / 预览 / 归属人，不读消息文件。"""
    q = _normalize_search_query(query)
    if not q:
        return None
    for field in (meta.title, meta.custom_title, meta.latest_preview):
        text = (field or "").strip()
        if text and q in text.casefold():
            return SessionSearchHit(snippet=_snippet_around(text, q))
    people = _session_people_blob(meta, known_labels)
    if people and q in people.casefold():
        return SessionSearchHit(snippet=_snippet_around(people, q))
    return None


def session_matches_message_content(
    messages: list[ChatMessage],
    query: str,
) -> SessionSearchHit | None:
    """在消息正文中搜索；命中则返回摘要与定位时间戳。"""
    q = _normalize_search_query(query)
    if not q:
        return None
    for msg in reversed(messages):
        blob = _message_search_blob(msg)
        if not blob or q not in blob.casefold():
            continue
        role_tag = "问" if msg.role == "user" else "答"
        return SessionSearchHit(
            snippet=f"{role_tag} · {_snippet_around(blob, q)}",
            message_timestamp=(msg.timestamp or "").strip(),
        )
    return None


def session_matches_search(
    meta: SessionMeta,
    messages: list[ChatMessage],
    query: str,
    *,
    known_labels: dict[str, str] | None = None,
) -> SessionSearchHit | None:
    """命中则返回展示摘要与应滚动定位的消息时间戳，否则返回 None。"""
    meta_hit = session_matches_metadata(meta, query, known_labels=known_labels)
    if meta_hit:
        meta_hit = SessionSearchHit(
            snippet=meta_hit.snippet,
            message_timestamp=_scroll_message_timestamp(messages, query),
        )
        return meta_hit
    return session_matches_message_content(messages, query)


def filter_sessions_by_search(
    sessions: list[SessionMeta],
    query: str,
    *,
    load_messages: Callable[[str], list[ChatMessage]],
    load_search_entries: Callable[[str], list[SearchIndexEntry]] | None = None,
    known_labels: dict[str, str] | None = None,
) -> list[tuple[SessionMeta, SessionSearchHit]]:
    q = _normalize_search_query(query)
    if not q:
        return [(meta, SessionSearchHit("")) for meta in sessions]
    matched: list[tuple[SessionMeta, SessionSearchHit]] = []
    for meta in sessions:
        hit = session_matches_metadata(meta, q, known_labels=known_labels)
        if hit:
            if load_search_entries is not None:
                ts = _scroll_timestamp_from_entries(load_search_entries(meta.id), q)
                hit = SessionSearchHit(snippet=hit.snippet, message_timestamp=ts)
            matched.append((meta, hit))
            continue
        if load_search_entries is not None:
            hit = session_matches_search_entries(load_search_entries(meta.id), q)
        else:
            hit = session_matches_message_content(load_messages(meta.id), q)
        if hit:
            matched.append((meta, hit))
    return matched


def _session_owner_staff_id(meta: SessionMeta) -> str:
    if meta.source == "dingtalk":
        owner = (meta.dingtalk_owner_id or "").strip()
        if owner:
            return owner
        return parse_dingtalk_user_id(meta.dingtalk_key)
    return (meta.web_owner_id or "").strip()


def _session_in_mine_scope(meta: SessionMeta, viewer: str) -> bool:
    if not viewer:
        return False
    if _session_owner_staff_id(meta) == viewer:
        return True
    if meta.source == "web" and meta.is_collaborator(viewer):
        return True
    return False


def shared_conversation_badge(
    meta: SessionMeta,
    viewer_staff_id: str | None,
) -> str:
    """侧栏标签：主建（有共建成员的拥有者）/ 共建（参与人）。"""
    viewer = (viewer_staff_id or "").strip()
    if meta.source != "web" or not viewer:
        return ""
    owner_id = (meta.web_owner_id or "").strip()
    if viewer == owner_id and meta.web_collaborator_id_set():
        return "主建"
    if meta.is_collaborator(viewer):
        return "共建"
    return ""


def filter_sessions_by_scope(
    sessions: list[SessionMeta],
    scope: str,
    *,
    viewer_staff_id: str | None = None,
) -> list[SessionMeta]:
    normalized = (scope or "all").strip().lower()
    if normalized != "mine":
        return sessions
    viewer = (viewer_staff_id or "").strip()
    if not viewer:
        return []
    return [meta for meta in sessions if _session_in_mine_scope(meta, viewer)]


def session_dict_in_mine_scope(item: dict[str, Any], viewer: str) -> bool:
    """与侧栏 sessionMatchesScope 一致，用于 lite 列表 dict 筛选。"""
    if not viewer:
        return False
    if item.get("is_mine") is True:
        return True
    if item.get("is_collaborator") is True:
        return True
    if item.get("source") == "dingtalk":
        owner_id = (item.get("dingtalk_owner_id") or "").strip()
    else:
        owner_id = (item.get("web_owner_id") or "").strip()
    return bool(owner_id) and owner_id == viewer


def filter_session_dicts_by_scope(
    sessions: list[dict[str, Any]],
    scope: str,
    *,
    viewer_staff_id: str | None = None,
) -> list[dict[str, Any]]:
    normalized = (scope or "all").strip().lower()
    if normalized != "mine":
        return sessions
    viewer = (viewer_staff_id or "").strip()
    if not viewer:
        return []
    return [s for s in sessions if session_dict_in_mine_scope(s, viewer)]


def _auto_titles_from_messages(messages: list[ChatMessage]) -> set[str]:
    titles: set[str] = set()
    for msg in messages:
        if msg.role != "user":
            continue
        text = (msg.content or "").strip()
        if text:
            titles.add(_title_from_text(text))
    return titles


def _maybe_revert_mistaken_custom_title(
    meta: SessionMeta, messages: list[ChatMessage]
) -> bool:
    """误将历史自动标题写入 custom_title 时，在新提问刷新后恢复为自动标题。"""
    custom = (meta.custom_title or "").strip()
    if not custom:
        return False
    latest_user = _latest_user_prompt(messages)
    latest_auto = _title_from_text(latest_user) if latest_user else "新对话"
    if (meta.title or "").strip() != latest_auto:
        return False
    if custom == latest_auto:
        return False
    if custom not in _auto_titles_from_messages(messages):
        return False
    meta.custom_title = ""
    return True


def _maybe_promote_legacy_custom_title(
    meta: SessionMeta, messages: list[ChatMessage]
) -> bool:
    """旧版把手动标题写在 title 字段时，迁移到 custom_title。"""
    if (meta.custom_title or "").strip():
        return False
    stored = (meta.title or "").strip()
    if not stored or stored == "新对话":
        return False
    if stored in _auto_titles_from_messages(messages):
        return False
    latest_user = _latest_user_prompt(messages)
    auto = _title_from_text(latest_user) if latest_user else "新对话"
    if stored == auto:
        return False
    meta.custom_title = _normalize_custom_title(stored)
    meta.title = auto
    return True


_API_SOURCE_TAG_IN_MESSAGES_RE = re.compile(r'"source_tag"\s*:\s*"API"')


def _messages_file_has_api_source_tag(path: Path) -> bool:
    if not path.is_file():
        return False
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return False
    return bool(_API_SOURCE_TAG_IN_MESSAGES_RE.search(text))


def _backfill_open_api_session_from_messages_file(
    meta: SessionMeta,
    messages_path: Path,
) -> bool:
    """消息里已有 source_tag=API 但 index 缺标记时补回（lite 列表也会走）。"""
    if meta.open_api_session:
        return False
    if not _messages_file_has_api_source_tag(messages_path):
        return False
    meta.open_api_session = True
    meta.open_api_origin_probed = _OPEN_API_ORIGIN_PROBE
    return True


def _messages_indicate_open_api_session(messages: list[ChatMessage]) -> bool:
    for msg in messages:
        if msg.role != "user":
            continue
        if (msg.source_tag or "").strip() == "API":
            return True
    return False


def _apply_message_derived_meta(
    meta: SessionMeta,
    messages: list[ChatMessage],
    *,
    custom_title_touched: set[str] | None = None,
) -> bool:
    """用消息内容刷新标题（最新提问）、排序时间与条数。"""
    if not messages:
        meta.latest_preview = ""
        return False
    changed = False
    if not meta.open_api_session and _messages_indicate_open_api_session(messages):
        meta.open_api_session = True
        changed = True
    if _maybe_revert_mistaken_custom_title(meta, messages):
        changed = True
        if custom_title_touched is not None and meta.id:
            custom_title_touched.add(meta.id)
    if _maybe_promote_legacy_custom_title(meta, messages):
        changed = True
    latest_user = _latest_user_prompt(messages)
    if latest_user:
        new_title = _title_from_text(latest_user)
        if meta.title != new_title:
            meta.title = new_title
            changed = True
    new_updated = _latest_message_timestamp(messages)
    if meta.updated_at != new_updated:
        meta.updated_at = new_updated
        changed = True
    count = len(messages)
    if meta.message_count != count:
        meta.message_count = count
        changed = True
    meta.latest_preview = _preview_from_messages(messages)
    has_assistant = any(msg.role == "assistant" for msg in messages)
    if meta.has_assistant != has_assistant:
        meta.has_assistant = has_assistant
        changed = True
    return changed


def _rel_time(iso: str) -> str:
    try:
        dt = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        delta = datetime.now(timezone.utc) - dt.astimezone(timezone.utc)
        minutes = int(delta.total_seconds() // 60)
        if minutes < 1:
            return "刚刚"
        if minutes < 60:
            return f"{minutes} 分钟前"
        hours = minutes // 60
        if hours < 24:
            return f"{hours} 小时前"
        days = hours // 24
        if days < 30:
            return f"{days} 天前"
        return dt.strftime("%Y-%m-%d")
    except (ValueError, TypeError):
        return ""


@dataclass
class ChatMessage:
    role: str
    content: str
    timestamp: str = field(default_factory=_now_iso)
    images: list[str] = field(default_factory=list)
    files: list[dict[str, object]] = field(default_factory=list)
    author_id: str = ""
    author_label: str = ""
    source_tag: str = ""
    run_id: str = ""


@dataclass
class SessionMeta:
    id: str
    title: str
    created_at: str
    updated_at: str
    message_count: int = 0
    source: str = "web"
    dingtalk_key: str = ""
    dingtalk_label: str = ""
    dingtalk_owner_id: str = ""
    web_owner_id: str = ""
    web_owner_label: str = ""
    web_collaborator_ids: list[str] = field(default_factory=list)
    pinned_at: str = ""
    custom_title: str = ""
    latest_preview: str = field(default="", repr=False)
    messages_mtime: float = 0.0
    has_assistant: bool = False
    open_api_session: bool = False
    open_api_origin_probed: int = 0

    def display_title(self) -> str:
        custom = (self.custom_title or "").strip()
        if custom:
            return custom
        auto = (self.title or "").strip()
        return auto or "新对话"

    @property
    def is_pinned(self) -> bool:
        return bool((self.pinned_at or "").strip())

    def web_collaborator_id_set(self) -> set[str]:
        return {
            uid.strip()
            for uid in self.web_collaborator_ids
            if isinstance(uid, str) and uid.strip()
        }

    def is_collaborator(self, staff_id: str | None) -> bool:
        viewer = (staff_id or "").strip()
        if not viewer:
            return False
        return viewer in self.web_collaborator_id_set()

    def web_owner_display(self, *, known_labels: dict[str, str] | None = None) -> str:
        from dingtalk_user_lookup import (
            _COLLABORATOR_EXCLUDED_DISPLAY_NAMES,
            lookup_auth_user_display_name,
        )

        uid = (self.web_owner_id or "").strip()
        if not uid:
            return ""
        session_label = (self.web_owner_label or "").strip()
        if session_label in _COLLABORATOR_EXCLUDED_DISPLAY_NAMES or session_label == uid:
            session_label = ""
        fallback = session_label or uid

        if known_labels is not None:
            from dingtalk_user_lookup import (
                _localhost_admin_display_name,
                _public_display_name,
                chinese_display_name,
                resolve_staff_display_name,
            )

            resolved = resolve_staff_display_name(
                uid,
                known_labels=known_labels,
                fallback_label=session_label,
                try_api=False,
            )
            pub = _public_display_name(resolved, uid)
            if pub != "未知用户":
                return pub
            local_name = _localhost_admin_display_name(uid)
            if local_name:
                return local_name
            if session_label and session_label != uid:
                pub = _public_display_name(session_label, uid)
                if pub != "未知用户":
                    return pub
                plain = chinese_display_name(session_label)
                if plain and plain != uid:
                    return plain
            return pub

        return lookup_auth_user_display_name(uid, fallback)

    def owner_display(self, *, known_labels: dict[str, str] | None = None) -> str:
        from dingtalk_user_lookup import resolve_staff_display_name

        owner_id = (self.dingtalk_owner_id or "").strip() or parse_dingtalk_user_id(
            self.dingtalk_key
        )
        label = resolve_staff_display_name(
            owner_id,
            known_labels=known_labels,
            fallback_label=(self.dingtalk_label or "").strip(),
        )
        if label:
            return label
        if owner_id:
            return f"用户 {owner_id}"
        return "未知用户"

    def is_read_only_for_viewer(self, viewer_staff_id: str | None = None) -> bool:
        if self.open_api_session:
            return True
        if self.source == "dingtalk":
            return True
        owner_id = (self.web_owner_id or "").strip()
        if not owner_id:
            return False
        viewer = (viewer_staff_id or "").strip()
        if not viewer:
            return True
        if viewer == owner_id:
            return False
        return not self.is_collaborator(viewer)

    def to_dict(
        self,
        *,
        known_labels: dict[str, str] | None = None,
        viewer_staff_id: str | None = None,
    ) -> dict[str, object]:
        payload: dict[str, object] = {
            "id": self.id,
            "title": self.display_title(),
            "auto_title": self.title,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "message_count": self.message_count,
            "relative_time": _rel_time(self.updated_at),
            "source": self.source,
        }
        if self.open_api_session:
            payload["open_api_session"] = True
            payload["read_only"] = True
        if self.source == "dingtalk":
            payload["read_only"] = True
            owner = self.owner_display(known_labels=known_labels)
            payload["dingtalk_owner"] = owner
            if owner:
                payload["dingtalk_label"] = owner
            elif self.dingtalk_label:
                from dingtalk_user_lookup import chinese_display_name

                payload["dingtalk_label"] = chinese_display_name(self.dingtalk_label)
            if self.dingtalk_owner_id:
                payload["dingtalk_owner_id"] = self.dingtalk_owner_id
        elif self.source == "web":
            owner = self.web_owner_display(known_labels=known_labels)
            if owner:
                payload["web_owner"] = owner
                payload["web_owner_label"] = owner
            elif self.web_owner_label:
                from dingtalk_user_lookup import chinese_display_name

                payload["web_owner_label"] = chinese_display_name(self.web_owner_label)
            if self.web_owner_id:
                payload["web_owner_id"] = self.web_owner_id
            collab_ids = sorted(self.web_collaborator_id_set())
            payload["web_collaborator_ids"] = collab_ids
            from dingtalk_user_lookup import _public_display_name, resolve_staff_display_name

            payload["web_collaborators"] = [
                {
                    "staffId": uid,
                    "displayName": _public_display_name(
                        resolve_staff_display_name(uid, known_labels=known_labels),
                        uid,
                    ),
                }
                for uid in collab_ids
            ]
            viewer = (viewer_staff_id or "").strip()
            owner_id = (self.web_owner_id or "").strip()
            if viewer and owner_id and viewer == owner_id:
                payload["is_mine"] = True
                if not self.open_api_session:
                    payload["can_manage_collaborators"] = True
            elif viewer and self.is_collaborator(viewer):
                payload["is_collaborator"] = True
            badge = shared_conversation_badge(self, viewer_staff_id)
            if badge:
                payload["shared_conversation_badge"] = badge
            if self.is_read_only_for_viewer(viewer_staff_id):
                payload["read_only"] = True
        preview = (self.latest_preview or "").strip()
        if preview:
            payload["latest_preview"] = preview
        custom = (self.custom_title or "").strip()
        if custom:
            payload["custom_title"] = custom
        if self.messages_mtime > 0:
            payload["messages_mtime"] = self.messages_mtime
        payload["pinned"] = self.is_pinned
        if self.is_pinned:
            payload["pinned_at"] = self.pinned_at
        return payload


def resolve_user_message_author(
    msg: ChatMessage,
    meta: SessionMeta,
    *,
    sessions: list[SessionMeta] | None = None,
    known_labels: dict[str, str] | None = None,
    try_api: bool = True,
) -> tuple[str, str]:
    """解析 user 消息对外展示的作者 id / 姓名（含钉钉同步会话补全）。"""
    if msg.role != "user":
        return "", ""
    from dingtalk_user_lookup import lookup_auth_user_display_name

    author_id = (msg.author_id or "").strip()
    author_label = (msg.author_label or "").strip()
    fallback = author_label
    if meta.source == "dingtalk":
        if not author_id:
            author_id = (meta.dingtalk_owner_id or "").strip() or parse_dingtalk_user_id(
                meta.dingtalk_key
            )
        if not fallback:
            fallback = (meta.dingtalk_label or "").strip()
    if not author_id and not fallback:
        return "", ""
    resolved = lookup_auth_user_display_name(
        author_id,
        fallback,
        sessions=sessions,
        known_labels=known_labels,
        try_api=try_api,
    )
    return author_id, resolved


class WebSessionStore:
    def __init__(
        self,
        index_path: Path = SESSIONS_INDEX,
        messages_dir: Path = MESSAGES_DIR,
    ) -> None:
        self._index_path = index_path
        self._messages_dir = messages_dir
        self._lock = threading.Lock()
        self._index_lock_path = index_path.parent / ".sessions.lock"
        self._index_mtime: float = 0.0
        self._sessions: dict[str, SessionMeta] = {}
        self._custom_title_touched: set[str] = set()
        self._pinned_touched: set[str] = set()
        self._collaborators_touched: set[str] = set()
        self._messages_cache: dict[str, tuple[float, list[ChatMessage]]] = {}
        self._reload_index_if_stale(force=True)

    @contextmanager
    def _exclusive_index(self) -> Iterator[None]:
        """跨进程（Web 服务 / run_worker / 钉钉网关）读写 sessions.json 时串行化。"""
        with self._lock:
            self._index_lock_path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(str(self._index_lock_path), os.O_CREAT | os.O_RDWR)
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
                self._reload_index_if_stale()
                yield
            finally:
                fcntl.flock(fd, fcntl.LOCK_UN)
                os.close(fd)

    def _index_mtime_on_disk(self) -> float:
        try:
            return self._index_path.stat().st_mtime
        except OSError:
            return 0.0

    def _reload_index_if_stale(self, *, force: bool = False) -> None:
        mtime = self._index_mtime_on_disk()
        if not force and mtime <= self._index_mtime:
            return
        self._sessions = self._load_index()
        self._index_mtime = mtime

    def reload_from_disk(self) -> None:
        """多进程（Web 服务 / 钉钉网关）共享落盘时，读前刷新索引。"""
        with self._lock:
            self._reload_index_if_stale(force=True)

    def index_disk_mtime(self) -> float:
        """sessions.json 磁盘 mtime，供 lite 列表缓存失效判断。"""
        return self._index_mtime_on_disk()

    def _load_index(self) -> dict[str, SessionMeta]:
        if not self._index_path.is_file():
            return {}
        try:
            raw = json.loads(self._index_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("读取 sessions.json 失败: %s", exc)
            return {}
        if not isinstance(raw, dict):
            return {}
        sessions: dict[str, SessionMeta] = {}
        for sid, item in raw.items():
            if not isinstance(item, dict):
                continue
            raw_collabs = item.get("web_collaborator_ids")
            sessions[str(sid)] = SessionMeta(
                id=str(sid),
                title=str(item.get("title") or "新对话"),
                created_at=str(item.get("created_at") or _now_iso()),
                updated_at=str(item.get("updated_at") or _now_iso()),
                message_count=int(item.get("message_count") or 0),
                source=str(item.get("source") or "web"),
                dingtalk_key=str(item.get("dingtalk_key") or ""),
                dingtalk_label=str(item.get("dingtalk_label") or ""),
                dingtalk_owner_id=str(item.get("dingtalk_owner_id") or ""),
                web_owner_id=str(item.get("web_owner_id") or ""),
                web_owner_label=str(item.get("web_owner_label") or ""),
                web_collaborator_ids=[
                    str(uid).strip()
                    for uid in raw_collabs
                    if str(uid).strip()
                ] if isinstance(raw_collabs, list) else [],
                pinned_at=str(item.get("pinned_at") or "").strip(),
                custom_title=str(item.get("custom_title") or "").strip(),
                latest_preview=str(item.get("latest_preview") or "").strip(),
                messages_mtime=float(item.get("messages_mtime") or 0),
                has_assistant=bool(item.get("has_assistant")),
                open_api_session=bool(item.get("open_api_session")),
                open_api_origin_probed=int(item.get("open_api_origin_probed") or 0),
            )
        return sessions

    def _merge_independent_fields_from_disk(self) -> None:
        """落盘前合并另一进程已写入的独立字段，避免旧内存覆盖 custom_title / 置顶等。"""
        disk_sessions = self._load_index()
        if not disk_sessions:
            return
        for sid, meta in self._sessions.items():
            disk_meta = disk_sessions.get(sid)
            if disk_meta is None:
                continue
            disk_custom = (disk_meta.custom_title or "").strip()
            if (
                disk_custom
                and not (meta.custom_title or "").strip()
                and sid not in self._custom_title_touched
            ):
                meta.custom_title = disk_meta.custom_title
            if (
                (disk_meta.pinned_at or "").strip()
                and not (meta.pinned_at or "").strip()
                and sid not in self._pinned_touched
            ):
                meta.pinned_at = disk_meta.pinned_at
            if (
                disk_meta.web_collaborator_ids
                and not meta.web_collaborator_ids
                and sid not in self._collaborators_touched
            ):
                meta.web_collaborator_ids = list(disk_meta.web_collaborator_ids)
            if disk_meta.open_api_session and not meta.open_api_session:
                meta.open_api_session = True
            if disk_meta.open_api_origin_probed > meta.open_api_origin_probed:
                meta.open_api_origin_probed = disk_meta.open_api_origin_probed
        for sid, disk_meta in disk_sessions.items():
            if sid not in self._sessions:
                self._sessions[sid] = disk_meta

    def _save_index(self, *, skip_merge: bool = False) -> None:
        if not skip_merge:
            self._merge_independent_fields_from_disk()
        self._index_path.parent.mkdir(parents=True, exist_ok=True)
        _backup_sessions_index(self._index_path)
        payload = {
            sid: {
                "title": meta.title,
                "created_at": meta.created_at,
                "updated_at": meta.updated_at,
                "message_count": meta.message_count,
                "source": meta.source,
                "dingtalk_key": meta.dingtalk_key,
                "dingtalk_label": meta.dingtalk_label,
                "dingtalk_owner_id": meta.dingtalk_owner_id,
                "web_owner_id": meta.web_owner_id,
                "web_owner_label": meta.web_owner_label,
                **(
                    {"web_collaborator_ids": sorted(meta.web_collaborator_id_set())}
                    if meta.web_collaborator_id_set()
                    else {}
                ),
                **({"pinned_at": meta.pinned_at} if meta.is_pinned else {}),
                **({"custom_title": meta.custom_title} if (meta.custom_title or "").strip() else {}),
                **({"latest_preview": meta.latest_preview} if (meta.latest_preview or "").strip() else {}),
                **({"messages_mtime": meta.messages_mtime} if meta.messages_mtime > 0 else {}),
                **({"has_assistant": True} if meta.has_assistant else {}),
                **({"open_api_session": True} if meta.open_api_session else {}),
                **(
                    {"open_api_origin_probed": meta.open_api_origin_probed}
                    if meta.open_api_origin_probed > 0
                    else {}
                ),
            }
            for sid, meta in self._sessions.items()
        }
        _atomic_write_text(
            self._index_path,
            json.dumps(payload, ensure_ascii=False, separators=_COMPACT_JSON),
        )
        self._index_mtime = self._index_mtime_on_disk()

    def _messages_path(self, session_id: str) -> Path:
        return self._messages_dir / f"{session_id}.json"

    def _tail_sidecar_path(self, session_id: str) -> Path:
        return self._messages_path(session_id).with_suffix(".json.tail")

    def _search_sidecar_path(self, session_id: str) -> Path:
        return self._messages_path(session_id).with_suffix(".json.search")

    def _messages_file_mtime(self, session_id: str) -> float:
        try:
            return self._messages_path(session_id).stat().st_mtime
        except OSError:
            return 0.0

    def _invalidate_messages_cache(self, session_id: str) -> None:
        self._messages_cache.pop(session_id, None)

    def _parse_message_item(self, item: object) -> ChatMessage | None:
        if not isinstance(item, dict):
            return None
        role = str(item.get("role") or "").strip()
        content = str(item.get("content") or "")
        raw_images = item.get("images")
        images: list[str] = []
        if isinstance(raw_images, list):
            images = [str(path).strip() for path in raw_images if str(path).strip()]
        raw_files = item.get("files")
        files: list[dict[str, object]] = []
        if isinstance(raw_files, list):
            for entry in raw_files:
                if isinstance(entry, dict) and str(entry.get("url") or "").strip():
                    files.append(entry)
        if role not in ("user", "assistant") or (not content.strip() and not images and not files):
            return None
        author_id = str(item.get("author_id") or item.get("authorId") or "").strip()
        author_label = str(item.get("author_label") or item.get("authorLabel") or "").strip()
        source_tag = str(item.get("source_tag") or item.get("sourceTag") or "").strip()
        run_id = str(item.get("run_id") or item.get("runId") or "").strip()
        return ChatMessage(
            role=role,
            content=content,
            timestamp=str(item.get("timestamp") or _now_iso()),
            images=images,
            files=files,
            author_id=author_id,
            author_label=author_label,
            source_tag=source_tag,
            run_id=run_id,
        )

    def _write_tail_sidecar(self, session_id: str, messages: list[ChatMessage]) -> None:
        path = self._tail_sidecar_path(session_id)
        if not messages:
            path.unlink(missing_ok=True)
            return
        tail_msgs = messages[-_TAIL_SIDECAR_MAX:]
        payload = [
            {
                "role": m.role,
                "content": m.content,
                "timestamp": m.timestamp,
                **({"images": m.images} if m.images else {}),
                **({"files": m.files} if m.files else {}),
                **({"author_id": m.author_id} if m.author_id else {}),
                **({"author_label": m.author_label} if m.author_label else {}),
                **({"source_tag": m.source_tag} if m.source_tag else {}),
                **({"run_id": m.run_id} if m.run_id else {}),
            }
            for m in tail_msgs
        ]
        _atomic_write_text(
            path,
            json.dumps(payload, ensure_ascii=False, separators=_COMPACT_JSON),
        )
        try:
            file_mtime = self._messages_path(session_id).stat().st_mtime
            os.utime(path, (file_mtime, file_mtime))
        except OSError:
            pass

    def _write_search_sidecar(self, session_id: str, messages: list[ChatMessage]) -> None:
        path = self._search_sidecar_path(session_id)
        entries = _search_entries_from_messages(messages)
        if not entries:
            path.unlink(missing_ok=True)
            return
        payload = [
            {
                "role": entry.role,
                "ts": entry.timestamp,
                "blob": entry.blob,
            }
            for entry in entries
        ]
        _atomic_write_text(
            path,
            json.dumps(payload, ensure_ascii=False, separators=_COMPACT_JSON),
        )
        try:
            file_mtime = self._messages_path(session_id).stat().st_mtime
            os.utime(path, (file_mtime, file_mtime))
        except OSError:
            pass

    def _read_search_sidecar(
        self,
        session_id: str,
        *,
        file_mtime: float,
    ) -> list[SearchIndexEntry] | None:
        path = self._search_sidecar_path(session_id)
        if not path.is_file():
            return None
        try:
            sidecar_mtime = path.stat().st_mtime
            if abs(sidecar_mtime - file_mtime) > 1e-6:
                return None
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(raw, list):
            return None
        entries: list[SearchIndexEntry] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            role = str(item.get("role") or "").strip()
            blob = str(item.get("blob") or "").strip()
            if role not in ("user", "assistant") or not blob:
                continue
            entries.append(
                SearchIndexEntry(
                    role=role,
                    timestamp=str(item.get("ts") or item.get("timestamp") or "").strip(),
                    blob=blob,
                )
            )
        return entries

    def get_search_entries(self, session_id: str) -> list[SearchIndexEntry]:
        """读取搜索侧车；缺失或过期时按需从 messages 重建。"""
        file_mtime = self._messages_file_mtime(session_id)
        if file_mtime <= 0:
            return []
        entries = self._read_search_sidecar(session_id, file_mtime=file_mtime)
        if entries is not None:
            return entries
        messages = self._read_messages_from_disk(session_id)
        if not messages:
            return []
        self._write_search_sidecar(session_id, messages)
        rebuilt = self._read_search_sidecar(
            session_id,
            file_mtime=self._messages_file_mtime(session_id),
        )
        return rebuilt if rebuilt is not None else _search_entries_from_messages(messages)

    def search_message_hits(
        self,
        session_id: str,
        query: str,
        *,
        limit: int = 50,
    ) -> list[SessionSearchHit]:
        entries = self.get_search_entries(session_id)
        if not entries:
            messages = self._read_messages_from_disk(session_id)
            if messages:
                entries = _search_entries_from_messages(messages)
        return list_message_search_hits(entries, query, limit=limit)

    def _read_tail_from_sidecar(
        self,
        session_id: str,
        *,
        tail_n: int,
        file_mtime: float,
    ) -> list[ChatMessage] | None:
        if tail_n <= 0 or tail_n > _TAIL_SIDECAR_MAX:
            return None
        path = self._tail_sidecar_path(session_id)
        if not path.is_file():
            return None
        try:
            sidecar_mtime = path.stat().st_mtime
            if abs(sidecar_mtime - file_mtime) > 1e-6:
                return None
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(raw, list):
            return None
        messages: list[ChatMessage] = []
        for item in raw:
            msg = self._parse_message_item(item)
            if msg is not None:
                messages.append(msg)
        if not messages:
            return None
        return messages[-tail_n:]

    def _read_messages_from_disk(self, session_id: str) -> list[ChatMessage]:
        path = self._messages_path(session_id)
        if not path.is_file():
            return []
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        if not isinstance(raw, list):
            return []
        messages: list[ChatMessage] = []
        for item in raw:
            msg = self._parse_message_item(item)
            if msg is not None:
                messages.append(msg)
        return messages

    def _load_messages(self, session_id: str) -> list[ChatMessage]:
        mtime = self._messages_file_mtime(session_id)
        cached = self._messages_cache.get(session_id)
        if cached is not None and cached[0] == mtime:
            return cached[1]
        messages = self._read_messages_from_disk(session_id)
        if mtime > 0:
            self._messages_cache[session_id] = (mtime, messages)
        else:
            self._messages_cache.pop(session_id, None)
        return messages

    def _needs_message_meta_sync(self, meta: SessionMeta) -> bool:
        file_mtime = self._messages_file_mtime(meta.id)
        if file_mtime <= 0:
            return meta.message_count > 0
        if meta.messages_mtime <= 0:
            return True
        if file_mtime > meta.messages_mtime + 1e-6:
            return True
        if meta.message_count <= 0:
            return True
        if (
            not meta.open_api_session
            and meta.open_api_origin_probed < _OPEN_API_ORIGIN_PROBE
        ):
            return True
        return False

    def _sync_message_derived_meta(
        self,
        meta: SessionMeta,
        *,
        custom_title_touched: set[str] | None = None,
    ) -> bool:
        if not self._needs_message_meta_sync(meta):
            return False
        messages = self._load_messages(meta.id)
        if not messages:
            meta.messages_mtime = self._messages_file_mtime(meta.id)
            return False
        changed = _apply_message_derived_meta(
            meta, messages, custom_title_touched=custom_title_touched
        )
        meta.messages_mtime = self._messages_file_mtime(meta.id)
        if meta.open_api_origin_probed < _OPEN_API_ORIGIN_PROBE:
            meta.open_api_origin_probed = _OPEN_API_ORIGIN_PROBE
            changed = True
        return changed

    def _touch_messages_mtime(self, meta: SessionMeta) -> None:
        meta.messages_mtime = self._messages_file_mtime(meta.id)

    def _save_messages(self, session_id: str, messages: list[ChatMessage]) -> None:
        self._messages_dir.mkdir(parents=True, exist_ok=True)
        payload = [
            {
                "role": m.role,
                "content": m.content,
                "timestamp": m.timestamp,
                **({"images": m.images} if m.images else {}),
                **({"files": m.files} if m.files else {}),
                **({"author_id": m.author_id} if m.author_id else {}),
                **({"author_label": m.author_label} if m.author_label else {}),
                **({"source_tag": m.source_tag} if m.source_tag else {}),
                **({"run_id": m.run_id} if m.run_id else {}),
            }
            for m in messages
        ]
        _atomic_write_text(
            self._messages_path(session_id),
            json.dumps(payload, ensure_ascii=False, separators=_COMPACT_JSON),
        )
        mtime = self._messages_file_mtime(session_id)
        self._messages_cache[session_id] = (mtime, messages)
        self._write_tail_sidecar(session_id, messages)
        self._write_search_sidecar(session_id, messages)
        try:
            if self._messages_dir.resolve() == MESSAGES_DIR.resolve():
                from pangu_links_store import ingest_pangu_urls_from_text

                prev_user = ""
                for msg in messages:
                    content = str(getattr(msg, "content", "") or "")
                    if str(getattr(msg, "role", "") or "") == "user":
                        prev_user = content
                    ingest_pangu_urls_from_text(content, context=prev_user)
        except (ImportError, OSError, TypeError, ValueError):
            pass

    def messages_file_size(self, session_id: str) -> int:
        try:
            return self._messages_path(session_id).stat().st_size
        except OSError:
            return 0

    def _sort_session_items(self, items: list[SessionMeta]) -> list[SessionMeta]:
        pinned = [s for s in items if s.is_pinned]
        unpinned = [s for s in items if not s.is_pinned]
        pinned.sort(key=lambda s: s.pinned_at)
        unpinned.sort(key=lambda s: s.updated_at, reverse=True)
        return pinned + unpinned

    def _list_sessions_readonly(self) -> list[SessionMeta]:
        """lite 轮询专用：共享锁读索引，不做 derived meta 同步或 index 写回。"""
        with self._lock:
            self._reload_index_if_stale()
            items = [s for s in self._sessions.values() if s.message_count > 0]
        return self._sort_session_items(items)

    def _persist_open_api_backfill_from_message_files(self) -> None:
        dirty = False
        for meta in self._sessions.values():
            if meta.message_count <= 0:
                continue
            if _backfill_open_api_session_from_messages_file(
                meta, self._messages_path(meta.id)
            ):
                dirty = True
        if dirty:
            self._save_index()

    def list_sessions(
        self,
        *,
        enrich_names: bool = True,
        sync_derived_meta: bool = True,
        readonly: bool = False,
    ) -> list[SessionMeta]:
        if readonly:
            items = self._list_sessions_readonly()
            needs_backfill = any(
                not meta.open_api_session
                and _messages_file_has_api_source_tag(self._messages_path(meta.id))
                for meta in items
            )
            if needs_backfill:
                with self._exclusive_index():
                    self._reload_index_if_stale()
                    self._persist_open_api_backfill_from_message_files()
                items = self._list_sessions_readonly()
            return items
        with self._exclusive_index():
            self._reload_index_if_stale()
            dirty = False
            for meta in self._sessions.values():
                if meta.source != "dingtalk" or meta.dingtalk_owner_id:
                    continue
                owner_id = parse_dingtalk_user_id(meta.dingtalk_key)
                if owner_id:
                    meta.dingtalk_owner_id = owner_id
                    dirty = True
            items = list(self._sessions.values())
            reverted_custom_titles: set[str] = set()
            if sync_derived_meta:
                for meta in items:
                    if self._sync_message_derived_meta(
                        meta, custom_title_touched=reverted_custom_titles
                    ):
                        dirty = True
            items = [s for s in items if s.message_count > 0]
            if enrich_names and items:
                try:
                    from dingtalk_user_lookup import (
                        collect_all_staff_labels,
                        enrich_session_owner_labels,
                        lookup_auth_user_display_name,
                    )

                    if enrich_session_owner_labels(items):
                        dirty = True
                    known = collect_all_staff_labels(items)
                    for meta in items:
                        if meta.source != "web":
                            continue
                        uid = (meta.web_owner_id or "").strip()
                        if not uid:
                            continue
                        stored = (meta.web_owner_label or "").strip()
                        expected = lookup_auth_user_display_name(uid, stored)
                        if (
                            expected
                            and expected != "未知用户"
                            and stored != expected
                        ):
                            meta.web_owner_label = expected
                            dirty = True
                            continue
                        fallback = (known.get(uid) or "").strip()
                        if fallback and stored != fallback:
                            meta.web_owner_label = fallback
                            dirty = True
                except Exception as exc:  # noqa: BLE001
                    logger.warning("补全钉钉用户姓名失败: %s", exc)
            if dirty:
                self._custom_title_touched.update(reverted_custom_titles)
                try:
                    self._save_index()
                finally:
                    for sid in reverted_custom_titles:
                        self._custom_title_touched.discard(sid)
        return self._sort_session_items(items)

    def find_latest_open_api_session_for_owner(self, owner_id: str) -> SessionMeta | None:
        uid = (owner_id or "").strip()
        if not uid:
            return None
        with self._lock:
            self._reload_index_if_stale()
            candidates = [
                meta
                for meta in self._sessions.values()
                if meta.open_api_session and (meta.web_owner_id or "").strip() == uid
            ]
        if not candidates:
            return None
        return max(candidates, key=lambda item: (item.updated_at or "", item.created_at or ""))

    def resolve_open_api_session_id(self, *, client_key: str, owner_id: str) -> str:
        canonical = open_api_session_id(client_key)
        if self.get_session(canonical) is not None:
            return canonical
        latest = self.find_latest_open_api_session_for_owner(owner_id)
        if latest is not None:
            return latest.id
        return canonical

    def get_or_create_open_api_session(
        self,
        *,
        client_key: str,
        owner_id: str,
        owner_label: str = "",
        title_hint: str = "",
    ) -> SessionMeta:
        session_id = self.resolve_open_api_session_id(
            client_key=client_key,
            owner_id=owner_id,
        )
        uid = (owner_id or "").strip()
        nick = (owner_label or "").strip()
        with self._exclusive_index():
            meta = self._sessions.get(session_id)
            if meta is None:
                now = _now_iso()
                hint = (title_hint or "").strip()
                title = _title_from_text(hint) if hint else "API会话"
                meta = SessionMeta(
                    id=session_id,
                    title=title,
                    created_at=now,
                    updated_at=now,
                    message_count=0,
                    web_owner_id=uid,
                    web_owner_label=nick,
                    open_api_session=True,
                    open_api_origin_probed=_OPEN_API_ORIGIN_PROBE,
                )
                self._sessions[session_id] = meta
                self._save_index()
                self._save_messages(session_id, [])
            else:
                changed = False
                if not meta.open_api_session:
                    meta.open_api_session = True
                    meta.open_api_origin_probed = _OPEN_API_ORIGIN_PROBE
                    changed = True
                if uid and not (meta.web_owner_id or "").strip():
                    meta.web_owner_id = uid
                    changed = True
                if nick and not (meta.web_owner_label or "").strip():
                    meta.web_owner_label = nick
                    changed = True
                hint = (title_hint or "").strip()
                if hint:
                    new_title = _title_from_text(hint)
                    if meta.title != new_title and session_id not in self._custom_title_touched:
                        meta.title = new_title
                        changed = True
                if changed:
                    self._save_index()
        return meta

    def create_session(
        self,
        *,
        title: str = "新对话",
        owner_id: str = "",
        owner_label: str = "",
        open_api_session: bool = False,
    ) -> SessionMeta:
        sid = uuid.uuid4().hex[:16]
        now = _now_iso()
        meta = SessionMeta(
            id=sid,
            title=title.strip() or "新对话",
            created_at=now,
            updated_at=now,
            web_owner_id=(owner_id or "").strip(),
            web_owner_label=(owner_label or "").strip(),
            open_api_session=bool(open_api_session),
            open_api_origin_probed=_OPEN_API_ORIGIN_PROBE if open_api_session else 0,
        )
        with self._exclusive_index():
            self._sessions[sid] = meta
            self._save_index()
        self._save_messages(sid, [])
        return meta

    def get_session(self, session_id: str) -> SessionMeta | None:
        with self._lock:
            self._reload_index_if_stale()
            return self._sessions.get(session_id)

    def mark_open_api_session(self, session_id: str) -> bool:
        """Open API 创建的会话：Web 端只读，仅能通过 API 继续提问。"""
        with self._exclusive_index():
            meta = self._sessions.get(session_id)
            if meta is None:
                return False
            if meta.open_api_session:
                return True
            meta.open_api_session = True
            meta.open_api_origin_probed = _OPEN_API_ORIGIN_PROBE
            self._save_index()
        return True

    def delete_session(self, session_id: str) -> bool:
        with self._exclusive_index():
            if session_id not in self._sessions:
                return False
            del self._sessions[session_id]
            self._save_index(skip_merge=True)
        for path in (
            self._messages_path(session_id),
            self._tail_sidecar_path(session_id),
            self._search_sidecar_path(session_id),
        ):
            path.unlink(missing_ok=True)
        self._invalidate_messages_cache(session_id)
        return True

    def get_messages(
        self,
        session_id: str,
        *,
        tail: int | None = None,
        before: str | None = None,
        limit: int | None = None,
    ) -> tuple[list[ChatMessage], dict[str, Any]]:
        with self._lock:
            self._reload_index_if_stale()
            session_meta = self._sessions.get(session_id)
            if session_meta is None:
                return [], {"total": 0, "has_older": False, "offset": 0}

        before_ts = (before or "").strip()
        tail_n = int(tail or 0)
        file_mtime = self._messages_file_mtime(session_id)
        indexed_total = int(session_meta.message_count or 0)

        if before_ts:
            messages = self._load_messages(session_id)
            total = len(messages)
            older = [msg for msg in messages if (msg.timestamp or "") < before_ts]
            cap = max(1, int(limit or 80))
            slice_msgs = older[-cap:]
            meta: dict[str, Any] = {
                "total": total,
                "has_older": len(older) > len(slice_msgs),
                "offset": total - len(messages) + len(older) - len(slice_msgs),
            }
            return slice_msgs, meta

        if tail_n > 0:
            cached = self._messages_cache.get(session_id)
            if cached is not None and cached[0] == file_mtime and len(cached[1]) >= tail_n:
                slice_msgs = cached[1][-tail_n:]
                total = len(cached[1])
                return slice_msgs, {
                    "total": total,
                    "has_older": total > tail_n,
                    "offset": total - len(slice_msgs),
                }

            try:
                file_size = self._messages_path(session_id).stat().st_size
            except OSError:
                file_size = 0

            if file_size > 0 and file_size <= _TAIL_SIDECAR_SMALL_FILE_BYTES:
                messages = self._load_messages(session_id)
            else:
                sidecar_msgs = self._read_tail_from_sidecar(
                    session_id,
                    tail_n=tail_n,
                    file_mtime=file_mtime,
                )
                if sidecar_msgs is not None:
                    total = indexed_total or len(sidecar_msgs)
                    slice_msgs = sidecar_msgs[-tail_n:]
                    return slice_msgs, {
                        "total": total,
                        "has_older": total > len(slice_msgs),
                        "offset": max(0, total - len(slice_msgs)),
                    }
                messages = self._load_messages(session_id)
                if messages and file_size > _TAIL_SIDECAR_SMALL_FILE_BYTES:
                    self._write_tail_sidecar(session_id, messages)

            total = len(messages)
            slice_msgs = messages[-tail_n:]
            return slice_msgs, {
                "total": total,
                "has_older": total > tail_n,
                "offset": total - len(slice_msgs),
            }

        messages = self._load_messages(session_id)
        total = len(messages)
        meta = {"total": total, "has_older": False, "offset": 0}

        cap = int(limit or 0)
        if cap > 0:
            slice_msgs = messages[:cap]
            meta["has_older"] = total > cap
            meta["offset"] = 0
            return slice_msgs, meta

        return messages, meta

    def get_all_messages(self, session_id: str) -> list[ChatMessage]:
        messages, _ = self.get_messages(session_id)
        return messages

    def get_or_create_dingtalk_session(
        self,
        *,
        dingtalk_key: str,
        label: str = "",
        title_hint: str = "",
        owner_id: str = "",
    ) -> SessionMeta:
        key = (dingtalk_key or "").strip()
        if not key:
            raise ValueError("dingtalk_key 不能为空")
        session_id = dingtalk_session_id(key)
        nick = (label or "").strip()
        uid = (owner_id or "").strip() or parse_dingtalk_user_id(key)
        with self._exclusive_index():
            meta = self._sessions.get(session_id)
            if meta is None:
                now = _now_iso()
                hint = (title_hint or "").strip()
                if hint:
                    title = hint[:40] + ("…" if len(hint) > 40 else "")
                elif nick:
                    title = f"钉钉 · {nick}"
                elif uid:
                    title = f"钉钉 · {uid[:12]}"
                else:
                    title = f"钉钉 · {key.rsplit(':', 1)[-1][:12]}"
                meta = SessionMeta(
                    id=session_id,
                    title=title,
                    created_at=now,
                    updated_at=now,
                    message_count=0,
                    source="dingtalk",
                    dingtalk_key=key,
                    dingtalk_label=nick,
                    dingtalk_owner_id=uid,
                )
                self._sessions[session_id] = meta
                self._save_index()
                self._save_messages(session_id, [])
            else:
                changed = False
                if nick and meta.dingtalk_label != nick:
                    meta.dingtalk_label = nick
                    changed = True
                if uid and not meta.dingtalk_owner_id:
                    meta.dingtalk_owner_id = uid
                    changed = True
                hint = (title_hint or "").strip()
                if hint:
                    new_title = _title_from_text(hint)
                    if meta.title != new_title:
                        meta.title = new_title
                        changed = True
                if changed:
                    self._save_index()
        return meta

    def replace_last_assistant_if_failure(
        self,
        session_id: str,
        content: str,
        *,
        files: list[dict[str, object]] | None = None,
        run_id: str = "",
    ) -> bool:
        """同轮 user 提问已有失败 assistant 时覆盖，避免自动重试落盘多条相同报错。"""
        from run_progress_reply import is_run_failure_reply

        text = (content or "").strip()
        file_list = [entry for entry in (files or []) if isinstance(entry, dict)]
        if not text or not is_run_failure_reply(text):
            return False
        with self._exclusive_index():
            meta = self._sessions.get(session_id)
            if meta is None:
                return False
            messages = self._load_messages(session_id)
            if not messages or messages[-1].role != "assistant":
                return False
            if not is_run_failure_reply(messages[-1].content):
                return False
            messages[-1] = ChatMessage(
                role="assistant",
                content=text,
                timestamp=messages[-1].timestamp,
                files=file_list or messages[-1].files,
                run_id=(run_id or messages[-1].run_id or "").strip(),
            )
            self._save_messages(session_id, messages)
            reverted_custom_titles: set[str] = set()
            _apply_message_derived_meta(
                meta, messages, custom_title_touched=reverted_custom_titles
            )
            self._touch_messages_mtime(meta)
            self._custom_title_touched.update(reverted_custom_titles)
            try:
                self._save_index()
            finally:
                for sid in reverted_custom_titles:
                    self._custom_title_touched.discard(sid)
        return True

    def replace_last_assistant_if_run(
        self,
        session_id: str,
        content: str,
        *,
        run_id: str,
    ) -> bool:
        """同一 run 的末条 assistant 覆盖正文（中断后补用量尾注）。"""
        text = (content or "").strip()
        rid = (run_id or "").strip()
        if not text or not rid:
            return False
        with self._exclusive_index():
            meta = self._sessions.get(session_id)
            if meta is None:
                return False
            messages = self._load_messages(session_id)
            if not messages or messages[-1].role != "assistant":
                return False
            last = messages[-1]
            last_rid = (last.run_id or "").strip()
            if last_rid and last_rid != rid:
                return False
            if (last.content or "").strip() == text:
                return True
            messages[-1] = ChatMessage(
                role="assistant",
                content=text,
                timestamp=last.timestamp,
                images=list(last.images or []),
                files=list(last.files or []),
                author_id=last.author_id,
                author_label=last.author_label,
                source_tag=last.source_tag,
                run_id=rid or last_rid,
            )
            self._save_messages(session_id, messages)
            reverted_custom_titles: set[str] = set()
            _apply_message_derived_meta(
                meta, messages, custom_title_touched=reverted_custom_titles
            )
            self._touch_messages_mtime(meta)
            self._custom_title_touched.update(reverted_custom_titles)
            try:
                self._save_index()
            finally:
                for sid in reverted_custom_titles:
                    self._custom_title_touched.discard(sid)
        return True

    def append_message_if_new(self, session_id: str, role: str, content: str) -> ChatMessage | None:
        text = (content or "").strip()
        if not text or role not in ("user", "assistant"):
            return None
        with self._lock:
            self._reload_index_if_stale()
            meta = self._sessions.get(session_id)
            if meta is None:
                return None
            messages = self._load_messages(session_id)
            if messages and messages[-1].role == role and messages[-1].content == text:
                return None
        return self.append_message(session_id, role, text)

    def upsert_dingtalk_turn(
        self,
        session_id: str,
        user_prompt: str,
        assistant_reply: str,
        *,
        author_id: str = "",
        author_label: str = "",
    ) -> bool:
        """写入或更新一轮钉钉对话；同 prompt 重试时覆盖上一条 assistant。"""
        prompt = (user_prompt or "").strip()
        reply = (assistant_reply or "").strip()
        if not prompt or not reply:
            return False
        uid = (author_id or "").strip()
        label = (author_label or "").strip()
        with self._exclusive_index():
            meta = self._sessions.get(session_id)
            if meta is None:
                return False
            messages = self._load_messages(session_id)

            if _turn_already_synced(messages, prompt, reply):
                return False

            reverted_custom_titles: set[str] = set()
            if messages and messages[-1].role == "assistant":
                for msg in reversed(messages[:-1]):
                    if msg.role == "user" and msg.content == prompt:
                        if uid and not (msg.author_id or "").strip():
                            msg.author_id = uid
                        if label and not (msg.author_label or "").strip():
                            msg.author_label = label
                        messages[-1] = ChatMessage(role="assistant", content=reply)
                        self._save_messages(session_id, messages)
                        _apply_message_derived_meta(
                            meta, messages, custom_title_touched=reverted_custom_titles
                        )
                        self._touch_messages_mtime(meta)
                        self._custom_title_touched.update(reverted_custom_titles)
                        try:
                            self._save_index()
                        finally:
                            for sid in reverted_custom_titles:
                                self._custom_title_touched.discard(sid)
                        return True
                    if msg.role == "user":
                        break

            if not (
                messages
                and messages[-1].role == "user"
                and messages[-1].content == prompt
            ):
                messages.append(
                    ChatMessage(
                        role="user",
                        content=prompt,
                        author_id=uid,
                        author_label=label,
                    )
                )
            messages.append(ChatMessage(role="assistant", content=reply))
            self._save_messages(session_id, messages)
            _apply_message_derived_meta(
                meta, messages, custom_title_touched=reverted_custom_titles
            )
            self._touch_messages_mtime(meta)
            self._custom_title_touched.update(reverted_custom_titles)
            try:
                self._save_index()
            finally:
                for sid in reverted_custom_titles:
                    self._custom_title_touched.discard(sid)
        return True

    def ensure_web_owner(
        self,
        session_id: str,
        *,
        owner_id: str = "",
        owner_label: str = "",
    ) -> bool:
        """首次写入网页会话归属；已有归属则不再变更。"""
        uid = (owner_id or "").strip()
        label = (owner_label or "").strip()
        if not uid:
            return False
        with self._exclusive_index():
            meta = self._sessions.get(session_id)
            if meta is None or meta.source != "web":
                return False
            if (meta.web_owner_id or "").strip():
                return False
            meta.web_owner_id = uid
            if label:
                meta.web_owner_label = label
            self._save_index()
        return True

    def set_session_pinned(
        self,
        session_id: str,
        *,
        pinned: bool,
    ) -> tuple[bool, str]:
        """设置会话置顶（全局可见，落盘共享）。"""
        with self._exclusive_index():
            meta = self._sessions.get(session_id)
            if meta is None:
                return False, "session not found"
            self._pinned_touched.add(session_id)
            try:
                meta.pinned_at = _now_iso() if pinned else ""
                self._save_index()
            finally:
                self._pinned_touched.discard(session_id)
        return True, ""

    def set_session_custom_title(
        self,
        session_id: str,
        *,
        title: str,
    ) -> tuple[bool, str]:
        """设置会话外显标题；空字符串表示恢复为自动标题。"""
        with self._exclusive_index():
            meta = self._sessions.get(session_id)
            if meta is None:
                return False, "session not found"
            messages = self._load_messages(session_id)
            reverted_custom_titles: set[str] = set()
            if messages:
                _apply_message_derived_meta(
                    meta, messages, custom_title_touched=reverted_custom_titles
                )
                self._touch_messages_mtime(meta)
            self._custom_title_touched.update(reverted_custom_titles)
            self._custom_title_touched.add(session_id)
            try:
                meta.custom_title = _normalize_custom_title(title)
                self._save_index()
            finally:
                self._custom_title_touched.discard(session_id)
                for sid in reverted_custom_titles:
                    self._custom_title_touched.discard(sid)
        return True, ""

    def set_web_collaborators(
        self,
        session_id: str,
        *,
        owner_id: str,
        collaborator_ids: list[str],
    ) -> tuple[bool, str]:
        """会话拥有者设置共同对话成员。"""
        uid = (owner_id or "").strip()
        if not uid:
            return False, "missing owner"
        normalized: list[str] = []
        seen: set[str] = set()
        for raw in collaborator_ids:
            staff_id = str(raw or "").strip()
            if not staff_id or staff_id == uid or staff_id in seen:
                continue
            seen.add(staff_id)
            normalized.append(staff_id)
        with self._exclusive_index():
            meta = self._sessions.get(session_id)
            if meta is None:
                return False, "session not found"
            if meta.source != "web":
                return False, "only web sessions support collaborators"
            if meta.open_api_session:
                return False, "forbidden"
            session_owner = (meta.web_owner_id or "").strip()
            if not session_owner:
                return False, "session owner not set"
            if session_owner != uid:
                return False, "forbidden"
            meta.web_collaborator_ids = normalized
            meta.updated_at = _now_iso()
            self._collaborators_touched.add(session_id)
            try:
                self._save_index()
            finally:
                self._collaborators_touched.discard(session_id)
        return True, ""

    def leave_web_collaboration(
        self,
        session_id: str,
        *,
        staff_id: str,
    ) -> tuple[bool, str]:
        """共建成员主动退出（从共建列表移除本人）。"""
        uid = (staff_id or "").strip()
        if not uid:
            return False, "missing staff id"
        with self._exclusive_index():
            meta = self._sessions.get(session_id)
            if meta is None:
                return False, "session not found"
            if meta.source != "web":
                return False, "only web sessions support collaborators"
            if meta.open_api_session:
                return False, "forbidden"
            if not meta.is_collaborator(uid):
                return False, "not a collaborator"
            meta.web_collaborator_ids = [
                collab_id
                for collab_id in meta.web_collaborator_ids
                if (collab_id or "").strip() and collab_id.strip() != uid
            ]
            meta.updated_at = _now_iso()
            self._collaborators_touched.add(session_id)
            try:
                self._save_index()
            finally:
                self._collaborators_touched.discard(session_id)
        return True, ""

    def is_read_only_for_viewer(
        self,
        session_id: str,
        viewer_staff_id: str | None = None,
    ) -> bool:
        with self._lock:
            self._reload_index_if_stale()
            meta = self._sessions.get(session_id)
        if meta is None:
            return True
        return meta.is_read_only_for_viewer(viewer_staff_id)

    def is_read_only(self, session_id: str) -> bool:
        """兼容旧调用：未提供 viewer 时，有归属的网页会话视为只读。"""
        return self.is_read_only_for_viewer(session_id, viewer_staff_id=None)

    def append_message(
        self,
        session_id: str,
        role: str,
        content: str,
        *,
        images: list[str] | None = None,
        files: list[dict[str, object]] | None = None,
        author_id: str = "",
        author_label: str = "",
        source_tag: str = "",
        run_id: str = "",
    ) -> ChatMessage | None:
        text = (content or "").strip()
        image_list = [path.strip() for path in (images or []) if str(path).strip()]
        file_list = [entry for entry in (files or []) if isinstance(entry, dict)]
        if not text and not image_list and not file_list:
            return None
        with self._exclusive_index():
            meta = self._sessions.get(session_id)
            if meta is None:
                return None
            messages = self._load_messages(session_id)
            normalized_source_tag = (source_tag or "").strip()
            msg = ChatMessage(
                role=role,
                content=text,
                images=image_list,
                files=file_list,
                author_id=(author_id or "").strip(),
                author_label=(author_label or "").strip(),
                source_tag=normalized_source_tag,
                run_id=(run_id or "").strip(),
            )
            if normalized_source_tag == "API":
                meta.open_api_session = True
                meta.open_api_origin_probed = _OPEN_API_ORIGIN_PROBE
            messages.append(msg)
            self._save_messages(session_id, messages)
            reverted_custom_titles: set[str] = set()
            _apply_message_derived_meta(
                meta, messages, custom_title_touched=reverted_custom_titles
            )
            self._touch_messages_mtime(meta)
            self._custom_title_touched.update(reverted_custom_titles)
            try:
                self._save_index()
            finally:
                for sid in reverted_custom_titles:
                    self._custom_title_touched.discard(sid)
        return msg

    def user_key(self, session_id: str) -> str:
        return f"web:{session_id}"


_STORE: WebSessionStore | None = None


def get_session_store() -> WebSessionStore:
    global _STORE
    if _STORE is None:
        data_dir = resolve_web_agent_data_dir()
        _STORE = WebSessionStore(
            index_path=data_dir / "sessions.json",
            messages_dir=data_dir / "messages",
        )
    return _STORE
