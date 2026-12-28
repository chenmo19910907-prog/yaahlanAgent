"""歌唱大赛 signupSubmit 前自动解除活动风控（黑名单移除 + 白名单加白）。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REASON_DEFAULT = "歌唱大赛报名测试"


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _risk_execute_path() -> Path:
    return _repo_root() / "Risk" / "risk_execute.py"


def _run_risk_scenario(user_id: str, flag: str, *, reason: str) -> bool:
    proc = subprocess.run(
        [
            sys.executable,
            str(_risk_execute_path()),
            flag,
            "--user-id",
            user_id,
            "--reason",
            reason,
        ],
        cwd=str(_repo_root()),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    return proc.returncode == 0


def release_activity_risk_before_signup(
    user_id: str,
    *,
    reason: str = REASON_DEFAULT,
) -> tuple[bool, bool]:
    """返回 (black_release_ok, account_release_ok)；现由一次 --release-activity-risk 完成两步。"""
    uid = str(user_id).strip()
    if not uid:
        return False, False
    released_ok = _run_risk_scenario(uid, "--release-activity-risk", reason=reason)
    return released_ok, released_ok