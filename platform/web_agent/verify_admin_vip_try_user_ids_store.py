#!/usr/bin/env python3
"""admin_vip_try_user_ids_store 单测。"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

WEB_AGENT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(WEB_AGENT_DIR))

from admin_vip_try_user_ids_store import (  # noqa: E402
    add_admin_vip_try_user_id,
    is_allowed_admin_vip_try_user_id,
    load_admin_vip_try_user_ids,
    load_admin_vip_try_user_options,
    normalize_user_id,
    save_admin_vip_try_user_ids,
)


class AdminVipTryUserIdsStoreTests(unittest.TestCase):
    def test_normalize_and_add(self) -> None:
        self.assertEqual(normalize_user_id(" 100486375 "), "100486375")
        self.assertIsNone(normalize_user_id("abc"))
        self.assertIsNone(normalize_user_id("123"))
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "ids.json"
            save_admin_vip_try_user_ids([], path=path)
            ids = add_admin_vip_try_user_id("100486375", path=path)
            self.assertEqual(ids, ["100486375"])
            ids = add_admin_vip_try_user_id("100486375", path=path)
            self.assertEqual(ids, ["100486375"])
            self.assertTrue(is_allowed_admin_vip_try_user_id("100486375", path=path))
            self.assertFalse(is_allowed_admin_vip_try_user_id("100465989", path=path))
            self.assertEqual(load_admin_vip_try_user_ids(path), ["100486375"])
            save_admin_vip_try_user_ids(
                ["107427060"],
                path=path,
                phones={"107427060": "966|13311111111"},
            )
            opts = load_admin_vip_try_user_options(path)
            self.assertEqual(opts[0]["value"], "107427060")
            self.assertEqual(opts[0]["label"], "107427060 (966|13311111111)")


if __name__ == "__main__":
    unittest.main()
