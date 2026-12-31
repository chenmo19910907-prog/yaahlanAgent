#!/usr/bin/env python3
"""账号管理：列表无删除按钮；编辑态在保存右侧显示删除。"""

from __future__ import annotations

import sys
from pathlib import Path

WEB_AGENT_DIR = Path(__file__).resolve().parent


def main() -> int:
    js = (WEB_AGENT_DIR / "chat-app.js").read_text(encoding="utf-8")
    html = (WEB_AGENT_DIR / "chat.html").read_text(encoding="utf-8") + "\n" + (WEB_AGENT_DIR / "chat.css").read_text(encoding="utf-8")
    fragment = (WEB_AGENT_DIR / "chat-overlays.fragment.html").read_text(encoding="utf-8")

    required_js = [
        "clearBtn.hidden = !editing;",
        "clearBtn.textContent = '删除';",
        'id="btn-usage-clear"',
        "void clearUsageCredentials();",
    ]
    forbidden_js = [
        "usage-account-list-del",
        "清除绑定",
        "clearBtn.hidden = editing;",
    ]
    required_html = [
        'id="btn-usage-save">保存并查询</button>',
        'class="usage-setup-btn danger" id="btn-usage-clear" hidden>删除</button>',
        ".usage-setup-btn.danger",
        ".usage-setup-btn[hidden]",
    ]
    forbidden_html = [
        "usage-account-list-del",
        "清除绑定",
    ]

    missing_js = [token for token in required_js if token not in js and token not in html]
    leftover_js = [token for token in forbidden_js if token in js]
    missing_html = [token for token in required_html if token not in html]
    leftover_html = [token for token in forbidden_html if token in html]
    missing_fragment = [
        token
        for token in (
            'id="btn-usage-save">保存并查询</button>',
            'class="usage-setup-btn danger" id="btn-usage-clear" hidden>删除</button>',
        )
        if token not in fragment
    ]
    leftover_fragment = [token for token in forbidden_html if token in fragment]

    # 保存按钮后紧跟删除按钮，保证编辑态删除出现在保存右侧。
    save_then_delete = (
        '<button type="button" class="usage-setup-btn primary" id="btn-usage-save">保存并查询</button>\n'
        '              <button type="button" class="usage-setup-btn danger" id="btn-usage-clear" hidden>删除</button>'
    )
    order_ok = save_then_delete in html and save_then_delete in fragment

    if (
        missing_js
        or leftover_js
        or missing_html
        or leftover_html
        or missing_fragment
        or leftover_fragment
        or not order_ok
    ):
        for token in missing_js:
            print(f"FAIL: chat-app.js / chat.html 缺少 {token}")
        for token in leftover_js:
            print(f"FAIL: chat-app.js 仍包含 {token}")
        for token in missing_html:
            print(f"FAIL: chat.html 缺少 {token}")
        for token in leftover_html:
            print(f"FAIL: chat.html 仍包含 {token}")
        for token in missing_fragment:
            print(f"FAIL: chat-overlays.fragment.html 缺少 {token}")
        for token in leftover_fragment:
            print(f"FAIL: chat-overlays.fragment.html 仍包含 {token}")
        if not order_ok:
            print("FAIL: 保存并查询 右侧未紧跟删除按钮")
        return 1
    print("[PASS] verify_usage_account_delete_ui")
    return 0


if __name__ == "__main__":
    sys.exit(main())
