#!/usr/bin/env python3
"""歌唱比赛 MSE 全量配置 → 钉钉参数配置说明表（Agent 导出目录）。"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

GATEWAY_DIR = Path(__file__).resolve().parent
REPO_ROOT = GATEWAY_DIR.parents[1]
_EXCEL_VENV = (
    REPO_ROOT / ".cursor/skills/testcase-to-excel/mcp_dingtalk_excel/venv/bin/python3.13"
)

if (
    __name__ == "__main__"
    and _EXCEL_VENV.is_file()
    and Path(sys.executable).resolve() != _EXCEL_VENV.resolve()
):
    os.execv(str(_EXCEL_VENV), [str(_EXCEL_VENV), str(Path(__file__).resolve()), *sys.argv[1:]])

if str(GATEWAY_DIR) not in sys.path:
    sys.path.insert(0, str(GATEWAY_DIR))

from alidocs_excel_export import (  # noqa: E402
    ALIDOCS_NODE,
    _create_workbook,
    _excel_env,
    _get_token_and_operator,
    _resolve_workspace_id,
)
from export_delivery import load_export_config  # noqa: E402
from family_pk_tab_to_workbook import _ensure_sheet, _write_sheet_replace  # noqa: E402
from mse_sync_to_workbook import _node_id, _sheet_cell  # noqa: E402
from repo_paths import mse_execute_path  # noqa: E402

import httpx  # noqa: E402

BJ = ZoneInfo("Asia/Shanghai")

MSE_ITEMS: list[tuple[str, str, str]] = [
    ("activityConfig.SingContest", "momo.bpm.biz.gameplatform.overseas-voga-mts-vas", "SingContest"),
    ("activityConfig.singContestRuleConfig", "momo.bpm.biz.gameplatform.overseas-voga-mts-vas", "规则页"),
    ("activityConfig.singContestPrizeConfig", "momo.bpm.biz.gameplatform.overseas-voga-mts-vas", "发奖抽奖"),
    ("shiftTime.sing-contest", "momo.bpm.biz.gameplatform.overseas-voga-mts-vas", "时间偏移"),
    ("singingContestMockConfig", "momo.bpm.biz.gameplatform.overseas-voga-mts-room", "Mock"),
]

STAGE_LABELS: dict[str, str] = {
    "preheat": "预热",
    "sign": "报名",
    "sea": "海选",
    "advance80to40": "晋级80→40",
    "advance40to10": "晋级40→10",
    "rebirth70to6": "复活70→6",
    "semi16to6": "半决赛16→6",
    "final6to3": "决赛6→3",
}

STAGE_FIELD_LABELS: dict[str, str] = {
    "stage": "赛段枚举（preheat / sign / sea / advance80to40 等）",
    "startTime": "本段开始时间（Unix 毫秒）",
    "endTime": "本段结束时间（Unix 毫秒）；无则留空",
    "advanceCount": "本段截止后晋级/保留人数；0 表示不配置晋级人数（如预热、报名）",
    "audioReuploadDeadline": "报名赛段：音频重传截止时间（Unix 毫秒）",
    "prizeBagId": "本段发奖/展示用礼包 ID（prize bag）",
}

SING_PARAM_LABELS: dict[str, str] = {
    "dataVersion": "配置版本",
    "startTime": "活动开始时间（展示用）",
    "endTime": "活动结束时间（展示用）",
    "giftIds": "活动礼物 ID（投票统计）",
    "allowSelfVote": "是否允许给自己投票",
    "freeLotteryId": "免费抽奖 lotteryId",
    "paidLotteryId": "付费抽奖 lotteryId",
    "riskLotteryId": "风控抽奖 lotteryId",
}

SHIFT_LABELS: dict[str, str] = {
    "whiteUsers": "时间偏移白名单 userId",
    "shiftTime": "相对 fixedTimeSec 偏移秒数",
    "fixedTimeSec": "固定基准时间（Unix 秒）",
    "expireTimeSec": "偏移能力过期时间（Unix 秒）",
}

MOCK_LABELS: dict[str, str] = {
    "enable": "Mock 总开关",
    "stage": "模拟当前赛段 stage 枚举",
    "hideVotes": "是否隐藏票数展示",
}


def _fmt_ms(ts: Any) -> str:
    if ts in (None, "", 0):
        return ""
    try:
        ms = int(ts)
    except (TypeError, ValueError):
        return str(ts)
    if ms > 10_000_000_000:
        ms = ms // 1000
    dt = datetime.fromtimestamp(ms, tz=timezone.utc).astimezone(BJ)
    return f"{dt:%Y-%m-%d %H:%M:%S} 北京时间"


def _fmt_unix(ts: Any) -> str:
    if ts in (None, ""):
        return ""
    try:
        sec = int(ts)
    except (TypeError, ValueError):
        return str(ts)
    dt = datetime.fromtimestamp(sec, tz=timezone.utc).astimezone(BJ)
    return f"{sec}（{dt:%Y-%m-%d %H:%M:%S} 北京）"


def _string_rows(rows: list[list[Any]]) -> list[list[str]]:
    cols = max((len(r) for r in rows), default=1)
    out: list[list[str]] = []
    for row in rows:
        padded = list(row) + [""] * (cols - len(row))
        out.append([_sheet_cell(c) for c in padded])
    return out


def _meta_header(meta: dict[str, Any], *, cluster: str, env: str, region: str) -> list[list[Any]]:
    return [
        ["歌唱比赛 · MSE 参数配置说明（预上线 stage）", "", "", ""],
        ["分类", "参数键", "参数值", "说明"],
        [
            "MSE",
            "configKey",
            meta.get("configKey", ""),
            "Application 命名空间配置键",
        ],
        ["MSE", "appKey", meta.get("appKey", ""), "所属服务"],
        [
            "MSE",
            "环境",
            f"cluster={cluster} env={env} region={region}",
            "预上线",
        ],
        ["MSE", "状态", meta.get("status", ""), meta.get("modified", "") or ""],
    ]


def _fetch_one(
    *,
    config_key: str,
    app_key: str,
    cluster: str,
    env: str,
    region: str,
) -> tuple[dict[str, Any], dict[str, Any]]:
    cmd = [
        "python3",
        str(mse_execute_path()),
        "--namespace",
        "Application",
        "--config-key",
        config_key,
        "--app-key",
        app_key,
        "--cluster",
        cluster,
        "--env",
        env,
        "--region",
        region,
        "--output",
        "json",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, cwd=str(REPO_ROOT))
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "MSE 读取失败").strip())
    data = json.loads(proc.stdout)
    if not isinstance(data, list) or not data:
        raise RuntimeError(f"未找到配置 Application/{config_key}")
    item = data[0]
    raw = item.get("configValue")
    if isinstance(raw, str):
        parsed = json.loads(raw)
    elif isinstance(raw, (dict, list)):
        parsed = raw
    else:
        raise RuntimeError("configValue 为空")
    meta = {
        "configKey": item.get("configKey") or config_key,
        "appKey": item.get("appKey") or app_key,
        "modified": item.get("modified"),
        "status": item.get("status"),
    }
    if isinstance(parsed, dict):
        return parsed, meta
    return {"_root": parsed}, meta


def build_sing_contest_rows(
    cfg: dict[str, Any], meta: dict[str, Any], *, cluster: str, env: str, region: str
) -> list[list[Any]]:
    rows = _meta_header(meta, cluster=cluster, env=env, region=region)
    for key, label in SING_PARAM_LABELS.items():
        if key not in cfg:
            continue
        rows.append(["基础", key, cfg.get(key), label])
    prize = cfg.get("prizeConfig")
    if isinstance(prize, dict):
        for k, v in prize.items():
            rows.append(["发奖元数据", f"prizeConfig.{k}", v, ""])
    rows.append(["", "", "", ""])
    rows.append(["赛段字段", "参数键", "参数值（示例）", "说明"])
    for key, label in STAGE_FIELD_LABELS.items():
        rows.append(["赛段字段", key, "", label])
    rows.append(["", "", "", ""])
    rows.append(["赛段实例", "stage", "开始时间", "advanceCount（晋级人数）", "说明"])
    for st in cfg.get("stages") or []:
        if not isinstance(st, dict):
            continue
        code = str(st.get("stage") or "")
        label = STAGE_LABELS.get(code, code)
        start = _fmt_ms(st.get("startTime"))
        end = _fmt_ms(st.get("endTime")) if st.get("endTime") else ""
        audio_dl = _fmt_ms(st.get("audioReuploadDeadline"))
        advance = st.get("advanceCount")
        bag = st.get("prizeBagId")
        note_parts = []
        if advance not in (None, "", 0):
            note_parts.append(f"晋级人数={advance}")
        if bag:
            note_parts.append(f"prizeBagId={bag}")
        if audio_dl:
            note_parts.append(f"音频重传截止={audio_dl}")
        if end:
            note_parts.append(f"结束={end}")
        rows.append(["赛段实例", f"{code}（{label}）", start, advance, "；".join(note_parts)])
    rows.append([])
    rows.append(["configValue JSON", json.dumps(cfg, ensure_ascii=False, indent=2)])
    return rows


def build_rule_rows(
    cfg: dict[str, Any], meta: dict[str, Any], *, cluster: str, env: str, region: str
) -> list[list[Any]]:
    rows = _meta_header(meta, cluster=cluster, env=env, region=region)
    sections = cfg.get("_root")
    if not isinstance(sections, list):
        sections = cfg if isinstance(cfg, list) else []
    for si, section in enumerate(sections):
        if not isinstance(section, dict):
            continue
        rows.append(["区块", f"section[{si}]", "titleIcon", section.get("titleIcon")])
        for ii, img in enumerate(section.get("images") or []):
            if not isinstance(img, dict):
                continue
            name = img.get("name")
            badge = img.get("badge")
            zh_name = name.get("zh") if isinstance(name, dict) else name
            zh_badge = badge.get("zh") if isinstance(badge, dict) else badge
            rows.append(
                [
                    f"奖品图[{si}]",
                    f"images[{ii}]",
                    img.get("icon"),
                    f"名称(zh)={zh_name}；角标(zh)={zh_badge}",
                ]
            )
    rows.append([])
    payload = sections if sections else cfg
    rows.append(["configValue JSON", json.dumps(payload, ensure_ascii=False, indent=2)])
    return rows


def build_prize_rows(
    cfg: dict[str, Any], meta: dict[str, Any], *, cluster: str, env: str, region: str
) -> list[list[Any]]:
    rows = _meta_header(meta, cluster=cluster, env=env, region=region)
    for key in ("source", "desc"):
        if key in cfg:
            rows.append(["基础", key, cfg.get(key), ""])
    for block, label in (
        ("prizePackageConfig", "礼包发奖 signKey/category/source"),
        ("prizeDiamondConfig", "钻石发奖 activityId/taskId/signKey"),
    ):
        sub = cfg.get(block)
        if isinstance(sub, dict):
            for k, v in sub.items():
                rows.append([label, f"{block}.{k}", v, ""])
    rows.append([])
    rows.append(["configValue JSON", json.dumps(cfg, ensure_ascii=False, indent=2)])
    return rows


def build_shift_rows(
    cfg: dict[str, Any], meta: dict[str, Any], *, cluster: str, env: str, region: str
) -> list[list[Any]]:
    rows = _meta_header(meta, cluster=cluster, env=env, region=region)
    for key, label in SHIFT_LABELS.items():
        if key not in cfg:
            continue
        val = cfg.get(key)
        if key in ("fixedTimeSec", "expireTimeSec"):
            val = _fmt_unix(val)
        rows.append(["时间偏移", key, val, label])
    rows.append([])
    rows.append(["configValue JSON", json.dumps(cfg, ensure_ascii=False, indent=2)])
    return rows


def build_mock_rows(
    cfg: dict[str, Any], meta: dict[str, Any], *, cluster: str, env: str, region: str
) -> list[list[Any]]:
    rows = _meta_header(meta, cluster=cluster, env=env, region=region)
    for key, label in MOCK_LABELS.items():
        if key in cfg:
            code = str(cfg.get(key))
            note = label
            if key == "stage":
                note = f"{label}（{STAGE_LABELS.get(code, '')}）"
            rows.append(["Mock", key, cfg.get(key), note])
    contestants = cfg.get("contestants")
    if isinstance(contestants, dict):
        rows.append(["", "", "", ""])
        rows.append(["选手 Mock", "userId", "roomId / votes / 状态", "说明"])
        for uid, item in contestants.items():
            if not isinstance(item, dict):
                continue
            flags = []
            if item.get("eliminated"):
                flags.append("已淘汰")
            if item.get("disqualified"):
                flags.append("已取消资格")
            votes = item.get("votes")
            val = f"roomId={item.get('roomId')}"
            if votes is not None:
                val += f" votes={votes}"
            if flags:
                val += " " + ",".join(flags)
            rows.append(["选手", uid, val, "contestants"])
    rows.append([])
    rows.append(["configValue JSON", json.dumps(cfg, ensure_ascii=False, indent=2)])
    return rows


BUILDERS = {
    "activityConfig.SingContest": build_sing_contest_rows,
    "activityConfig.singContestRuleConfig": build_rule_rows,
    "activityConfig.singContestPrizeConfig": build_prize_rows,
    "shiftTime.sing-contest": build_shift_rows,
    "singingContestMockConfig": build_mock_rows,
}


async def _write_all_sheets(
    workbook_id: str,
    sheets: list[tuple[str, list[list[Any]]]],
) -> None:
    env = _excel_env()
    token, operator = await _get_token_and_operator(env)
    async with httpx.AsyncClient(timeout=120) as client:
        for sheet_name, rows in sheets:
            await _ensure_sheet(
                token=token,
                operator=operator,
                workbook_id=workbook_id,
                sheet_name=sheet_name,
                client=client,
            )
            await _write_sheet_replace(
                token=token,
                operator=operator,
                workbook_id=workbook_id,
                sheet_name=sheet_name,
                rows=_string_rows(rows),
            )


async def update_workbook_async(workbook_url_or_id: str, sheets: list[tuple[str, list[list[Any]]]]) -> str:
    workbook_id = _node_id(workbook_url_or_id)
    await _write_all_sheets(workbook_id, sheets)
    return ALIDOCS_NODE.format(node_id=workbook_id)


def export_sing_contest_workbook(
    *,
    cluster: str = "stage",
    env: str = "alpha",
    region: str = "alpha",
    workbook_name: str | None = None,
    parent_node_id: str | None = None,
    workbook_url: str | None = None,
) -> dict[str, Any]:
    sheets_data: list[tuple[str, list[list[Any]]]] = []
    metas: list[dict[str, Any]] = []
    for config_key, app_key, short in MSE_ITEMS:
        cfg, meta = _fetch_one(
            config_key=config_key,
            app_key=app_key,
            cluster=cluster,
            env=env,
            region=region,
        )
        builder = BUILDERS[config_key]
        rows = builder(cfg, meta, cluster=cluster, env=env, region=region)
        sheets_data.append((short, rows))
        metas.append(meta)

    title = workbook_name or "歌唱比赛·MSE参数配置说明（预上线stage）"
    export_cfg = load_export_config()
    parent = (parent_node_id or export_cfg.node_id).strip()

    if workbook_url and workbook_url.strip():
        url = asyncio.run(update_workbook_async(workbook_url.strip(), sheets_data))
        return {
            "workbookUrl": url,
            "title": title,
            "mode": "update",
            "sheetCount": len(sheets_data),
            "configKeys": [m[0] for m in MSE_ITEMS],
        }

    async def _run() -> str:
        env_ex = _excel_env()
        token, operator = await _get_token_and_operator(env_ex)
        workspace_id = _resolve_workspace_id(parent)
        workbook_id = await _create_workbook(
            token=token,
            operator=operator,
            workspace_id=workspace_id,
            parent_node_id=parent,
            name=title,
        )
        await _write_all_sheets(workbook_id, sheets_data)
        return ALIDOCS_NODE.format(node_id=workbook_id)

    url = asyncio.run(_run())
    return {
        "workbookUrl": url,
        "title": title,
        "mode": "create",
        "sheetCount": len(sheets_data),
        "configKeys": [m[0] for m in MSE_ITEMS],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="歌唱比赛 MSE 全量配置 → 钉钉参数说明表")
    parser.add_argument("--cluster", default="stage")
    parser.add_argument("--env", default="alpha")
    parser.add_argument("--region", default="alpha")
    parser.add_argument("--workbook-name")
    parser.add_argument("--parent-node-id", help="默认 Agent 导出目录")
    parser.add_argument("--workbook-url", help="更新已有表格（node URL 或 id）")
    args = parser.parse_args()
    out = export_sing_contest_workbook(
        cluster=args.cluster.strip(),
        env=args.env.strip(),
        region=args.region.strip(),
        workbook_name=args.workbook_name,
        parent_node_id=args.parent_node_id,
        workbook_url=args.workbook_url,
    )
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:  # noqa: BLE001 — CLI
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        raise SystemExit(1)