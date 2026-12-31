#!/usr/bin/env python3
"""回归：刷新或切回会话后须重连进度流并恢复「思考中」。"""

from __future__ import annotations

from pathlib import Path

WEB_AGENT_DIR = Path(__file__).resolve().parent
CHAT_APP_JS = WEB_AGENT_DIR / "chat-app.js"
CHAT_HTML = WEB_AGENT_DIR / "chat.html"
SERVER_PY = WEB_AGENT_DIR / "server.py"


def main() -> int:
    js = CHAT_APP_JS.read_text(encoding="utf-8")
    html = CHAT_HTML.read_text(encoding="utf-8")
    server = SERVER_PY.read_text(encoding="utf-8")
    required_js = [
        "function restoreStreamingUiIfNeeded(sessionId)",
        "restoreStreamingUiIfNeeded(sessionId);",
        "304 只说明快照未变；本地未挂上流或界面未进入思考中时必须重拉并重连。",
        "cache: 'no-store'",
        "/active-run`, { cache: 'no-store' }",
    ]
    required_server = [
        "def _revive_released_running_run(",
        "恢复被误释放的进行中任务",
        "宽限期内不因瞬时探测失败释放",
        'active_run_cache = "no-store"',
    ]
    missing = [token for token in required_js if token not in js]
    missing += [token for token in required_server if token not in server]
    if "chat-app.js?v=20261230b" not in html:
        missing.append("chat.html cache buster 20261230b")

    reconnect_idx = js.find("async function tryReconnectActiveRun")
    reconnect = js[reconnect_idx:reconnect_idx + 4500] if reconnect_idx >= 0 else ""
    if "if (es && es.readyState !== EventSource.CLOSED) return;" in reconnect:
        missing.append("tryReconnect 不得在 EventSource 仍打开时直接 return、不恢复思考中")
    if "if (data.__notModified) {\n          if (data.__etag) activeRunEtags.set(sid, data.__etag);\n          return;" in reconnect:
        missing.append("tryReconnect 不得在 304 时无条件放弃重连")

    if missing or reconnect_idx < 0:
        for token in missing:
            print(f"FAIL: 缺少 {token}")
        if reconnect_idx < 0:
            print("FAIL: 找不到 tryReconnectActiveRun")
        return 1
    print("[PASS] verify_web_thinking_reconnect")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
