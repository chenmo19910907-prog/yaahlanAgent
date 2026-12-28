"""Agent 单次运行：结束时展示桥接账号 Included 消耗（Dashboard 只读，不占 Included 额度）。"""

from __future__ import annotations

import logging
import os
import threading
import time
from typing import Callable

logger = logging.getLogger("web-agent")

_on_update_noop: Callable[[], None] = lambda: None


def _disabled() -> bool:
    return os.environ.get("CURSOR_USAGE_RUN_DELTA_DISABLE", "").strip().lower() in (
        "1",
        "true",
        "yes",
    )


def _fetch_pair(account_id: str) -> tuple[int, int] | None:
    from cursor_usage import fetch_dashboard_included_request_usage_pair

    try:
        return fetch_dashboard_included_request_usage_pair(account_id=account_id)
    except Exception as exc:  # noqa: BLE001
        logger.debug("Included 运行快照查询失败 account=%s: %s", account_id, exc)
        return None


def _format_count(used: int, limit: int | None) -> str:
    if limit is not None and limit > 0:
        return f"{used}/{int(limit)}"
    return str(used)


def format_before_line(used: int, limit: int | None) -> str:
    return f"Included-request（思考前）：{_format_count(used, limit)}"


def format_after_line(before_used: int, after_used: int, limit: int | None) -> str:
    delta = after_used - before_used
    if delta < 0:
        return ""
    sign = f"+{delta}"
    after_s = _format_count(after_used, limit)
    return f"Included-request（思考后）：{after_s}（{sign}）"


def format_run_footer(before_used: int, after_used: int, limit: int | None) -> str:
    del limit  # 尾注仅展示次数区间，不展示配额上限
    delta = after_used - before_used
    if delta <= 0:
        return ""
    return f"\n\n本次思考消耗 {delta} 次（{before_used}→{after_used}）"


def _reload_bridge_env() -> None:
    try:
        import sys
        from pathlib import Path

        gateway_dir = Path(__file__).resolve().parents[1] / "dingtalk_gateway"
        if str(gateway_dir) not in sys.path:
            sys.path.insert(0, str(gateway_dir))
        from env_loader import load_env_local

        load_env_local()
    except Exception as exc:  # noqa: BLE001
        logger.debug("重载桥接环境失败: %s", exc)


def current_bridge_account_id() -> str:
    _reload_bridge_env()
    try:
        from cursor_usage_threshold_notify import resolve_bridge_usage_account

        aid, _, _ = resolve_bridge_usage_account()
        return str(aid or "").strip()
    except Exception as exc:  # noqa: BLE001
        logger.debug("解析当前桥接用量账号失败: %s", exc)
        return ""


def account_switched_during_run(
    *,
    before_account_id: str = "",
    started_at: float | None = None,
) -> bool:
    """本轮思考期间发生过桥接账号切换时返回 True。"""
    if started_at is not None:
        try:
            from cursor_usage_api_key_switch import last_api_key_switch_ts

            switch_ts = last_api_key_switch_ts()
            if switch_ts and switch_ts >= float(started_at) - 1.0:
                return True
        except Exception as exc:  # noqa: BLE001
            logger.debug("读取 API Key 切换时间失败: %s", exc)
    before = (before_account_id or "").strip()
    if not before:
        return False
    current = current_bridge_account_id()
    return bool(current and current != before)


def append_usage_footer(text: str, footer: str) -> str:
    """将用量尾注拼到正文末尾（已存在则不重复）。"""
    body = (text or "").rstrip()
    extra = (footer or "").strip()
    if not extra:
        return text or ""
    if extra in body:
        return body
    if not body:
        return extra
    return f"{body}\n\n{extra}" if not extra.startswith("\n") else f"{body}{extra}"


