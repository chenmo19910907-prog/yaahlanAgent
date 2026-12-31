#!/usr/bin/env python3
"""思考完成后未在最新消息时，回到底部按钮闪烁；查看最新后解除。"""

from __future__ import annotations

from pathlib import Path

WEB_AGENT_DIR = Path(__file__).resolve().parent
CHAT_APP_JS = WEB_AGENT_DIR / "chat-app.js"
CHAT_HTML = WEB_AGENT_DIR / "chat.html"


def main() -> int:
    js = CHAT_APP_JS.read_text(encoding="utf-8")
    html = CHAT_HTML.read_text(encoding="utf-8") + "\n" + (WEB_AGENT_DIR / "chat.css").read_text(encoding="utf-8")
    required_js = [
        "let scrollToBottomUnreadBlink = false;",
        "function markScrollToBottomUnreadBlink()",
        "if (messagesPinnedToBottom) scrollToBottomUnreadBlink = false;",
        "btn.classList.toggle('is-blink', show && scrollToBottomUnreadBlink);",
        "思考完成后若不在最新消息，回到底部按钮闪烁提醒",
        "if (switchedSession) scrollToBottomUnreadBlink = false;",
        "const awayFromLatestOnFinish = sessionId === currentSessionId && !messagesPinnedToBottom;",
    ]
    required_html = [
        "@keyframes scroll-to-bottom-blink",
        ".scroll-to-bottom-btn.is-blink",
        "chat-app.js?v=20261230b",
    ]
    missing = [token for token in required_js if token not in js]
    missing += [token for token in required_html if token not in html]

    update_idx = js.find("function updateScrollToBottomBtn")
    update_block = js[update_idx:update_idx + 900] if update_idx >= 0 else ""
    # 消息区临时重绘导致按钮隐藏时，不得因 hidden 清掉闪烁标记。
    if "if (messagesPinnedToBottom || !show)" in update_block:
        missing.append("updateScrollToBottomBtn 勿因按钮暂隐清闪烁")

    finish_idx = js.find("function finishRun(")
    finish_block = js[finish_idx:finish_idx + 1600] if finish_idx >= 0 else ""
    if finish_block.count("if (awayFromLatestOnFinish) markScrollToBottomUnreadBlink();") < 2:
        missing.append("finishRun 未在结束与 loadMessages 后调用 markScrollToBottomUnreadBlink")

    if missing or update_idx < 0 or finish_idx < 0:
        for token in missing:
            print(f"FAIL: 缺少 {token}")
        if update_idx < 0:
            print("FAIL: 找不到 updateScrollToBottomBtn")
        if finish_idx < 0:
            print("FAIL: 找不到 finishRun")
        return 1

    print("[PASS] verify_web_scroll_bottom_blink")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
