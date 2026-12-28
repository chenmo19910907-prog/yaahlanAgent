"""按提问人记录每次思考消耗次数，并支持按天/按月查询与排行。"""

from __future__ import annotations

import fcntl
import json
import logging
import os
import re
import threading
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from analytics_store import (
    BJ,
    DEFAULT_USAGE_RANGE,
    _parse_ts,
    resolve_usage_custom_range,
    resolve_usage_range,
)
from web_session_store import parse_dingtalk_user_id, resolve_web_agent_data_dir

logger = logging.getLogger("web-agent")

STORE_NAME = "user_thinking_usage.jsonl"
BACKFILL_MARKER_NAME = ".user_thinking_usage_backfill_done"
LOCK_NAME = ".user_thinking_usage.lock"

_FOOTER_RE = re.compile(r"本次思考消耗\s+(\d+)\s+次（(\d+)→(\d+)）")
_DAY_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MONTH_RE = re.compile(r"^\d{4}-\d{2}$")

_THREAD_LOCK = threading.RLock()
_STORE: UserThinkingUsageStore | None = None
_BACKFILL_ONCE_DONE = False


def parse_thinking_usage_footer(text: str) -> tuple[int, int, int] | None:
    """从回复尾注解析 (delta, before, after)。"""
    match = _FOOTER_RE.search(str(text or ""))
    if not match:
        return None
    try:
        delta = int(match.group(1))
        before = int(match.group(2))
        after = int(match.group(3))
    except (TypeError, ValueError):
        return None
    if delta < 0 or after < before or delta != after - before:
        return None
    return delta, before, after


def resolve_thinking_range(
    *,
    range_key: str = "",
    day: str = "",
    month: str = "",
    start_date: str = "",
    end_date: str = "",
) -> tuple[datetime, datetime, str, str]:
    """返回 (start_utc, end_utc, label, key)，边界按北京时间。"""
    day_key = (day or "").strip()
    month_key = (month or "").strip()
    start_key = (start_date or "").strip()
    end_key = (end_date or "").strip()
    if start_key and end_key:
        return resolve_usage_custom_range(start_key, end_key)
    if day_key:
        if not _DAY_RE.fullmatch(day_key):
            raise ValueError("日期格式无效，请使用 YYYY-MM-DD")
        return resolve_usage_custom_range(day_key, day_key)
    if month_key:
        if not _MONTH_RE.fullmatch(month_key):
            raise ValueError("月份格式无效，请使用 YYYY-MM")
        try:
            start_bj = datetime.strptime(month_key + "-01", "%Y-%m-%d").replace(tzinfo=BJ)
        except ValueError as exc:
            raise ValueError("月份格式无效，请使用 YYYY-MM") from exc
        if start_bj.month == 12:
            next_month = start_bj.replace(year=start_bj.year + 1, month=1)
        else:
            next_month = start_bj.replace(month=start_bj.month + 1)
        end_bj = (next_month - timedelta(days=1)).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        now_bj = datetime.now(BJ)
        today = now_bj.replace(hour=0, minute=0, second=0, microsecond=0)
        if start_bj > today:
            raise ValueError("月份不能晚于本月")
        if end_bj > today:
            end_bj = today
        return resolve_usage_custom_range(
            start_bj.strftime("%Y-%m-%d"),
            end_bj.strftime("%Y-%m-%d"),
        )
    key = (range_key or DEFAULT_USAGE_RANGE).strip().lower() or "day"
    if key not in ("day", "month", "yesterday", "last_month", "week", "7d", "30d", "180d"):
        key = "day"
    return resolve_usage_range(key)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _data_dir() -> Path:
    return resolve_web_agent_data_dir()


def _resolve_caller_identity(
    *,
    staff_id: str = "",
    display_name: str = "",
) -> tuple[str, str]:
    sid = (staff_id or "").strip()
    name = (display_name or "").strip()
    if not sid:
        for key in (
            "WEB_AGENT_CALLER_STAFF_ID",
            "WEB_AGENT_STAFF_ID",
            "DINGTALK_SENDER_STAFF_ID",
        ):
            sid = (os.environ.get(key) or "").strip()
            if sid:
                break
    if not name:
        name = (os.environ.get("WEB_AGENT_CALLER_NAME") or "").strip()
    return sid, name


def _session_owner(item: dict[str, Any]) -> tuple[str, str]:
    source = str(item.get("source") or "").strip()
    if source == "dingtalk":
        owner = str(item.get("dingtalk_owner_id") or "").strip()
        if not owner:
            owner = parse_dingtalk_user_id(str(item.get("dingtalk_key") or ""))
        label = str(item.get("dingtalk_label") or "").strip()
        return owner, label
    owner = str(item.get("web_owner_id") or "").strip()
    label = str(item.get("web_owner_label") or "").strip()
    return owner, label