def _poll_usage_footer(
    before_used: int,
    *,
    account_id: str = "",
    wait_s: float = 12.0,
) -> str:
    """用已知思考前计数轮询 Dashboard after，拼尾注；Δ=0 或失败返回空串。"""
    import time

    if _disabled():
        return ""
    aid = (account_id or "").strip()
    if not aid:
        try:
            from cursor_usage_threshold_notify import resolve_bridge_usage_account

            aid, _, _ = resolve_bridge_usage_account()
        except Exception as exc:  # noqa: BLE001
            logger.debug("中断用量解析账号失败: %s", exc)
            return ""
    if not aid:
        return ""
    end = time.monotonic() + max(0.0, float(wait_s))
    after: tuple[int, int | None] | None = None
    while True:
        pair = _fetch_pair(aid)
        if pair is not None:
            used, limit = pair
            lim = int(limit) if limit and limit > 0 else None
            after = (used, lim)
            if used < before_used:
                return ""
            if used != before_used:
                break
        if time.monotonic() >= end:
            break
        time.sleep(0.45)
    if after is None:
        return ""
    a_used, a_lim = after
    if a_used <= before_used:
        return ""
    return format_run_footer(before_used, a_used, a_lim)


def persist_run_usage_before(run_id: str, used: int, account_id: str = "") -> None:
    """将思考前 Included 计数写入 run snapshot（仅首次写入）。"""
    rid = (run_id or "").strip()
    if not rid:
        return
    try:
        from web_run_store import get_run_store

        get_run_store().set_usage_before_used(rid, int(used), account_id=account_id)
    except Exception as exc:  # noqa: BLE001
        logger.debug("落盘 usage_before 失败 run=%s: %s", rid, exc)


def capture_run_usage_before_async(run_id: str) -> None:
    """后台拉取思考前用量并落盘，供中断收尾使用。"""
    rid = (run_id or "").strip()
    if not rid or _disabled():
        return

    def _job() -> None:
        try:
            from cursor_usage_threshold_notify import resolve_bridge_usage_account

            aid, _, _ = resolve_bridge_usage_account()
            if not aid:
                return
            pair = _fetch_pair(aid)
            if pair is None:
                return
            persist_run_usage_before(rid, int(pair[0]), account_id=aid)
        except Exception as exc:  # noqa: BLE001
            logger.debug("异步捕获 usage_before 失败 run=%s: %s", rid, exc)

    threading.Thread(target=_job, daemon=True, name="cursor-usage-before-run").start()


def footer_for_interrupted_run(run_id: str, *, wait_s: float = 12.0) -> str:
    """中断/失败收尾：用落盘的思考前计数拉 after 拼尾注。"""
    rid = (run_id or "").strip()
    if not rid or _disabled():
        return ""
    import time

    started = time.monotonic()
    deadline = started + max(0.0, float(wait_s))
    before: int | None = None
    try:
        from web_run_store import get_run_store

        store = get_run_store()
        # 思考前计数由 worker 异步落盘；中断可能早于首次写入。
        while True:
            try:
                before = store.get_usage_before_used(rid)
            except Exception as exc:  # noqa: BLE001
                logger.debug("读取 usage_before 失败 run=%s: %s", rid, exc)
                before = None
            if before is not None:
                break
            if time.monotonic() >= min(deadline, started + 3.0):
                break
            time.sleep(0.2)
    except Exception as exc:  # noqa: BLE001
        logger.debug("读取 usage_before 失败 run=%s: %s", rid, exc)
        return ""
    if before is None:
        return ""
    before_account_id = ""
    started_at: float | None = None
    try:
        from web_run_store import get_run_store

        store = get_run_store()
        before_account_id = str(store.get_usage_before_account_id(rid) or "").strip()
        meta = store.get_run(rid)
        if meta is not None:
            started_at = float(getattr(meta, "started_at", 0.0) or 0.0) or None
    except Exception as exc:  # noqa: BLE001
        logger.debug("读取 usage_before 账号失败 run=%s: %s", rid, exc)
    if account_switched_during_run(
        before_account_id=before_account_id,
        started_at=started_at,
    ):
        return ""
    remaining = max(0.0, deadline - time.monotonic())
    footer = _poll_usage_footer(
        int(before),
        account_id=before_account_id,
        wait_s=remaining,
    )
    if account_switched_during_run(
        before_account_id=before_account_id,
        started_at=started_at,
    ):
        return ""
    return footer


