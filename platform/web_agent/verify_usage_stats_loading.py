#!/usr/bin/env python3
"""Cursor 用量：数据加载中时，请求数 / Token 应展示加载中，而不是 0。"""

from __future__ import annotations

import sys
from pathlib import Path

WEB_AGENT_DIR = Path(__file__).resolve().parent


def main() -> int:
    js = (WEB_AGENT_DIR / "chat-app.js").read_text(encoding="utf-8")
    html = (WEB_AGENT_DIR / "chat.html").read_text(encoding="utf-8") + "\n" + (WEB_AGENT_DIR / "chat.css").read_text(encoding="utf-8")
    fragment = (WEB_AGENT_DIR / "chat-overlays.fragment.html").read_text(encoding="utf-8")

    required_js = [
        "function setUsageStatValue(el, text, { loading = false } = {})",
        "setUsageStatValue(document.getElementById('usage-requests'), '加载中', { loading: true });",
        "setUsageStatValue(document.getElementById('usage-tokens'), '加载中', { loading: true });",
        "setUsageStatValue(requestsEl, formatUsageNumber(data.requests));",
        "setUsageStatValue(tokensEl, formatUsageNumber(data.tokens));",
        "setUsageStatValue(requestsEl, '—');",
        "setUsageStatValue(tokensEl, '—');",
    ]
    forbidden_js = [
        "requestsEl.textContent = formatUsageNumber(0);",
        "tokensEl.textContent = formatUsageNumber(0);",
    ]
    required_html = [
        ".usage-stat-value.is-loading",
        'id="usage-requests" aria-live="polite"',
        'id="usage-tokens" aria-live="polite"',
    ]
    required_fragment = [
        'id="usage-requests" aria-live="polite"',
        'id="usage-tokens" aria-live="polite"',
    ]

    missing = [token for token in required_js if token not in js]
    leftover = [token for token in forbidden_js if token in js]
    missing_html = [token for token in required_html if token not in html]
    missing_fragment = [token for token in required_fragment if token not in fragment]
    if missing or leftover or missing_html or missing_fragment:
        for token in missing:
            print(f"FAIL: chat-app.js 缺少 {token}")
        for token in leftover:
            print(f"FAIL: chat-app.js 仍使用占位 0: {token}")
        for token in missing_html:
            print(f"FAIL: chat.html 缺少 {token}")
        for token in missing_fragment:
            print(f"FAIL: chat-overlays.fragment.html 缺少 {token}")
        return 1
    print("[PASS] verify_usage_stats_loading")
    return 0


if __name__ == "__main__":
    sys.exit(main())
