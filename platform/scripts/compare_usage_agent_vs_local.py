#!/usr/bin/env python3
"""对比同一思考任务：Agent 流式（show_thinking） vs 本地精简 Send（无流式展示）的 Included 增量。"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GATEWAY_DIR = ROOT / "platform" / "dingtalk_gateway"
WEB_AGENT_DIR = ROOT / "platform" / "web_agent"
for d in (GATEWAY_DIR, WEB_AGENT_DIR):
    if str(d) not in sys.path:
        sys.path.insert(0, str(d))

from bridge_manager import init_sdk_bridge  # noqa: E402
from cursor_runner import run_agent_prompt  # noqa: E402
from cursor_usage import fetch_dashboard_included_request_usage_pair  # noqa: E402
from cursor_usage_threshold_notify import resolve_bridge_usage_account  # noqa: E402
from env_loader import load_env_local  # noqa: E402

PROMPT = (
    "【用量对比】请先在心里判断再回答，不要调用工具。\n"
    "问题：17 是否为质数？只回复 yes 或 no，不要其它内容。"
)
SETTLE_S = 12.0
GAP_S = 10.0


def _snapshot(account_id: str) -> tuple[int | None, int | None]:
    pair = fetch_dashboard_included_request_usage_pair(account_id=account_id)
    if pair is None:
        return None, None
    used, limit = pair
    return int(used), int(limit) if limit and limit > 0 else None


def _run(
    label: str,
    *,
    stream: bool,
    show_thinking: bool,
) -> tuple[str, float, Exception | None]:
    t0 = time.monotonic()
    exc: Exception | None = None
    text = ""
    try:
        kwargs: dict = {
            "enable_mcp": False,
            "use_gateway_rules": False,
            "timeout_s": 180,
            "stream": stream,
            "show_thinking": show_thinking,
        }
        if stream:

            def _noop_render(md: str, proc=None) -> None:  # noqa: ARG001
                return None

            kwargs["on_render"] = _noop_render
            kwargs["web_stream"] = True
        text = run_agent_prompt(PROMPT, **kwargs)
    except Exception as e:  # noqa: BLE001
        exc = e
    return (text or "")[:300], time.monotonic() - t0, exc


def main() -> int:
    load_env_local()
    init_sdk_bridge(str(ROOT))
    account_id, acc_label, email = resolve_bridge_usage_account()
    print("=== Included 用量对比（同一 prompt）===")
    print(f"账号: {acc_label} ({email or '—'}) id={account_id}")

    used0, limit = _snapshot(account_id)
    if used0 is None:
        print("[FAIL] 无法读取 Dashboard Included（检查用量库 Session Token / 邮箱绑定）")
        return 1
    print(f"基线 Included-request: {used0}/{limit or '?'}\n")

    # 1) Web Agent 典型：流式 + 思考展示 + usage tracker 路径
    before_a, _ = _snapshot(account_id)
    reply_a, elapsed_a, err_a = _run(
        "agent-stream",
        stream=True,
        show_thinking=True,
    )
    time.sleep(SETTLE_S)
    after_a, _ = _snapshot(account_id)
    delta_a = (after_a - before_a) if after_a is not None and before_a is not None else None

    print("--- 模式 A：Agent 流式（stream + show_thinking，含用量 tracker）---")
    print(f"  思考前快照: {before_a}")
    print(f"  思考后快照: {after_a}（Δ={delta_a}）")
    print(f"  耗时: {elapsed_a:.1f}s")
    print(f"  回复: {reply_a!r}")
    if err_a:
        print(f"  错误: {err_a}")

    time.sleep(GAP_S)

    # 2) 本地精简：单次 wait，不消费流式思考 UI
    before_b, _ = _snapshot(account_id)
    reply_b, elapsed_b, err_b = _run(
        "local-minimal",
        stream=False,
        show_thinking=False,
    )
    time.sleep(SETTLE_S)
    after_b, _ = _snapshot(account_id)
    delta_b = (after_b - before_b) if after_b is not None and before_b is not None else None

    print("\n--- 模式 B：本地精简（stream=False，无思考区/用量 tracker）---")
    print(f"  执行前快照: {before_b}")
    print(f"  执行后快照: {after_b}（Δ={delta_b}）")
    print(f"  耗时: {elapsed_b:.1f}s")
    print(f"  回复: {reply_b!r}")
    if err_b:
        print(f"  错误: {err_b}")

    print("\n=== 小结 ===")
    print(f"  模式 A Included Δ: {delta_a}")
    print(f"  模式 B Included Δ: {delta_b}")
    if delta_a is not None and delta_b is not None:
        diff = delta_a - delta_b
        print(f"  A 比 B 多: {diff:+d} 次（Dashboard 聚合可能有延迟，仅供参考）")
    print(
        "\n说明：Δ 为 Cursor Dashboard Included-request 前后差值；"
        "读 Dashboard 本身不扣费。若两次 Δ 相同，通常表示两种调用计费轮次一致。"
    )
    return 0 if not err_a and not err_b else 2


if __name__ == "__main__":
    raise SystemExit(main())