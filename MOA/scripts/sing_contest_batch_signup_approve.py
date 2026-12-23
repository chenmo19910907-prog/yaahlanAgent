#!/usr/bin/env python3
"""从账号池选取 N 个用户：歌唱大赛报名（signupSubmit）+ CMS 审核通过（approveContestant）。

报名经 moa_execute --sing-contest-signup-* 时会自动先解除活动风控（black + 账号 white）。
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from moa_script_paths import batch_progress_script, moa_execute_path, moa_template, repo_root, tmp_dir

_REPO = repo_root()
sys.path.insert(0, str(_REPO / "Admin"))
from admin.user_pool_kb_exclude import is_kb_excluded_profile_record  # noqa: E402

sys.path.insert(0, str(_REPO / "MOA"))
from moa.anniversary_egg import resolve_own_room_id  # noqa: E402

OUT_DEFAULT = tmp_dir() / "sing_contest_50_signup_approve_result.json"
OUT_SIGNUP_ONLY_DEFAULT = tmp_dir() / "sing_contest_50_signup_only_result.json"
SIGNUP_OK_ECS = {0, 200, "0", "200", 20210111, "20210111"}
APPLY_PENDING = 1
APPLY_SUCCESS = 2
DEFAULT_ROOM_ID = "80949067"


def _moa_output(proc: subprocess.CompletedProcess[str]) -> str:
    return ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()


def _parse_outer_json(text: str) -> dict[str, Any]:
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        raise ValueError(f"未解析到 JSON: {text[-400:]}")
    return json.loads(text[start : end + 1])


def _inner_business(outer: dict[str, Any]) -> dict[str, Any]:
    layer = outer.get("result")
    if not isinstance(layer, dict):
        raise ValueError("MOA 缺少 result")
    inner = layer.get("result")
    if not isinstance(inner, dict):
        raise ValueError("MOA 缺少 result.result")
    return inner


def run_moa_payload(payload: dict[str, Any], *, timeout: int = 90) -> dict[str, Any]:
    path = tmp_dir() / f"_sing_contest_moa_{int(time.time() * 1000)}.json"
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(moa_execute_path()), "--payload-file", str(path)],
        cwd=str(_REPO),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    text = _moa_output(proc)
    if proc.returncode != 0:
        raise RuntimeError(text[-600:] if text else f"moa exit={proc.returncode}")
    outer = _parse_outer_json(text)
    if outer.get("ec") not in (0, 200, "0", "200"):
        raise RuntimeError(f"MOA 外层失败: {text[-400:]}")
    return _inner_business(outer)


def load_list_template() -> dict[str, Any]:
    payload = json.loads(moa_template("歌唱大赛-报名用户列表.json").read_text(encoding="utf-8"))
    payload.pop("_registry", None)
    return payload


def fetch_contestant_index(*, page_size: int = 100) -> tuple[dict[str, dict[str, Any]], int | None]:
    payload = load_list_template()
    until_time: int | None = None
    by_user: dict[str, dict[str, Any]] = {}
    page = 1
    for _ in range(200):
        body = dict(payload["params"][0]["value"])
        body["page"] = page
        body["size"] = page_size
        if until_time is not None:
            body["untilTime"] = until_time
        payload["params"][0]["value"] = body
        inner = run_moa_payload(payload)
        ec = inner.get("ec")
        if ec not in (0, 200, "0", "200"):
            raise RuntimeError(f"listContestants 失败 ec={ec} em={inner.get('em')}")
        data = inner.get("data")
        if not isinstance(data, dict):
            break
        until_time = int(data.get("untilTime") or until_time or 0)
        rows = data.get("data")
        if not isinstance(rows, list):
            break
        for row in rows:
            if isinstance(row, dict) and row.get("userId") is not None:
                by_user[str(row["userId"])] = row
        if not data.get("hasNextPage"):
            break
        page += 1
    return by_user, until_time


def signup_user(user_id: str, room_id: str) -> tuple[bool, int | str | None]:
    proc = subprocess.run(
        [
            sys.executable,
            str(moa_execute_path()),
            "--payload-file",
            str(moa_template("歌唱大赛-报名提交.json")),
            "--sing-contest-signup-user-id",
            user_id,
            "--sing-contest-signup-room-id",
            room_id,
        ],
        cwd=str(_REPO),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    text = _moa_output(proc)
    if proc.returncode != 0:
        return False, text[-300:]
    outer = _parse_outer_json(text)
    inner = _inner_business(outer)
    ec = inner.get("ec")
    return ec in SIGNUP_OK_ECS, ec


def approve_user(user_id: str, record_id: int) -> tuple[bool, Any]:
    tpl = json.loads(moa_template("歌唱大赛-审核通过选手.json").read_text(encoding="utf-8"))
    tpl.pop("_registry", None)
    tpl["params"][0]["value"] = {"userId": str(user_id), "recordId": int(record_id)}
    inner = run_moa_payload(tpl)
    ec = inner.get("ec")
    return ec in (0, 200, "0", "200"), ec


def load_profiles() -> dict[str, dict[str, Any]]:
    path = _REPO / "testcase-kb" / "admin_user_pool_profiles.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    records = data.get("records") if isinstance(data, dict) else []
    out: dict[str, dict[str, Any]] = {}
    if isinstance(records, list):
        for rec in records:
            if isinstance(rec, dict) and rec.get("userId"):
                out[str(rec["userId"])] = rec
    return out


def load_candidate_user_ids() -> list[str]:
    path = _REPO / "testcase-kb" / "admin_user_pool_inactive.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    ids = data.get("userIds") if isinstance(data, dict) else []
    profiles = load_profiles()
    out: list[str] = []
    for uid in ids if isinstance(ids, list) else []:
        uid = str(uid).strip()
        if not uid:
            continue
        prof = profiles.get(uid, {"userId": uid})
        if is_kb_excluded_profile_record(prof):
            continue
        out.append(uid)
    return out


def report_progress(current: int, total: int, detail: str, *, label: str) -> None:
    script = batch_progress_script()
    if not script.is_file():
        return
    subprocess.run(
        [
            sys.executable,
            str(script),
            "--current",
            str(current),
            "--total",
            str(total),
            "--label",
            label,
            "--detail",
            detail,
        ],
        cwd=str(_REPO),
        check=False,
    )


def resume_completed(path: Path, *, signup_only: bool) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    results = data.get("results") if isinstance(data, dict) else []
    if not isinstance(results, list):
        return []
    if signup_only:
        ok_rows = [r for r in results if isinstance(r, dict) and r.get("signup_ok")]
    else:
        ok_rows = [r for r in results if isinstance(r, dict) and r.get("approve", {}).get("ok")]
    return ok_rows


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--target", type=int, default=50)
    parser.add_argument("--out", type=Path, default=OUT_DEFAULT)
    parser.add_argument("--max-scan", type=int, default=5000, help="最多扫描候选账号数")
    parser.add_argument(
        "--default-room-id",
        default=DEFAULT_ROOM_ID,
        help="无自有房间时报名使用的 roomId",
    )
    parser.add_argument(
        "--signup-only",
        action="store_true",
        help="仅报名 signupSubmit，不拉列表、不 CMS 审核",
    )
    args = parser.parse_args()
    if args.signup_only and args.out == OUT_DEFAULT:
        args.out = OUT_SIGNUP_ONLY_DEFAULT

    signup_only = bool(args.signup_only)
    prior_ok = resume_completed(args.out, signup_only=signup_only)
    completed_ids = {str(r["userId"]) for r in prior_ok}
    results: list[dict[str, Any]] = []
    if args.out.is_file():
        try:
            prev = json.loads(args.out.read_text(encoding="utf-8"))
            prev_results = prev.get("results")
            if isinstance(prev_results, list):
                results = prev_results
        except json.JSONDecodeError:
            pass

    candidates = load_candidate_user_ids()
    scanned = 0

    progress_label = "歌唱大赛报名" if signup_only else "歌唱大赛报名审核"

    def save_summary() -> None:
        signup_ok = len([r for r in results if r.get("signup_ok")])
        if signup_only:
            completed = signup_ok
            approve_ok = 0
        else:
            completed = len([r for r in results if r.get("approve", {}).get("ok")])
            approve_ok = completed
        summary = {
            "target": args.target,
            "completed": completed,
            "candidates_scanned": scanned,
            "signup_ok": signup_ok,
            "approve_ok": approve_ok,
            "approve_skipped": len(
                [r for r in results if r.get("approve", {}).get("ok") and r.get("approve", {}).get("skipped")]
            ),
            "fail_rows": len(
                [
                    r
                    for r in results
                    if r.get("err")
                    or (signup_only and not r.get("signup_ok"))
                    or (not signup_only and not r.get("approve", {}).get("ok"))
                ]
            ),
            "signup_only": signup_only,
        }
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(
            json.dumps({"summary": summary, "results": results}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    contestant_index: dict[str, dict[str, Any]] = {}
    if not signup_only:
        contestant_index, _until = fetch_contestant_index()

    for user_id in candidates:
        if len(completed_ids) >= args.target:
            break
        if scanned >= args.max_scan:
            break
        if user_id in completed_ids:
            continue
        scanned += 1
        row: dict[str, Any] = {"userId": user_id}
        prof = load_profiles().get(user_id)
        if prof:
            row["phone"] = prof.get("phone")

        room_id = ""
        room_defaulted = False
        try:
            room_id = resolve_own_room_id(user_id)
        except Exception:
            room_id = ""
        if not room_id:
            room_id = str(args.default_room_id).strip()
            room_defaulted = True
        if not room_id:
            row["err"] = "no_roomId"
            results.append(row)
            save_summary()
            continue

        row["roomId"] = room_id
        if room_defaulted:
            row["roomIdDefaulted"] = True
        signup_ok, signup_ec = signup_user(user_id, room_id)
        row["signup_ec"] = signup_ec
        row["signup_ok"] = bool(signup_ok)
        if not signup_ok:
            row["err"] = "signup_fail"
            results.append(row)
            save_summary()
            continue

        if signup_only:
            completed_ids.add(user_id)
            results.append(row)
            save_summary()
            report_progress(len(completed_ids), args.target, user_id, label=progress_label)
            time.sleep(0.15)
            continue

        time.sleep(0.3)
        contestant_index, _until = fetch_contestant_index()
        contestant = contestant_index.get(user_id)
        if not contestant:
            row["err"] = "not_in_list"
            results.append(row)
            save_summary()
            continue

        record_id = contestant.get("recordId")
        apply_status = contestant.get("applyStatus")
        row["recordId"] = record_id
        row["applyStatus"] = apply_status

        if apply_status == APPLY_SUCCESS:
            row["approve"] = {"ok": True, "skipped": True, "recordId": record_id}
            completed_ids.add(user_id)
            results.append(row)
            save_summary()
            report_progress(len(completed_ids), args.target, user_id, label=progress_label)
            continue

        if apply_status != APPLY_PENDING or record_id is None:
            row["err"] = f"unexpected_status_{apply_status}"
            results.append(row)
            save_summary()
            continue

        ok, approve_ec = approve_user(user_id, int(record_id))
        row["approve"] = {"ok": ok, "skipped": False, "ec": approve_ec, "recordId": record_id}
        if ok:
            completed_ids.add(user_id)
            contestant_index[user_id] = {**contestant, "applyStatus": APPLY_SUCCESS}
        else:
            row["err"] = "approve_fail"
        results.append(row)
        save_summary()
        report_progress(len(completed_ids), args.target, user_id, label=progress_label)
        time.sleep(0.15)

    save_summary()
    completed = len(completed_ids)
    print(
        json.dumps(
            {"out": str(args.out), "target": args.target, "completed": completed, "scanned": scanned},
            ensure_ascii=False,
        )
    )
    return 0 if completed >= args.target else 1


if __name__ == "__main__":
    raise SystemExit(main())