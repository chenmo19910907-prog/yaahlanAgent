#!/usr/bin/env python3
"""性能跑批：用 observe 校验当前底栏/页面，再执行滑动或 macro。"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = "com.immomo.biz.yaahlan"
MAIN_SHORT = "MainActivity"
TAB_FRAMES = frozenset({"game", "room", "message", "moment", "me"})

# 与 UI帧对照.md、用户截图一致（英文 UI；子串匹配，忽略大小写）
FRAME_MARKERS: dict[str, list[str]] = {
    # Online players / Casual 标题常为无 text 节点；用玩家列表 Visit、游戏名、just now 等子串
    "game": [
        "online players",
        "casual games",
        "jackaroo",
        "domino",
        "snakesandlad",
        "visit",
        "just now",
    ],
    "room": ["partyroom", "explore", "hourly ranking", "wealth ranking", "hot", "mine"],
    # 不用裸 "message"（底栏五 Tab 常挂在树上会误判）
    "message": ["everyone", "new friends", "system notification", "special care", "friends only"],
    "moment": ["discover", "follow"],
    # Me 主帧用签到/钱包等；他人 ProfileActivity 含 profile/friends 不算 Me Tab
    "me": ["visitors", "check in", "check-in", "my room", "wallet", "level", "settings"],
    "in_room": ["current room", "on mic", "nobility", "members"],
}

TAB_MACRO: dict[str, str] = {
    "game": "切换游戏底栏",
    "room": "切换房间底栏",
    "message": "切换消息底栏",
    "moment": "切换动态底栏",
    "me": "切换我的底栏",
}

# 与录制片段一致（基准 1080×2340）；无档案时 fallback 用基准高度算像素 Y
REF_HEIGHT = 2340
TAB_TAP_PCT: dict[str, tuple[float, float]] = {
    "game": (0.1, 0.956),
    "room": (0.3, 0.956),
    "message": (0.5, 0.956),
    "moment": (0.7, 0.956),
    "me": (0.9, 0.956),
}


def observe_activity(serial: str | None) -> dict:
    cmd = [sys.executable, str(ROOT / "adb" / "adb_execute.py")]
    if serial:
        cmd += ["--serial", serial]
    cmd += ["activity"]
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
    if proc.returncode != 0 or not proc.stdout.strip():
        raise RuntimeError((proc.stderr or proc.stdout or "activity failed").strip()[:500])
    return json.loads(proc.stdout)


def dump_ui_xml(serial: str | None) -> str:
    """顺序 dump，避免 observe 里 activity 与 uiautomator 并行导致读到桌面树。"""
    code = (
        "import sys; "
        f"sys.path.insert(0, {str(ROOT / 'adb')!r}); "
        "from adb.ui_locator import dump_ui_xml; "
        f"print(dump_ui_xml(serial={serial!r}))"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=90,
    )
    if proc.returncode != 0 or "<?xml" not in proc.stdout:
        raise RuntimeError((proc.stderr or proc.stdout or "ui dump failed").strip()[:500])
    return proc.stdout


def ui_text_blob(xml: str) -> str:
    chunks = re.findall(r'(?:text|content-desc)="([^"]*)"', xml)
    pkg = "com.immomo.biz.yaahlan" if "com.immomo.biz.yaahlan" in xml else ""
    return " ".join([pkg, *chunks]).lower()


def screen_blob(activity: dict, xml: str) -> str:
    parts: list[str] = []
    if isinstance(activity, dict):
        parts.append(str(activity.get("package") or ""))
        parts.append(str(activity.get("shortName") or activity.get("activity") or ""))
        parts.append(str(activity.get("hint") or activity.get("scene") or ""))
    parts.append(ui_text_blob(xml))
    return " ".join(parts).lower()


def activity_short(activity: dict) -> str:
    return str(activity.get("shortName") or activity.get("activity") or "").rsplit(".", 1)[-1]


def activity_hint(activity: dict) -> str:
    return str(activity.get("hint") or activity.get("scene") or "")


def on_main_tab_shell(activity: dict) -> bool:
    return (
        str(activity.get("package") or "") == PKG
        and activity_short(activity) == MAIN_SHORT
    )


def frame_matched(blob: str, frame: str, activity: dict) -> bool:
    short = activity_short(activity)
    hint = activity_hint(activity)
    if frame == "in_room":
        if short == "RoomChatActivity" or hint == "in_room":
            pass
        elif not any(
            k in blob for k in ("current room", "on mic", "nobility", "members")
        ):
            return False
    elif frame in TAB_FRAMES:
        if not on_main_tab_shell(activity):
            return False
        if hint == "profile":
            return False
        if hint == "webview":
            return False
    markers = FRAME_MARKERS.get(frame, [])
    needles = [m.lower() for m in markers]
    return any(n in blob for n in needles)


def press_back(serial: str | None) -> None:
    code = (
        f"import sys; sys.path.insert(0, {str(ROOT / 'adb')!r}); "
        "from adb.device import run_adb; "
        f"run_adb(['shell', 'input', 'keyevent', '4'], serial={serial!r}, check=True)"
    )
    subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=20, check=False)


def launch_yaahlan(serial: str | None) -> None:
    subprocess.run(
        [
            sys.executable,
            str(ROOT / "adb" / "adb_execute.py"),
            *([] if not serial else ["--serial", serial]),
            "macro",
            "冷启动回首页",
            "--no-capture",
            "--no-popup-gate",
            "--force-script",
        ],
        capture_output=True,
        timeout=120,
    )


def raise_to_main(serial: str | None, *, max_backs: int = 8) -> bool:
    """二级页/房内先 BACK 回 MainActivity，便于底栏切换。"""
    for i in range(max_backs):
        act = observe_activity(serial)
        pkg = str(act.get("package") or "")
        short = activity_short(act)
        if pkg != PKG:
            launch_yaahlan(serial)
            time.sleep(3)
            continue
        if short == MAIN_SHORT:
            return True
        if short == "RoomChatActivity" and i == 0:
            subprocess.run(
                [
                    sys.executable,
                    str(ROOT / "adb" / "adb_execute.py"),
                    *([] if not serial else ["--serial", serial]),
                    "macro",
                    "退出房间",
                    "--no-capture",
                    "--no-popup-gate",
                    "--force-script",
                ],
                capture_output=True,
                timeout=90,
            )
            time.sleep(2)
            continue
        press_back(serial)
        time.sleep(0.85)
    act = observe_activity(serial)
    return activity_short(act) == MAIN_SHORT


def tap_bottom_tab(serial: str | None, frame: str) -> tuple[int, int]:
    """点击 Game/Room/Message/Moment/Me 底栏（五帧共用）。"""
    if frame not in TAB_TAP_PCT:
        raise ValueError(f"无底栏坐标: {frame}")
    x_pct, y_pct = TAB_TAP_PCT[frame]
    code = (
        "import sys; "
        f"sys.path.insert(0, {str(ROOT / 'adb')!r}); "
        "from adb.device import display_size, run_adb; "
        f"serial = {serial!r}; "
        f"x_pct, y_pct, ref_h = {x_pct}, {y_pct}, {REF_HEIGHT}; "
        "w, h = display_size(serial); "
        "x = int(round(w * x_pct)); "
        "y = min(int(round(y_pct * ref_h)), h - 8); "
        "run_adb(['shell', 'input', 'tap', str(x), str(y)], serial=serial, check=True); "
        "print(x, y)"
    )
    proc = subprocess.run(
        [sys.executable, "-c", code],
        capture_output=True,
        text=True,
        timeout=30,
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or "tap failed").strip()[:300])
    parts = (proc.stdout or "").strip().split()
    if len(parts) >= 2:
        return int(parts[0]), int(parts[1])
    return 0, 0


def switch_to_tab(serial: str | None, frame: str) -> str:
    """优先 macro（走设备档案换算），失败再直接点底栏。"""
    macro = TAB_MACRO.get(frame)
    if macro:
        macro_cmd = [sys.executable, str(ROOT / "adb" / "adb_execute.py")]
        if serial:
            macro_cmd += ["--serial", serial]
        extra = ["--no-capture", "--no-popup-gate"]
        if frame != "me":
            extra.append("--force-script")
        macro_cmd += ["macro", macro, *extra]
        proc = subprocess.run(macro_cmd, capture_output=True, text=True, timeout=120)
        if proc.returncode == 0:
            return f"macro {macro}"
    x, y = tap_bottom_tab(serial, frame)
    if frame == "me":
        subprocess.run(
            [
                sys.executable,
                str(ROOT / "adb" / "adb_execute.py"),
                *([] if not serial else ["--serial", serial]),
                "macro",
                "关闭Me页弹窗",
                "--no-capture",
                "--no-popup-gate",
                "--force-script",
            ],
            capture_output=True,
            text=True,
            timeout=60,
        )
    return f"tap ({x},{y})"


def main() -> int:
    ap = argparse.ArgumentParser(description="校验或纠偏到指定 App 帧")
    ap.add_argument("frame", choices=list(FRAME_MARKERS.keys()))
    ap.add_argument("--serial", default=None)
    ap.add_argument("--ensure", action="store_true", help="不在目标帧时尝试切换底栏 macro 一次")
    ap.add_argument("--json", action="store_true", help="输出 observe 摘要 JSON")
    args = ap.parse_args()

    def check_once() -> tuple[bool, dict, str]:
        act = observe_activity(args.serial)
        time.sleep(0.25)
        xml = dump_ui_xml(args.serial)
        blob = screen_blob(act, xml)
        ok = frame_matched(blob, args.frame, act)
        return ok, {"activity": act}, blob

    try:
        ok, data, blob = check_once()
    except Exception as e:
        print(f"ERROR observe: {e}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps({"frame": args.frame, "ok": ok, "blobSample": blob[:400]}, ensure_ascii=False))
        return 0 if ok else 1

    if ok:
        print(f"OK frame={args.frame}")
        return 0

    if not args.ensure:
        print(f"FAIL frame={args.frame} 当前屏不匹配，未执行 ensure", file=sys.stderr)
        print(f"  blob: {blob[:280]}", file=sys.stderr)
        return 1

    if args.frame in TAB_TAP_PCT:
        last_how = ""
        last_blob = blob
        for attempt in range(1, 4):
            raise_to_main(args.serial)
            time.sleep(0.4)
            try:
                last_how = switch_to_tab(args.serial, args.frame)
            except Exception as e:
                print(f"WARN switch attempt {attempt}: {e}", file=sys.stderr)
                last_how = f"switch-error:{e}"
            time.sleep(2.5)
            try:
                ok2, _, last_blob = check_once()
            except Exception as e:
                print(f"ERROR observe after tab switch: {e}", file=sys.stderr)
                return 2
            if ok2:
                suffix = f"after {last_how}"
                if attempt > 1:
                    suffix += f" (attempt {attempt})"
                print(f"OK frame={args.frame} ({suffix})")
                return 0
        print(f"FAIL frame={args.frame} 切换后仍不匹配", file=sys.stderr)
        print(f"  blob: {last_blob[:280]}", file=sys.stderr)
        return 1

    # in_room 等无底栏：退回主壳 + 依赖场景 macro
    raise_to_main(args.serial)
    print(f"FAIL frame={args.frame} 需场景 macro 进入，当前不在目标帧", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main())
