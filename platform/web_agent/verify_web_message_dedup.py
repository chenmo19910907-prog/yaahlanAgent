#!/usr/bin/env python3
"""Web Agent 消息去重：落盘 assistant 后勿重复挂载 streaming shell；同文连发勿误并轮次。"""

from __future__ import annotations

import sys
from pathlib import Path

WEB_AGENT_DIR = Path(__file__).resolve().parent
CHAT_APP_JS = WEB_AGENT_DIR / "chat-app.js"


def main() -> int:
    src = CHAT_APP_JS.read_text(encoding="utf-8")
    required = [
        "function messagesHaveAssistantSinceLastUser(msgs)",
        "function shouldAppendStreamingShell(sessionId, msgs)",
        "function findOrphanStreamingShell(sessionId)",
        "function findFinalizedTailShell(sessionId)",
        "function resolveTailMergeShell(sessionId)",
        "function tailAssistantBubbleCount(sessionId)",
        "function assistantContentAlreadyInDom(content)",
        "function mergeAssistantIntoShell(sessionId, shellEl, assistantMsg)",
        "const tailAssistants = msgsToAppend.filter(",
        "shouldAppendStreamingShell(sessionId, msgs)",
        "messagesHaveAssistantSinceLastUser(msgs)",
        "messagesHaveAssistantSinceLastUser(cachedMsgs)",
        "resolveTailMergeShell(sessionId)",
        "assistantContentAlreadyInDom(lastAssistant.content)",
        "run.shellEl = null",
        "function messagesDomMatchesSession(sessionId)",
        "messagesDomMatchesSession(sessionId)",
        "clearMessagesDomRendered()",
        "function pendingUserMatchesServerTail(pendingUser, serverMsgs)",
        "pendingUserMatchesServerTail(pendingUser, list)",
        "list[list.length - 1] = mergeUserMessageAuthorFields(list[list.length - 1], enrichedPending)",
        "function appendAssistantMessageToSessionCache(sessionId, assistantMsg)",
        "function insertAssistantForUserTurnInCache(sessionId, assistantMsg, userHint)",
        "function findAssistantShellForUserContent(userText)",
        "showInterruptedReply(sessionId, String(cancelResult?.text || '').trim(), {",
        "function interruptReplyHasUsageFooter(text)",
        "runToken: cancelRunToken",
        "function filterMessagesAlreadyInDom(msgs)",
        "filterMessagesAlreadyInDom(msgsToAppend)",
        "appendAssistantMessageToSessionCache(sessionId,",
        "const cachedForSync = sessionMessagesCache.get(sessionId)",
        "countLoadedMessageElements(container) !== list.length",
        "function refreshSessionMessagesCacheFromServer(sessionId)",
        "refreshSessionMessagesCacheFromServer(sessionId)",
        "!sessionCacheAwaitingAssistantReply(sessionId)",
        "sessionCacheAwaitingAssistantReply(sessionId)",
        "isStreamingShellFinalized(run.shellEl)",
        "activeAfterFinalize.shellEl = null",
        "function insertAssistantBubbleForUserTurn(userHint, assistantMsg)",
        "insertAssistantBubbleForUserTurn(opts.userHint",
        # 同文连发：尾部对齐 / 勿回落更早同文 user
        "const last = list[list.length - 1];",
        "if (last?.role !== 'user') return false;",
        "尾部仍在等待回复的 user",
        "只对齐 incoming 尾部同文 user",
        "lastUserAwaiting && lastUserText === text",
        "仅看「最后一条 user 之后」的 assistant",
    ]
    missing = [token for token in required if token not in src]
    if missing:
        for token in missing:
            print(f"FAIL: chat-app.js 缺少 {token}")
        return 1
    print("[PASS] verify_web_message_dedup")
    return 0


if __name__ == "__main__":
    sys.exit(main())
