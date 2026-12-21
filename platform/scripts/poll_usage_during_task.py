#!/usr/bin/env python3
"""任务期间轮询 Cursor Dashboard Included-request，标注哪一阶段出现增量。

用法：
  # 另开终端跑 Agent / Web 提问；本脚本只监视（ stdin 输入标签后回车打点，空行=quit）
  python3 platform/scripts/poll_usage_during_task.py watch --interval 5

  # 内置极简 1+1：分段打点（含可选 Dashboard 只读对照）；须 gateway venv（见 main 自动重入）
  python3 platform/scripts/poll_usage_during_task.py test-1plus1 --interval 5

读 Dashboard 本身不扣 Included；Δ 反映 Cursor 侧计费入库延迟（通常数秒～十余秒）。
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import sys
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
GATEWAY_DIR = ROOT / "platform" / "dingtalk_gateway"
WEB_AGENT_DIR = ROOT / "platform" / "web_agent"
for d in (GATEWAY_DIR, WEB_AGENT_DIR):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

from cursor_usage import fetch_dashboard_included_request_usage_pair  # noqa: E402
from cursor_usage_threshold_notify import resolve_bridge_usage_account  # noqa: E402
from env_loader import load_env_local  # noqa: E402

PROMPT_1PLUS1 = (
    "【用量探针】不要调用任何工具、不要读文件。\n"
    "计算 1+1，只回复一个阿拉伯数字，不要其它字符。"
)
SETTLE_AFTER_AGENT_S = 20.0


def _ts() -> str:
    return datetime.now(timezone.utc).astimezone().strftime("%H:%M:%S")


def _snapshot(account_id: str) -> tuple[int | None, int | None]:
    pair = fetch_dashboard_included_request_usage_pair(account_id=account_id)
    if pair is None:
        return None, None
    used, limit = pair
    lim = int(limit) if limit and limit > 0 else None
    return int(used), lim


@dataclass
class PollRow:
    mono: float
    wall: str
    used: int | None
    delta_prev: int | None
    delta_base: int | None
    marker: str
    note: str = ""


@dataclass
class UsagePoller:
    account_id: str
    interval_s: float
    _stop: threading.Event = field(default_factory=threading.Event)
    _thread: threading.Thread | None = None
    _lock: threading.Lock = field(default_factory=threading.Lock)
    _baseline: int | None = None
    _last_used: int | None = None
    _last_marker: str = "（启动）"
    _rows: list[PollRow] = field(default_factory=list)
    _marker_mono: float = field(default_factory=time.monotonic)

    def mark(self, label: str, *, note: str = "") -> None:
        with self._lock:
            self._last_marker = label.strip() or label
            self._marker_mono = time.monotonic()
        self._poll_once(marker=label, note=note or "user-mark")

    def start(self) -> None:
        used, _ = _snapshot(self.account_id)
        if used is None:
            raise RuntimeError("无法读取 Included（检查用量库 Session Token / 账号绑定）")
        with self._lock:
            self._baseline = used
            self._last_used = used
        self._poll_once(marker="baseline", note="poller-start")
        self._thread = threading.Thread(target=self._loop, daemon=True, name="usage-poll")
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=self.interval_s * 3)

    def rows(self) -> list[PollRow]:
        with self._lock:
            return list(self._rows)

    def _poll_once(self, *, marker: str, note: str = "") -> PollRow | None:
        used, _ = _snapshot(self.account_id)
        now = time.monotonic()
        with self._lock:
            base = self._baseline
            prev = self._last_used
            d_prev = (used - prev) if used is not None and prev is not None else None
            d_base = (used - base) if used is not None and base is not None else None
            if used is not None:
                self._last_used = used
            row = PollRow(
                mono=now,
                wall=_ts(),
                used=used,
                delta_prev=d_prev,
                delta_base=d_base,
                marker=marker,
                note=note,
            )
            self._rows.append(row)
            last_m = self._last_marker
        if used is None:
            print(f"[{_ts()}] poll FAIL marker={marker!r}", flush=True)
            return row
        bump = ""
        if d_prev is not None and d_prev > 0:
            since = now - self._marker_mono
            bump = f"  ★ Δ+{d_prev}（自标签 {last_m!r} 约 {since:.1f}s）"
        print(
            f"[{_ts()}] used={used}  Δpoll={d_prev if d_prev is not None else '?'}  "
            f"Δtask={d_base if d_base is not None else '?'}  tag={marker!r}{bump}",
            flush=True,
        )
        return row

    def _loop(self) -> None:
        while not self._stop.wait(self.interval_s):
            with self._lock:
                tag = self._last_marker
            self._poll_once(marker=tag, note="interval")


def _print_summary(rows: list[PollRow], *, title: str) -> None:
    bumps = [r for r in rows if r.delta_prev is not None and r.delta_prev > 0]
    print(f"\n=== {title} ===")
    print(f"采样 {len(rows)} 次，观测到 {len(bumps)} 次 poll 间增量")
    if bumps:
        print("| 时刻 | +Δ | used | 当时标签 | 说明 |")
        print("|------|-----|------|----------|------|")
        for r in bumps:
            print(
                f"| {r.wall} | +{r.delta_prev} | {r.used} | {r.marker} | {r.note} |"
            )
    first = rows[0].used if rows else None
    last = rows[-1].used if rows else None
    if first is not None and last is not None:
        print(f"任务总 Δ（首尾快照）: {last - first}（{first}→{last}）")


def _stdin_marker_loop(poller: UsagePoller) -> None:
    print("打点：输入标签后回车；空行结束监视。", flush=True)
    for line in sys.stdin:
        if poller._stop.is_set():
            break
        text = line.strip()
        if not text:
            poller._stop.set()
            break
        poller.mark(text)


def cmd_watch(args: argparse.Namespace) -> int:
    load_env_local()
    account_id, label, email = resolve_bridge_usage_account()
    print(f"账号: {label} ({email or '—'}) id={account_id}")
    print(f"间隔 {args.interval}s；在 Web/IDE 执行你的任务，本进程只轮询。\n")

    poller = UsagePoller(account_id=account_id, interval_s=args.interval)
    poller.start()

    def _sig(_signum: int, _frame: Any) -> None:
        poller._stop.set()

    signal.signal(signal.SIGINT, _sig)
    if sys.stdin.isatty():
        threading.Thread(target=_stdin_marker_loop, args=(poller,), daemon=True).start()
    else:
        threading.Thread(target=_stdin_marker_loop, args=(poller,), daemon=True).start()

    while not poller._stop.wait(0.3):
        pass
    poller.stop()
    poller.mark("watch-end", note="stop")
    rows = poller.rows()
    _print_summary(rows, title="watch 汇总")
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps([r.__dict__ for r in rows], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"已写入 {args.json_out}")
    return 0


def cmd_test_1plus1(args: argparse.Namespace) -> int:
    from bridge_manager import init_sdk_bridge  # noqa: E402
    from cursor_runner import run_agent_prompt  # noqa: E402

    load_env_local()
    init_sdk_bridge(str(ROOT))
    account_id, label, email = resolve_bridge_usage_account()
    print(f"=== test-1plus1（间隔 {args.interval}s）===")
    print(f"账号: {label} ({email or '—'}) id={account_id}\n")

    poller = UsagePoller(account_id=account_id, interval_s=args.interval)
    poller.start()

    if args.control_fetch:
        poller.mark("control-fetch-1", note="仅 Dashboard 读")
        _snapshot(account_id)
        time.sleep(2)
        poller.mark("control-fetch-2", note="仅 Dashboard 读")
        _snapshot(account_id)
        time.sleep(2)
        poller.mark("control-fetch-3", note="仅 Dashboard 读")
        _snapshot(account_id)
        time.sleep(3)

    poller.mark("agent-before", note="即将 run_agent_prompt")
    phase_seen: set[str] = set()

    def on_phase(phase: str) -> None:
        key = (phase or "").strip()
        if not key or key in phase_seen:
            return
        phase_seen.add(key)
        poller.mark(f"phase:{key}", note="on_phase")

    def on_terminal(chunk: str) -> None:
        if chunk and "terminal" not in phase_seen:
            phase_seen.add("terminal")
            poller.mark("phase:first-terminal", note="on_terminal")

    t0 = time.monotonic()
    poller.mark("agent-run-start", note="SDK 调用开始")
    reply = ""
    err: Exception | None = None
    try:
        reply = run_agent_prompt(
            PROMPT_1PLUS1,
            enable_mcp=False,
            use_gateway_rules=False,
            timeout_s=120,
            stream=True,
            show_thinking=True,
            web_stream=True,
            on_phase=on_phase,
            on_terminal=on_terminal,
            on_render=lambda _md, _proc=None: None,
        )
    except Exception as exc:  # noqa: BLE001
        err = exc
    elapsed = time.monotonic() - t0
    poller.mark("agent-run-end", note=f"SDK 返回 elapsed={elapsed:.1f}s")

    if err:
        print(f"Agent 错误: {err}")
    else:
        print(f"Agent 回复: {(reply or '')[:80]!r}")

    print(f"等待 Dashboard 入库 {SETTLE_AFTER_AGENT_S:.0f}s …", flush=True)
    deadline = time.monotonic() + SETTLE_AFTER_AGENT_S
    while time.monotonic() < deadline:
        time.sleep(min(2.0, deadline - time.monotonic()))

    poller.mark("settle-end", note="post-agent settle")
    poller.stop()
    rows = poller.rows()
    _print_summary(rows, title="test-1plus1 汇总")
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps([r.__dict__ for r in rows], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        print(f"已写入 {args.json_out}")
    return 0 if err is None else 2


def main() -> int:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--interval", type=float, default=5.0, help="轮询间隔秒，默认 5")
    common.add_argument("--json-out", default="", help="采样明细 JSON 路径")

    parser = argparse.ArgumentParser(description="任务期间轮询 Cursor Included-request")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_watch = sub.add_parser("watch", parents=[common], help="监视模式（另开终端跑任务）")
    p_watch.set_defaults(func=cmd_watch)

    p_test = sub.add_parser(
        "test-1plus1",
        parents=[common],
        help="内置 1+1 探针（会真实消耗 Included）",
    )
    p_test.add_argument(
        "--control-fetch",
        action="store_true",
        help="Agent 前先连读 3 次 Dashboard 作对照",
    )
    p_test.set_defaults(func=cmd_test_1plus1)

    args = parser.parse_args()
    return int(args.func(args))


def _reexec_in_gateway_venv_if_needed(argv: list[str]) -> None:
    """test-1plus1 依赖 cursor_sdk，用 dingtalk_gateway/.venv 解释器重入。"""
    if "test-1plus1" not in argv:
        return
    try:
        import cursor_sdk  # noqa: F401
    except ModuleNotFoundError:
        venv_py = GATEWAY_DIR / ".venv" / "bin" / "python3"
        if venv_py.is_file():
            os.execv(str(venv_py), [str(venv_py), *argv])


if __name__ == "__main__":
    _reexec_in_gateway_venv_if_needed(sys.argv)
    raise SystemExit(main())