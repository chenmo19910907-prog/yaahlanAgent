#!/usr/bin/env python3
"""验收钉钉网关默认 Agent 模型配置。"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

GATEWAY_DIR = Path(__file__).resolve().parent
if str(GATEWAY_DIR) not in sys.path:
    sys.path.insert(0, str(GATEWAY_DIR))

import agent_model_config as mod  # noqa: E402


class AgentModelConfigTests(unittest.TestCase):
    def test_default_is_auto(self) -> None:
        mod.dingtalk_default_agent_model.cache_clear()
        self.assertEqual(mod.dingtalk_default_agent_model(), "auto")


def main() -> int:
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(AgentModelConfigTests)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    return 0 if result.wasSuccessful() else 1


if __name__ == "__main__":
    raise SystemExit(main())