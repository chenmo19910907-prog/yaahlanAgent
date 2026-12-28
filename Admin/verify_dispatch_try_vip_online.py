#!/usr/bin/env python3
"""VIP体验卡-后台下发：线上请求应对齐 yaahlan-admin.wemomo.com。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ADMIN_DIR = Path(__file__).resolve().parent
if str(ADMIN_DIR) not in sys.path:
    sys.path.insert(0, str(ADMIN_DIR))

from admin.cli import _resolve_dispatch_try_vip_request, build_parser  # noqa: E402
from admin import client as admin_client  # noqa: E402


class DispatchTryVipOnlineTests(unittest.TestCase):
    def test_online_request_matches_prod_capture(self) -> None:
        parser = build_parser()
        args = parser.parse_args(
            [
                "--线上环境",
                "--dispatch-try-vip",
                "--vip-try-user-id",
                "100465989",
                "--vip-try-level",
                "1",
                "--vip-try-day-num",
                "1",
            ]
        )
        url, body = _resolve_dispatch_try_vip_request(args)
        self.assertEqual(url, "https://yaahlan-admin.wemomo.com/backend/user/vip/dispatchTryVip")
        self.assertEqual(body, {"level": "1", "dayNum": "1", "userId": "100465989"})

    def test_online_headers_use_yaahlan_fun_origin(self) -> None:
        src = Path(admin_client.__file__).read_text(encoding="utf-8")
        self.assertIn('default_origin="https://www.yaahlan.fun"', src)
        self.assertIn('default_referer="https://www.yaahlan.fun/"', src)
        self.assertIn('sso_env="ADMIN_ONLINE_SSO_TOKEN"', src)
        self.assertIn('jwt_env="ADMIN_ONLINE_YAAHLAN_JWT"', src)


if __name__ == "__main__":
    unittest.main()
