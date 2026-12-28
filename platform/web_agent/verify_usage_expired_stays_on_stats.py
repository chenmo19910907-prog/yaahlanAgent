#!/usr/bin/env python3
"""Cookie 过期时用量弹窗应留在 Cursor 用量页，不自动切到账号管理。"""

from __future__ import annotations

import sys
from pathlib import Path

WEB_AGENT_DIR = Path(__file__).resolve().parent


def _fn_body(src: str, name: str) -> str:
    needle = f"function {name}("
    start = src.find(needle)
    if start < 0:
        return ""
    brace = src.find("{", start)
    if brace < 0:
        return ""
    depth = 0
    for idx in range(brace, len(src)):
        ch = src[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return src[brace : idx + 1]
    return ""


def main() -> int:
    js = (WEB_AGENT_DIR / "chat-app.js").read_text(encoding="utf-8")
    apply_body = _fn_body(js, "applyUsageStatsResponse")
    auth_body = _fn_body(js, "applyUsageStatsAuthIssue")
    if not apply_body:
        print("FAIL: 缺少 applyUsageStatsResponse")
        return 1
    if not auth_body:
        print("FAIL: 缺少 applyUsageStatsAuthIssue")
        return 1

    required = [
        "applyUsageStatsAuthIssue(data);",
        "applyUsageStatsPanelModeUnlessManagingAccounts();",
        "Cursor 会话已过期，请重新绑定",
    ]
    forbidden_apply = [
        "setUsagePanelMode('setup')",
        "usageSetupAllowBack = false",
    ]
    missing = [token for token in required if token not in js]
    leftover = [token for token in forbidden_apply if token in apply_body]
    if "applyUsageStatsAuthIssue(data);" not in apply_body:
        leftover.append("applyUsageStatsResponse 未调用 applyUsageStatsAuthIssue")
    if leftover or missing:
        for token in missing:
            print(f"FAIL: chat-app.js 缺少 {token}")
        for token in leftover:
            print(f"FAIL: 过期仍切账号管理: {token}")
        return 1
    print("[PASS] verify_usage_expired_stays_on_stats")
    return 0


if __name__ == "__main__":
    sys.exit(main())
