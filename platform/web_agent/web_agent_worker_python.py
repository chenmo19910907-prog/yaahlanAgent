"""解析 Web Agent worker / 服务子进程 Python（须同时具备 cursor_sdk 与 requests）。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

WEB_AGENT_DIR = Path(__file__).resolve().parent
PLATFORM_DIR = WEB_AGENT_DIR.parent
REPO_ROOT = PLATFORM_DIR.parent
GATEWAY_DIR = PLATFORM_DIR / "dingtalk_gateway"

_WORKER_IMPORT_PROBE = "import cursor_sdk, requests"

_CACHED_EXECUTABLE: str | None = None


def worker_python_candidates() -> tuple[Path, ...]:
    return (
        GATEWAY_DIR / ".venv" / "bin" / "python3",
        REPO_ROOT / ".venv" / "bin" / "python3",
    )


def python_can_run_worker(python: Path) -> bool:
    try:
        proc = subprocess.run(
            [str(python), "-c", _WORKER_IMPORT_PROBE],
            capture_output=True,
            timeout=8,
            check=False,
        )
        return proc.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def resolve_worker_python_executable(*, use_cache: bool = True) -> str:
    """优先 dingtalk_gateway/.venv（完整依赖），再仓库 .venv。"""
    global _CACHED_EXECUTABLE
    if use_cache and _CACHED_EXECUTABLE:
        return _CACHED_EXECUTABLE

    fallback: str | None = None
    for path in worker_python_candidates():
        if not path.is_file() or not os.access(path, os.X_OK):
            continue
        resolved = str(path)
        if python_can_run_worker(path):
            _CACHED_EXECUTABLE = resolved
            return resolved
        fallback = fallback or resolved
    chosen = fallback or sys.executable
    _CACHED_EXECUTABLE = chosen
    return chosen


def invalidate_worker_python_cache() -> None:
    global _CACHED_EXECUTABLE
    _CACHED_EXECUTABLE = None


def prepend_gateway_site_packages() -> None:
    """系统 Python 起的 worker 也须能 import requests（钉钉私聊）。"""
    try:
        import requests  # noqa: F401
    except ModuleNotFoundError:
        pass
    else:
        return
    venv_lib = GATEWAY_DIR / ".venv" / "lib"
    if not venv_lib.is_dir():
        return
    for site in sorted(venv_lib.glob("python*/site-packages"), reverse=True):
        entry = str(site)
        if entry not in sys.path:
            sys.path.insert(0, entry)