class UserThinkingUsageStore:
    def __init__(self, data_dir: Path | None = None) -> None:
        self._data_dir = Path(data_dir) if data_dir is not None else _data_dir()
        self._path = self._data_dir / STORE_NAME
        self._lock_path = self._data_dir / LOCK_NAME
        self._marker_path = self._data_dir / BACKFILL_MARKER_NAME
        self._thread_lock = threading.RLock()
        self._known_ids: set[str] | None = None

    def _ensure_dir(self) -> None:
        self._data_dir.mkdir(parents=True, exist_ok=True)

    def _open_lock_fd(self) -> int:
        self._ensure_dir()
        return os.open(str(self._lock_path), os.O_CREAT | os.O_RDWR)

    def _load_rows_unlocked(self) -> list[dict[str, Any]]:
        if not self._path.is_file():
            return []
        rows: list[dict[str, Any]] = []
        try:
            text = self._path.read_text(encoding="utf-8")
        except OSError as exc:
            logger.warning("读取思考消耗记录失败: %s", exc)
            return []
        for line in text.splitlines():
            raw = line.strip()
            if not raw:
                continue
            try:
                item = json.loads(raw)
            except json.JSONDecodeError:
                continue
            if isinstance(item, dict):
                rows.append(item)
        return rows

    def _known_ids_unlocked(self) -> set[str]:
        if self._known_ids is not None:
            return self._known_ids
        ids: set[str] = set()
        for row in self._load_rows_unlocked():
            rid = str(row.get("run_id") or "").strip()
            if rid:
                ids.add(rid)
        self._known_ids = ids
        return ids

    def record(
        self,
        *,
        staff_id: str,
        thinking_count: int,
        display_name: str = "",
        run_id: str = "",
        session_id: str = "",
        before_used: int | None = None,
        after_used: int | None = None,
        source: str = "web",
        ts: str = "",
        question_preview: str = "",
    ) -> bool:
        sid = (staff_id or "").strip()
        if not sid:
            return False
        try:
            count = int(thinking_count)
        except (TypeError, ValueError):
            return False
        if count < 0:
            return False
        rid = (run_id or "").strip()
        payload = {
            "ts": (ts or "").strip() or _now_iso(),
            "staff_id": sid[:64],
            "display_name": (display_name or "").strip()[:64],
            "thinking_count": count,
            "run_id": rid[:64],
            "session_id": (session_id or "").strip()[:64],
            "source": (source or "web").strip()[:16] or "web",
            "question_preview": (question_preview or "").strip()[:120],
        }
        if before_used is not None:
            payload["before_used"] = int(before_used)
        if after_used is not None:
            payload["after_used"] = int(after_used)

        fd = -1
        with self._thread_lock:
            try:
                fd = self._open_lock_fd()
                fcntl.flock(fd, fcntl.LOCK_EX)
                known = self._known_ids_unlocked()
                if rid and rid in known:
                    return False
                self._ensure_dir()
                with open(self._path, "a", encoding="utf-8") as fp:
                    fp.write(json.dumps(payload, ensure_ascii=False) + "\n")
                if rid:
                    known.add(rid)
                return True
            except OSError as exc:
                logger.warning("写入思考消耗记录失败: %s", exc)
                return False
            finally:
                if fd >= 0:
                    try:
                        fcntl.flock(fd, fcntl.LOCK_UN)
                    except OSError:
                        pass
                    os.close(fd)

    def iter_rows(self) -> list[dict[str, Any]]:
        self.ensure_backfill()
        with self._thread_lock:
            fd = -1
            try:
                fd = self._open_lock_fd()
                fcntl.flock(fd, fcntl.LOCK_SH)
                return self._load_rows_unlocked()
            except OSError as exc:
                logger.warning("读取思考消耗记录失败: %s", exc)
                return []
            finally:
                if fd >= 0:
                    try:
                        fcntl.flock(fd, fcntl.LOCK_UN)
                    except OSError:
                        pass
                    os.close(fd)

    def _rows_in_range(
        self,
        start: datetime,
        end: datetime,
        *,
        staff_id: str = "",
        query: str = "",
    ) -> list[dict[str, Any]]:
        sid_filter = (staff_id or "").strip()
        q = (query or "").strip().lower()
        out: list[dict[str, Any]] = []
        for row in self.iter_rows():
            ts = _parse_ts(str(row.get("ts") or ""))
            if ts is None or ts < start or ts > end:
                continue
            sid = str(row.get("staff_id") or "").strip()
            if not sid:
                continue
            if sid_filter and sid != sid_filter:
                continue
            if q:
                name = str(row.get("display_name") or "").strip().lower()
                if q not in sid.lower() and q not in name:
                    continue
            out.append(row)
        return out

    def search_users(self, query: str = "", *, limit: int = 50) -> dict[str, Any]:
        q = (query or "").strip().lower()
        max_items = max(1, min(int(limit or 50), 200))
        users: dict[str, str] = {}
        counts: dict[str, int] = defaultdict(int)
        for row in self.iter_rows():
            sid = str(row.get("staff_id") or "").strip()
            if not sid:
                continue
            name = str(row.get("display_name") or "").strip() or sid
            users[sid] = name or users.get(sid, sid)
            counts[sid] += int(row.get("thinking_count") or 0)
        items: list[dict[str, Any]] = []
        for sid, name in users.items():
            if q and q not in sid.lower() and q not in name.lower():
                continue
            items.append(
                {
                    "staffId": sid,
                    "displayName": name,
                    "thinkingCount": int(counts.get(sid, 0)),
                }
            )
        items.sort(key=lambda item: (-int(item["thinkingCount"]), str(item["displayName"]), str(item["staffId"])))
        return {"query": query or "", "userCount": len(items), "items": items[:max_items]}

    def summarize_user(
        self,
        *,
        staff_id: str = "",
        query: str = "",
        range_key: str = "day",
        day: str = "",
        month: str = "",
        start_date: str = "",
        end_date: str = "",
    ) -> dict[str, Any]:
        start, end, label, key = resolve_thinking_range(
            range_key=range_key,
            day=day,
            month=month,
            start_date=start_date,
            end_date=end_date,
        )
        sid = (staff_id or "").strip()
        q = (query or "").strip()
        if not sid and q:
            matched = self.search_users(q, limit=20)["items"]
            if len(matched) == 1:
                sid = str(matched[0]["staffId"])
            elif not matched:
                return {
                    "range": key,
                    "rangeLabel": label,
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                    "query": q,
                    "matches": [],
                    "staffId": "",
                    "displayName": "",
                    "thinkingCount": 0,
                    "questionCount": 0,
                    "daily": [],
                    "monthly": [],
                }
            else:
                return {
                    "range": key,
                    "rangeLabel": label,
                    "start": start.isoformat(),
                    "end": end.isoformat(),
                    "query": q,
                    "matches": matched,
                    "staffId": "",
                    "displayName": "",
                    "thinkingCount": 0,
                    "questionCount": 0,
                    "daily": [],
                    "monthly": [],
                }
        if not sid:
            raise ValueError("请提供 staffId 或搜索关键词")

        rows = self._rows_in_range(start, end, staff_id=sid)
        display = ""
        thinking = 0
        daily: dict[str, dict[str, int]] = {}
        monthly: dict[str, dict[str, int]] = {}
        for row in rows:
            count = int(row.get("thinking_count") or 0)
            thinking += count
            name = str(row.get("display_name") or "").strip()
            if name:
                display = name
            ts = _parse_ts(str(row.get("ts") or ""))
            if ts is None:
                continue
            bj = ts.astimezone(BJ)
            day_key = bj.strftime("%Y-%m-%d")
            month_key = bj.strftime("%Y-%m")
            day_row = daily.setdefault(day_key, {"thinkingCount": 0, "questionCount": 0})
            day_row["thinkingCount"] += count
            day_row["questionCount"] += 1
            month_row = monthly.setdefault(month_key, {"thinkingCount": 0, "questionCount": 0})
            month_row["thinkingCount"] += count
            month_row["questionCount"] += 1
        if not display:
            found = self.search_users(sid, limit=1)["items"]
            if found:
                display = str(found[0].get("displayName") or "")
        return {
            "range": key,
            "rangeLabel": label,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "query": q,
            "matches": [],
            "staffId": sid,
            "displayName": display or sid,
            "thinkingCount": thinking,
            "questionCount": len(rows),
            "daily": [
                {"date": day_key, **daily[day_key]}
                for day_key in sorted(daily.keys())
            ],
            "monthly": [
                {"month": month_key, **monthly[month_key]}
                for month_key in sorted(monthly.keys())
            ],
        }

    def summarize_rank(
        self,
        *,
        range_key: str = "day",
        day: str = "",
        month: str = "",
        start_date: str = "",
        end_date: str = "",
        query: str = "",
        limit: int = 50,
    ) -> dict[str, Any]:
        start, end, label, key = resolve_thinking_range(
            range_key=range_key,
            day=day,
            month=month,
            start_date=start_date,
            end_date=end_date,
        )
        max_items = max(1, min(int(limit or 50), 200))
        counts: dict[str, int] = defaultdict(int)
        questions: dict[str, int] = defaultdict(int)
        names: dict[str, str] = {}
        for row in self._rows_in_range(start, end, query=query):
            sid = str(row.get("staff_id") or "").strip()
            counts[sid] += int(row.get("thinking_count") or 0)
            questions[sid] += 1
            name = str(row.get("display_name") or "").strip()
            if name:
                names[sid] = name
        ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        items = []
        for index, (sid, count) in enumerate(ranked[:max_items], start=1):
            items.append(
                {
                    "rank": index,
                    "staffId": sid,
                    "displayName": names.get(sid) or sid,
                    "thinkingCount": count,
                    "questionCount": questions.get(sid, 0),
                }
            )
        return {
            "range": key,
            "rangeLabel": label,
            "start": start.isoformat(),
            "end": end.isoformat(),
            "query": query or "",
            "totalThinkingCount": sum(counts.values()),
            "userCount": len(counts),
            "items": items,
        }

    def ensure_backfill(self) -> int:
        """从历史会话消息回填已有「本次思考消耗」尾注。"""
        global _BACKFILL_ONCE_DONE
        if self._marker_path.is_file():
            return 0
        with _THREAD_LOCK:
            if self._marker_path.is_file():
                return 0
            added = self._backfill_from_messages()
            try:
                self._ensure_dir()
                self._marker_path.write_text(
                    json.dumps({"added": added, "ts": _now_iso()}, ensure_ascii=False),
                    encoding="utf-8",
                )
            except OSError as exc:
                logger.warning("写入思考消耗回填标记失败: %s", exc)
            _BACKFILL_ONCE_DONE = True
            return added

    def _backfill_from_messages(self) -> int:
        messages_dir = self._data_dir / "messages"
        sessions_index = self._data_dir / "sessions.json"
        if not messages_dir.is_dir():
            return 0
        sessions: dict[str, Any] = {}
        if sessions_index.is_file():
            try:
                raw = json.loads(sessions_index.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    sessions = raw
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning("回填思考消耗时读取 sessions 失败: %s", exc)

        added = 0
        for path in messages_dir.glob("*.json"):
            session_id = path.stem
            try:
                rows = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            if not isinstance(rows, list):
                continue
            meta = sessions.get(session_id) if isinstance(sessions.get(session_id), dict) else {}
            owner_id, owner_label = _session_owner(meta if isinstance(meta, dict) else {})
            source = str((meta or {}).get("source") or "web").strip() or "web"
            last_user: dict[str, Any] | None = None
            for row in rows:
                if not isinstance(row, dict):
                    continue
                role = str(row.get("role") or "").strip()
                if role == "user":
                    last_user = row
                    continue
                if role != "assistant":
                    continue
                parsed = parse_thinking_usage_footer(str(row.get("content") or ""))
                if parsed is None:
                    continue
                delta, before, after = parsed
                staff_id = ""
                display_name = ""
                preview = ""
                if last_user is not None:
                    staff_id = str(last_user.get("author_id") or "").strip()
                    display_name = str(last_user.get("author_label") or "").strip()
                    preview = str(last_user.get("content") or "").strip()
                if not staff_id:
                    staff_id = owner_id
                if not display_name:
                    display_name = owner_label
                run_id = str(row.get("run_id") or "").strip()
                if not run_id:
                    ts = str(row.get("timestamp") or "").strip()
                    run_id = f"hist:{session_id}:{ts}:{before}:{after}"
                if self.record(
                    staff_id=staff_id,
                    display_name=display_name,
                    thinking_count=delta,
                    run_id=run_id,
                    session_id=session_id,
                    before_used=before,
                    after_used=after,
                    source=source,
                    ts=str(row.get("timestamp") or ""),
                    question_preview=preview,
                ):
                    added += 1
        return added


def get_user_thinking_usage_store() -> UserThinkingUsageStore:
    global _STORE
    if _STORE is None:
        _STORE = UserThinkingUsageStore()
    return _STORE


def record_thinking_usage_from_reply(
    text: str,
    *,
    staff_id: str = "",
    display_name: str = "",
    run_id: str = "",
    session_id: str = "",
    source: str = "web",
    question_preview: str = "",
    ts: str = "",
) -> bool:
    parsed = parse_thinking_usage_footer(text)
    if parsed is None:
        return False
    delta, before, after = parsed
    sid, name = _resolve_caller_identity(staff_id=staff_id, display_name=display_name)
    rid = (run_id or os.environ.get("WEB_AGENT_RUN_ID") or "").strip()
    if not sid:
        return False
    try:
        return get_user_thinking_usage_store().record(
            staff_id=sid,
            display_name=name,
            thinking_count=delta,
            run_id=rid,
            session_id=session_id,
            before_used=before,
            after_used=after,
            source=source,
            ts=ts,
            question_preview=question_preview,
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("记录思考消耗失败: %s", exc)
        return False
