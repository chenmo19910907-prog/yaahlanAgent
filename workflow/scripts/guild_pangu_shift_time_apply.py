#!/usr/bin/env python3
"""公会盘古：按业务场景改 MSE shiftTime 配置（预上线 stage）并可选发布。"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[2]
DEFAULT_SCENARIOS_PATH = REPO / "workflow/config/guild_pangu_shift_scenarios.json"
MSE = REPO / "MSE/mse_execute.py"


def _resolve_scenarios_path(raw: str | None) -> Path:
    text = str(raw or "").strip()
    if not text:
        return DEFAULT_SCENARIOS_PATH
    p = Path(text)
    if not p.is_absolute():
        p = REPO / p
    return p


def _load_scenarios(path: Path | None = None) -> dict[str, Any]:
    scenarios_path = path or DEFAULT_SCENARIOS_PATH
    with scenarios_path.open("r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise RuntimeError("guild_pangu_shift_scenarios.json 格式错误")
    return data


def _scenario_by_key(data: dict[str, Any], key: str) -> dict[str, Any]:
    for item in data.get("scenarios") or []:
        if isinstance(item, dict) and str(item.get("key") or "") == key:
            return item
    raise RuntimeError(f"未知场景 key={key!r}，见 workflow/config/guild_pangu_shift_scenarios.json")


def _run_mse(args: list[str]) -> None:
    cmd = [sys.executable, str(MSE), *args]
    proc = subprocess.run(cmd, cwd=str(REPO), text=True)
    if proc.returncode != 0:
        raise RuntimeError(f"mse_execute 失败（exit={proc.returncode}）")


def _optional_int(name: str, raw: str | None) -> int | None:
    if raw is None or str(raw).strip() == "":
        return None
    return int(str(raw).strip())


def _parse_white_users(raw: str | None) -> list[str] | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    parts = [p.strip() for p in text.replace("，", ",").split(",")]
    ids = [p for p in parts if p]
    return ids if ids else []


def main() -> int:
    parser = argparse.ArgumentParser(description="公会盘古 shiftTime 改参")
    parser.add_argument("--scenario", required=True, help="scenarios.json 中的 key")
    parser.add_argument(
        "--scenarios-file",
        dest="scenarios_file",
        default="",
        help="场景清单 JSON 路径（默认 workflow/config/guild_pangu_shift_scenarios.json）",
    )
    parser.add_argument("--fixed-time-sec", dest="fixed_time_sec", default="")
    parser.add_argument("--expire-time-sec", dest="expire_time_sec", default="")
    parser.add_argument("--shift-time", dest="shift_time", default="")
    parser.add_argument("--white-users", dest="white_users", default="")
    parser.add_argument("--enabled", default="", help="JSON 顶层 enabled（true/false）")
    parser.add_argument("--open-areas", dest="open_areas", default="", help="JSON 顶层 openAreas，逗号分隔")
    parser.add_argument("--config-value", dest="config_value", default="", help="标量 configValue（value_type=scalar 场景）")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--no-publish", action="store_true")
    args = parser.parse_args()

    scenarios_path = _resolve_scenarios_path(args.scenarios_file or None)
    catalog = _load_scenarios(scenarios_path)
    scenario = _scenario_by_key(catalog, args.scenario)
    if str(scenario.get("value_type") or "") == "scalar":
        config_key = str(scenario["config_key"])
        namespace = str(scenario["namespace"])
        env = catalog.get("env") or {}
        app_key = str(scenario.get("app_key") or env.get("app_key") or "").strip()
        cv = str(args.config_value or "").strip()
        if not cv:
            print("缺少 --config-value", file=sys.stderr)
            return 2
        mse_args = ["--namespace", namespace, "--config-key", config_key, "--config-value", cv]
        if app_key:
            mse_args.extend(["--app-key", app_key])
        if args.dry_run:
            mse_args.append("--dry-run")
        else:
            mse_args.append("--save")
            if not args.no_publish:
                mse_args.append("--publish")
        print(f"场景：{scenario.get('name')} → {namespace}/{config_key} = {cv}")
        _run_mse(mse_args)
        if not args.dry_run:
            share_args = [
                "--namespace",
                namespace,
                "--config-key",
                config_key,
                "--share-link-only",
            ]
            if app_key:
                share_args.extend(["--app-key", app_key])
            _run_mse(share_args)
        return 0

    if scenario.get("read_only"):
        config_key = str(scenario["config_key"])
        namespace = str(scenario["namespace"])
        _run_mse(["--namespace", namespace, "--config-key", config_key])
        _run_mse(
            [
                "--namespace",
                namespace,
                "--config-key",
                config_key,
                "--share-link-only",
            ]
        )
        return 0

    fields = list(scenario.get("fields") or ["fixedTimeSec", "expireTimeSec"])
    writable = list(scenario.get("only_edit_fields") or fields)
    required_fields = list(scenario.get("required_fields") or [])
    if not required_fields and "fixedTimeSec" in fields:
        required_fields = ["fixedTimeSec"]
    fixed = _optional_int("fixedTimeSec", args.fixed_time_sec or None)
    expire = _optional_int("expireTimeSec", args.expire_time_sec or None)
    shift = _optional_int("shiftTime", args.shift_time or None)
    white_users = _parse_white_users(args.white_users or None)

    if "fixedTimeSec" in required_fields and fixed is None:
        print("缺少 --fixed-time-sec", file=sys.stderr)
        return 2
    if "expireTimeSec" in required_fields and expire is None:
        if fixed is not None and "expireTimeSec" in fields:
            expire = fixed
        else:
            print("缺少 --expire-time-sec", file=sys.stderr)
            return 2
    elif expire is None and fixed is not None and "expireTimeSec" in fields:
        expire = fixed

    set_pairs: list[str] = []
    if fixed is not None and "fixedTimeSec" in writable:
        set_pairs.append(f"fixedTimeSec={fixed}")
    if expire is not None and "expireTimeSec" in writable:
        set_pairs.append(f"expireTimeSec={expire}")
    if shift is not None and "shiftTime" in writable:
        set_pairs.append(f"shiftTime={shift}")
    wl_mse_key = str(scenario.get("white_list_field") or "whiteUsers")
    field_set = set(str(f) for f in fields)
    if white_users is not None and len(white_users) > 0:
        if wl_mse_key in writable or wl_mse_key in field_set:
            set_pairs.append(f"{wl_mse_key}={json.dumps(white_users, ensure_ascii=False)}")
        elif "whiteUsers" in writable or "whiteUsers" in field_set:
            set_pairs.append(f"whiteUsers={json.dumps(white_users, ensure_ascii=False)}")
    open_areas = _parse_white_users(args.open_areas or None)
    if open_areas is not None and "openAreas" in writable:
        set_pairs.append(f"openAreas={json.dumps(open_areas, ensure_ascii=False)}")
    enabled_raw = str(args.enabled or "").strip()
    if enabled_raw and "enabled" in writable:
        low = enabled_raw.lower()
        if low in ("true", "1", "yes"):
            set_pairs.append("enabled=true")
        elif low in ("false", "0", "no"):
            set_pairs.append("enabled=false")
        else:
            print(f"无效的 --enabled={enabled_raw!r}，须 true/false", file=sys.stderr)
            return 2
    if not set_pairs:
        print("未指定任何可写字段", file=sys.stderr)
        return 2

    config_key = str(scenario["config_key"])
    namespace = str(scenario["namespace"])
    env = catalog.get("env") or {}
    app_key = str(scenario.get("app_key") or env.get("app_key") or "").strip()
    mse_args = ["--namespace", namespace, "--config-key", config_key]
    if app_key:
        mse_args.extend(["--app-key", app_key])
    for pair in set_pairs:
        mse_args.extend(["--set", pair])
    if args.dry_run:
        mse_args.append("--dry-run")
    else:
        mse_args.append("--save")
        if not args.no_publish:
            mse_args.append("--publish")

    print(f"场景：{scenario.get('name')} → {namespace}/{config_key}")
    _run_mse(mse_args)
    if not args.dry_run:
        share_args = [
            "--namespace",
            namespace,
            "--config-key",
            config_key,
            "--share-link-only",
        ]
        if app_key:
            share_args.extend(["--app-key", app_key])
        _run_mse(share_args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
