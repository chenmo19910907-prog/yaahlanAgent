"""定制头像框 H5 预设 id → 资源 URL（与 yaahlan-outfit customizeAvatarFrame 一致）。"""

from __future__ import annotations

FRAME_STYLE_BASE = (
    "https://oversea.hellogroupcdn.com/s1/u/jcffehjbh/customizeAvatarFrame"
)

NAMEPLATE_SKIP = {3, 4}


def frame_style_url(style_id: str) -> str | None:
    """头像框样式，如 group-1-1、vip89-1。"""
    sid = style_id.strip()
    if sid.startswith("group-"):
        parts = sid.split("-")
        if len(parts) != 3:
            return None
        group, idx = parts[1], parts[2]
        if group not in {"1", "2", "3", "4"}:
            return None
        return f"{FRAME_STYLE_BASE}/avatarFrame{group}Group/{idx}.webp"
    if sid.startswith("vip89-"):
        idx = sid.split("-", 1)[1]
        return f"{FRAME_STYLE_BASE}/VIP89-2/vip89-{idx}.webp"
    if sid.startswith("vip10-"):
        idx = sid.split("-", 1)[1]
        return f"{FRAME_STYLE_BASE}/VIP10/VIP10-{idx}.webp"
    return None


def nameplate_url(nameplate_id: str) -> str | None:
    """铭牌样式，如 nameplate-bottom-1、nameplate-up-8901。"""
    pid = nameplate_id.strip()
    if pid.startswith("nameplate-up-"):
        suffix = pid.replace("nameplate-up-", "", 1)
        if suffix.isdigit():
            n = int(suffix)
            if n in NAMEPLATE_SKIP:
                return None
            return f"{FRAME_STYLE_BASE}/nameplateUp/{n}.webp"
        return f"{FRAME_STYLE_BASE}/VIP89/v8-9-{suffix}.webp"
    if pid.startswith("nameplate-bottom-"):
        suffix = pid.replace("nameplate-bottom-", "", 1)
        if suffix.isdigit():
            n = int(suffix)
            if n in NAMEPLATE_SKIP:
                return None
            return f"{FRAME_STYLE_BASE}/nameplateBottom/{n}.webp"
        return f"{FRAME_STYLE_BASE}/VIP89/v8-9-{suffix}.webp"
    return None


def effect_url(effect_id: str) -> str | None:
    """特效 svga（VIP89-1 等，仅作校验/说明；实际上传须用 H5 合成后的 frameUrl）。"""
    eid = effect_id.strip()
    static = {
        "vip89-0": "https://test-g.momocdn.com/fep/momo/yaahlan-fe/yaahlan-outfit/static/img/VIP89-0.3aac0c3d.svga?_bid=1004934",
        "vip89-1": "https://test-g.momocdn.com/fep/momo/yaahlan-fe/yaahlan-outfit/static/img/VIP89-1.5ce8410d.svga?_bid=1004934",
    }
    return static.get(eid)