#!/usr/bin/env python3
"""Yaahlan staging JWT 须走 Admin session/auth，不能再用 lego-test 旧签发。"""

from __future__ import annotations

import unittest
from pathlib import Path
import sys

ADMIN_DIR = Path(__file__).resolve().parent
if str(ADMIN_DIR) not in sys.path:
    sys.path.insert(0, str(ADMIN_DIR))

from admin.aegis_sso import TOKEN_EXCHANGE_URLS  # noqa: E402


class YaahlanSessionAuthTests(unittest.TestCase):
    def test_staging_exchange_uses_admin_session_auth(self) -> None:
        url = TOKEN_EXCHANGE_URLS["yaahlan_staging"]
        self.assertEqual(url, "https://yaahlan-admin-alpha.wemomo.com/admin/session/auth")
        self.assertNotIn("lego-test.wemomo.com", url)

    def test_online_exchange_uses_admin_session_auth(self) -> None:
        url = TOKEN_EXCHANGE_URLS["yaahlan_online"]
        self.assertEqual(url, "https://yaahlan-admin.wemomo.com/admin/session/auth")
        self.assertNotIn("lego.wemomo.com", url)


if __name__ == "__main__":
    unittest.main()
