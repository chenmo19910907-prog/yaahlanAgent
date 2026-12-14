"""歌唱大赛 signupSubmit 前自动解除活动风控（black 移除 + 账号 white 加白）。"""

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
    """返回 (black_release_ok, account_release_ok)。"""
    uid = str(user_id).strip()
    if not uid:
        return False, False
    black_ok = _run_risk_scenario(uid, "--release-activity-risk", reason=reason)
    account_ok = _run_risk_scenario(uid, "--release-activity-account-risk", reason=reason)
    return black_ok, account_ok