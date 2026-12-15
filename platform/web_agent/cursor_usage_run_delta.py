"""Agent 单次运行：结束时展示桥接账号 Included 消耗（Dashboard 只读，不占 Included 额度）。"""

from __future__ import annotations

import logging
import os
import threading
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
    sign = f"+{delta}" if delta >= 0 else str(delta)
    after_s = _format_count(after_used, limit)
    return f"Included-request（思考后）：{after_s}（{sign}）"


def format_run_footer(before_used: int, after_used: int, limit: int | None) -> str:
    del limit  # 尾注仅展示次数区间，不展示配额上限
    delta = after_used - before_used
    return f"\n\n本次思考消耗 {delta} 次（{before_used}→{after_used}）"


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

    def start(self) -> None:
        if _disabled():
            return
        with self._lock:
            if self._started:
                return
            self._started = True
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

    def footer_for_answer(self, *, wait_s: float = 8.0) -> str:
        """阻塞至多 wait_s 等待运行结束快照，用于拼入最终回复。"""
        self.finish_run()
        deadline = threading.Event()
        if wait_s > 0:

            def _wait() -> None:
                import time

                end = time.monotonic() + wait_s
                while time.monotonic() < end:
                    with self._lock:
                        if self._after_run is not None or self._before is None:
                            break
                    time.sleep(0.15)
                deadline.set()

            threading.Thread(target=_wait, daemon=True).start()
            deadline.wait(timeout=wait_s + 0.5)
        with self._lock:
            before = self._before
            after = self._after_run or self._after_thinking
        if before is None or after is None:
            return ""
        b_used, b_lim = before
        a_used, a_lim = after
        limit = a_lim if a_lim is not None else b_lim
        if a_used == b_used:
            return ""
        return format_run_footer(b_used, a_used, limit)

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
            lines.append(format_after_line(b_used, a_used, limit))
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
        finally:
            self._notify()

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