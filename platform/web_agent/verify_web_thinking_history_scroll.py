#!/usr/bin/env python3
"""思考中浏览历史：304 轮询不得重绘消息区，且不得把已加载历史裁成最新一页。"""

from __future__ import annotations

from pathlib import Path

WEB_AGENT_DIR = Path(__file__).resolve().parent
CHAT_APP_JS = WEB_AGENT_DIR / "chat-app.js"
CHAT_HTML = WEB_AGENT_DIR / "chat.html"


def main() -> int:
    js = CHAT_APP_JS.read_text(encoding="utf-8")
    html = CHAT_HTML.read_text(encoding="utf-8")

    required = [
        "304 表示进行中的 active-run 快照未变",
        "function rememberIncomingMessagesPreservingHistory(sessionId, incoming, pageMeta)",
        "rememberIncomingMessagesPreservingHistory(sid, msgs, pageMeta)",
        "const paintMsgs = rememberIncomingMessagesPreservingHistory(sessionId, msgs, pageMeta)",
        "思考中跟随底部时仍尊重用户上滑",
        'container.addEventListener(\'touchmove\'',
        "思考结束后本地 assistant 用客户端 timestamp",
        "对齐失败时仍保留已加载历史",
        "思考结束后只合并最新回复，禁止 force+repaint 把已加载历史裁成最新一页",
        "浏览历史时思考结束不得拽回最新一页",
    ]
    missing = [token for token in required if token not in js]
    if "chat-app.js?v=20261221g" not in html:
        missing.append("chat.html cache buster 20261221g")

    # 304 分支不得再 force/repaint 消息区。
    marker = "if (active.__notModified) {"
    idx = js.find(marker)
    block = js[idx:idx + 700] if idx >= 0 else ""
    forbidden_in_304 = [
        "loadMessages({ force: true, repaint: true })",
        "refreshSessionMessagesCacheFromServer(sid)",
        "finalizeStreamingShellFromServer(sid)",
    ]
    leftover = [token for token in forbidden_in_304 if token in block]

    # 思考中跟随滚动不得 force 重钉到底部。
    sched_idx = js.find("function scheduleScrollMessagesToBottom")
    sched = js[sched_idx:sched_idx + 900] if sched_idx >= 0 else ""
    if "streamPinned ? { ...options, force: true }" in sched:
        leftover.append("streamPinned force:true")

    if missing or leftover or idx < 0 or sched_idx < 0:
        for token in missing:
            print(f"FAIL: 缺少 {token}")
        for token in leftover:
            print(f"FAIL: 仍包含 {token}")
        if idx < 0:
            print("FAIL: 找不到 active.__notModified 分支")
        if sched_idx < 0:
            print("FAIL: 找不到 scheduleScrollMessagesToBottom")
        return 1

    print("[PASS] verify_web_thinking_history_scroll")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
