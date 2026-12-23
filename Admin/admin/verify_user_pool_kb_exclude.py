"""Unit tests for 133111111 KB account-pool exclusion."""

from __future__ import annotations

import unittest

from admin.user_pool_kb_exclude import (
    is_kb_excluded_phone,
    is_kb_excluded_phone_sort,
    is_kb_excluded_profile_record,
)


class UserPoolKbExcludeTests(unittest.TestCase):
    def test_excluded_segment_phones(self) -> None:
        self.assertTrue(is_kb_excluded_phone("13311111111"))
        self.assertTrue(is_kb_excluded_phone("+86 13311111199"))
        self.assertTrue(is_kb_excluded_phone_sort(13311111116))

    def test_non_excluded_phones(self) -> None:
        self.assertFalse(is_kb_excluded_phone("13311111211"))
        self.assertFalse(is_kb_excluded_phone("13800138000"))
        self.assertFalse(is_kb_excluded_profile_record({"userId": "1", "phone": "13800138000"}))


if __name__ == "__main__":
    unittest.main()