class RunIncludedUsageTracker:
    """异步拉取思考前/后 Included 计数；查询失败则对应行留空。"""

    def __init__(self, *, on_update: Callable[[], None] | None = None) -> None:
        self._on_update = on_update or _on_update_noop
        self._lock = threading.Lock()
        self._account_id = ""
        self._before: tuple[int, int | None] | None = None
        self._after_thinking: tuple[int, int | None] | None = None
        self._after_run: tuple[int, int | None] | None = None
        self._thinking_end_requested = False
        self._run_end_requested = False
        self._started = False
        self._started_at = 0.0

    def start(self) -> None:
        if _disabled():
            return
        with self._lock:
            if self._started:
                return
            self._started = True
            self._started_at = time.time()
        threading.Thread(target=self._load_before, daemon=True, name="cursor-usage-before").start()

    def mark_thinking_end(self) -> None:
        with self._lock:
            if self._thinking_end_requested or self._before is None:
                return
            self._thinking_end_requested = True
        threading.Thread(
            target=self._load_after_thinking,
            daemon=True,
            name="cursor-usage-after-think",
        ).start()

    def finish_run(self) -> None:
        with self._lock:
            if self._run_end_requested:
                return
            self._run_end_requested = True
            need_after = self._before is not None and self._after_thinking is None
        if need_after:
            threading.Thread(
                target=self._load_after_thinking,
                daemon=True,
                name="cursor-usage-after-think",
            ).start()
        threading.Thread(target=self._load_after_run, daemon=True, name="cursor-usage-after-run").start()

    def footer_for_answer(self, *, wait_s: float = 18.0) -> str:
        """阻塞至多 wait_s 等待运行结束快照，用于拼入最终回复。

        Cursor Dashboard Included 入库常有数秒～十余秒延迟；短任务（如发 1 钻）
        若只采一次 after，易出现 before==after 而被省略尾注。此处在窗口内轮询，
        直到用量出现增量或超时。
        """
        import time

        self.finish_run()
        end = time.monotonic() + max(0.0, float(wait_s))
        before: tuple[int, int | None] | None = None
        after: tuple[int, int | None] | None = None
        while True:
            with self._lock:
                before = self._before
                after = self._after_run or self._after_thinking
            if before is not None and after is not None:
                b_used, _ = before
                a_used, _ = after
                if a_used != b_used:
                    break
                # 已有 after 但 Δ=0：主动再拉（覆盖计费延迟）
                if time.monotonic() >= end:
                    break
                refreshed = self._refetch_after_pair()
                if refreshed is not None:
                    with self._lock:
                        self._after_run = refreshed
                        after = refreshed
                    b_used, _ = before
                    a_used, _ = refreshed
                    if a_used != b_used:
                        break
                time.sleep(0.45)
                continue
            if time.monotonic() >= end:
                break
            time.sleep(0.15)
        if before is None or after is None:
            return ""
        with self._lock:
            before_account_id = self._account_id
            started_at = self._started_at or None
        run_id = (os.environ.get("WEB_AGENT_RUN_ID") or "").strip()
        if run_id:
            try:
                from web_run_store import get_run_store

                meta = get_run_store().get_run(run_id)
                run_started = float(getattr(meta, "started_at", 0.0) or 0.0) if meta else 0.0
                if run_started > 0:
                    started_at = run_started
            except Exception as exc:  # noqa: BLE001
                logger.debug("读取 run started_at 失败 run=%s: %s", run_id, exc)
        if account_switched_during_run(
            before_account_id=before_account_id,
            started_at=started_at,
        ):
            return ""
        b_used, b_lim = before
        a_used, a_lim = after
        limit = a_lim if a_lim is not None else b_lim
        if a_used <= b_used:
            return ""
        return format_run_footer(b_used, a_used, limit)

    def _refetch_after_pair(self) -> tuple[int, int | None] | None:
        with self._lock:
            aid = self._account_id
        if not aid:
            try:
                aid = self._resolve_account()
            except Exception as exc:  # noqa: BLE001
                logger.debug("用量 after 重拉解析账号失败: %s", exc)
                return None
            if not aid:
                return None
            with self._lock:
                self._account_id = aid
        pair = _fetch_pair(aid)
        if pair is None:
            return None
        used, limit = pair
        lim = int(limit) if limit and limit > 0 else None
        return (used, lim)

    def before_used(self) -> int | None:
        with self._lock:
            if self._before is None:
                return None
            return int(self._before[0])

    def thinking_lines(self) -> str:
        with self._lock:
            before = self._before
            after = self._after_thinking
        lines: list[str] = []
        if before is not None:
            used, limit = before
            lines.append(format_before_line(used, limit))
        if before is not None and after is not None:
            b_used, _ = before
            a_used, a_lim = after
            _, b_lim = before
            limit = a_lim if a_lim is not None else b_lim
            after_line = format_after_line(b_used, a_used, limit)
            if after_line:
                lines.append(after_line)
        return "\n".join(lines)

    def _resolve_account(self) -> str:
        from cursor_usage_threshold_notify import resolve_bridge_usage_account

        aid, _, _ = resolve_bridge_usage_account()
        return aid

    def _notify(self) -> None:
        try:
            self._on_update()
        except Exception as exc:  # noqa: BLE001
            logger.debug("用量快照 on_update 异常: %s", exc)

    def _load_before(self) -> None:
        used_for_persist: int | None = None
        try:
            aid = self._resolve_account()
            if not aid:
                return
            pair = _fetch_pair(aid)
            if pair is None:
                return
            used, limit = pair
            lim = int(limit) if limit and limit > 0 else None
            with self._lock:
                self._account_id = aid
                self._before = (used, lim)
            used_for_persist = int(used)
        finally:
            self._notify()
        run_id = (os.environ.get("WEB_AGENT_RUN_ID") or "").strip()
        account_id = ""
        with self._lock:
            account_id = self._account_id
        if run_id and used_for_persist is not None:
            persist_run_usage_before(run_id, used_for_persist, account_id=account_id)

    def _load_after_thinking(self) -> None:
        with self._lock:
            if self._after_thinking is not None:
                return
            aid = self._account_id
        if not aid:
            return
        pair = _fetch_pair(aid)
        if pair is None:
            return
        used, limit = pair
        lim = int(limit) if limit and limit > 0 else None
        with self._lock:
            self._after_thinking = (used, lim)
        self._notify()

    def _load_after_run(self) -> None:
        import time

        time.sleep(1.2)
        with self._lock:
            aid = self._account_id
        if not aid:
            return
        pair = _fetch_pair(aid)
        if pair is None:
            return
        used, limit = pair
        lim = int(limit) if limit and limit > 0 else None
        with self._lock:
            self._after_run = (used, lim)
        self._notify()


