#!/usr/bin/env python3
"""静态资源 gzip / 版本缓存 / 本地 vendor 回归。"""

from __future__ import annotations

from pathlib import Path

from web_static import cache_control_for, maybe_gzip

WEB_AGENT_DIR = Path(__file__).resolve().parent


def test_versioned_assets_are_immutable() -> None:
    assert "immutable" in cache_control_for("/chat-app.js", "v=20261230b")
    assert "immutable" in cache_control_for("/chat.css", "v=20261230a")
    assert cache_control_for("/chat.html", "") .startswith("no-store")
    assert cache_control_for("/theme.js", "") == "no-cache"


def test_gzip_shrinks_js() -> None:
    raw = (WEB_AGENT_DIR / "chat-app.js").read_bytes()
    gz, encoding = maybe_gzip(raw, "gzip, deflate", ".js")
    assert encoding == "gzip"
    assert len(gz) < len(raw) * 0.5


def test_vendor_and_local_refs() -> None:
    html = (WEB_AGENT_DIR / "chat.html").read_text(encoding="utf-8")
    boot = (WEB_AGENT_DIR / "panel_scripts_boot.js").read_text(encoding="utf-8")
    login = (WEB_AGENT_DIR / "login.html").read_text(encoding="utf-8")
    app = (WEB_AGENT_DIR / "chat-app.js").read_text(encoding="utf-8")
    assert (WEB_AGENT_DIR / "vendor" / "marked.min.js").is_file()
    assert (WEB_AGENT_DIR / "vendor" / "dingtalk.open.js").is_file()
    assert "cdn.jsdelivr.net" not in html
    assert "cdn.jsdelivr.net" not in app
    assert "vendor/marked.min.js" in html
    assert "g.alicdn.com/dingding/dingtalk-jsapi" not in boot
    assert "g.alicdn.com/dingding/dingtalk-jsapi" not in login
    assert "vendor/dingtalk.open.js" in boot
    assert "vendor/dingtalk.open.js" in login
    assert "Promise.all" in boot
    assert "chat.css?v=" in html
    assert "chat-markdown.js?v=" in html


def main() -> int:
    tests = [
        test_versioned_assets_are_immutable,
        test_gzip_shrinks_js,
        test_vendor_and_local_refs,
    ]
    for fn in tests:
        fn()
        print(f"[OK] {fn.__name__}")
    print("[PASS] web_static")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