def maybe_create_usage_tracker(*, on_update: Callable[[], None] | None = None) -> RunIncludedUsageTracker | None:
    if _disabled():
        return None
    return RunIncludedUsageTracker(on_update=on_update)


def inject_usage_into_thinking(thinking: str, usage_lines: str) -> str:
    body = (thinking or "").strip()
    extra = (usage_lines or "").strip()
    if not extra:
        return body
    if not body:
        return extra
    if extra in body:
        return body
    return f"{extra}\n\n{body}"


def inject_usage_into_web_markdown(markdown: str, usage_lines: str) -> str:
    extra = (usage_lines or "").strip()
    if not extra or not markdown:
        return markdown
    needle = "### 思考中\n\n"
    if needle in markdown:
        return markdown.replace(needle, f"{needle}{extra}\n\n", 1)
    return markdown


def inject_usage_into_dingtalk_markdown(markdown: str, usage_lines: str) -> str:
    extra = (usage_lines or "").strip()
    if not extra or not markdown:
        return markdown
    needle = "🤔 **思考中**\n\n"
    if needle in markdown:
        quoted = "\n".join(f"> {line}" for line in extra.splitlines())
        return markdown.replace(needle, f"{needle}{quoted}\n\n", 1)
    return markdown


def inject_usage_into_card_compact_markdown(markdown: str, usage_lines: str, *, line_break: str) -> str:
    """钉钉流式卡片（单行紧凑）在正文前插入用量行。"""
    extra = (usage_lines or "").strip()
    if not extra:
        return markdown or ""
    usage_block = line_break.join(line for line in extra.splitlines() if line.strip())
    if not usage_block:
        return markdown or ""
    body = (markdown or "").strip()
    if not body:
        return usage_block
    if usage_block in body:
        return body
    return f"{usage_block}{line_break}{body}"


def inject_usage_into_process_summary(process_md: str, usage_lines: str) -> str:
    """详细模式终稿「思考过程」附录顶部插入 Included 行。"""
    extra = (usage_lines or "").strip()
    if not extra:
        return process_md or ""
    if not (process_md or "").strip():
        return f"### 用量\n\n{extra}"
    needle = "### 思考过程\n\n"
    if needle in process_md and extra not in process_md:
        return process_md.replace(needle, f"{needle}{extra}\n\n", 1)
    if extra in process_md:
        return process_md
    return f"### 用量\n\n{extra}\n\n{process_md}"