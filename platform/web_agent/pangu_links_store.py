"""盘古配置链接清单：入库后同步到工具台「盘古配置」目录。"""

from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlencode, urlparse

WEB_AGENT_DIR = Path(__file__).resolve().parent
PANGU_LINKS_PATH = WEB_AGENT_DIR / "config" / "pangu_links.json"
PANGU_FOLDER_ID = "nav-mxyjzqffk3m7"
PANGU_FOLDER_LABEL = "盘古配置"


def _messages_dir() -> Path:
    raw = os.environ.get("WEB_AGENT_DATA_DIR", "").strip()
    if raw:
        return Path(raw).expanduser().resolve() / "messages"
    return WEB_AGENT_DIR / "data" / "messages"


_MSE_PREFIX = "https://mse.wemomo.com/"
_URL_RE = re.compile(r"https?://mse\.wemomo\.com/#/config/app\?[^\s)\]>\"'`\\]+")
_CONFIG_KEY_RE = re.compile(r"^([A-Za-z0-9_.:-]+)")
_LOCK = threading.Lock()
_INGEST_FINGERPRINT = ""

_GROUP_RULES: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("房间宝箱", ("roomBox", "roomChallengeBox", "RoomBox")),
    ("主题房", ("themeActivity", "ThemeActivity")),
    ("跨房PK", ("acrossRoomPk", "acrossPk", "pkAtm", "PkChicken")),
    ("歌唱比赛", ("SingContest", "singContest", "sing-contest", "sing_contest", "singingContest")),
    ("CP", ("LuckyRichManCP", "cpLove", "buddyConfig", "LoveChest")),
    ("家族", ("FamilyMonster", "familyPk", "Family")),
    ("活动", ("YearEndGala", "celebrationOpen", "Anniversary", "Pinball", "giftSpokesperson")),
    ("Yaha", ("yaha", "Yaha", "app_store_review", "trade_union_entrance")),
    ("充值", ("recharge", "Recharge", "checkCanRecharge", "PayChannel")),
    ("币商", ("dealer", "Dealer")),
    ("公会", ("tradeUnion", "AnchorRemoval", "guild")),
    ("算薪", ("Salary", "salary")),
    ("实名认证", ("realPerson", "RealPerson")),
    ("VIP", ("vip_", "vip.", "Vip")),
    ("房间", ("room_", "roomHot", "roomIm", "roomRank", "noise_cancel", "Room")),
)


def _slug_id(config_key: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "-", (config_key or "").strip()).strip("-").lower()
    return f"pangu-{slug or 'config'}"[:80]


def _sanitize_config_key(raw: str) -> str:
    text = (raw or "").strip().rstrip("`").rstrip("。").rstrip(".")
    match = _CONFIG_KEY_RE.match(text)
    return match.group(1) if match else ""


def _display_namespace(name_space: str) -> str:
    ns = (name_space or "").strip()
    if not ns or ns in {"(私有)", "私有"}:
        return "Application"
    return ns


def canonical_pangu_url(
    *,
    config_key: str,
    app_key: str,
    name_space: str,
    corp: str = "alpha",
    env: str = "stage",
) -> str:
    query = urlencode(
        {
            "corp": corp or "alpha",
            "env": env or "stage",
            "appKey": app_key,
            "nameSpace": _display_namespace(name_space),
            "configKey": config_key,
        }
    )
    return f"https://mse.wemomo.com/#/config/app?{query}"


def parse_pangu_url(url: str) -> dict[str, str] | None:
    raw = (url or "").strip().rstrip(".,;").replace("&amp;", "&").rstrip("`")
    if not raw.startswith(_MSE_PREFIX):
        return None
    parsed = urlparse(raw)
    fragment = parsed.fragment or ""
    qs = fragment.split("?", 1)[1] if "?" in fragment else (parsed.query or "")
    params = parse_qs(qs)
    if str((params.get("serviceType") or [""])[0]).strip().lower() == "moa":
        return None
    config_key = _sanitize_config_key((params.get("configKey") or [""])[0])
    app_key = str((params.get("appKey") or [""])[0]).strip().rstrip("`")
    if not config_key or not app_key:
        return None
    corp = str((params.get("corp") or ["alpha"])[0]).strip() or "alpha"
    env = str((params.get("env") or ["stage"])[0]).strip() or "stage"
    name_space = _display_namespace(str((params.get("nameSpace") or ["Application"])[0]))
    return {
        "configKey": config_key,
        "appKey": app_key,
        "nameSpace": name_space,
        "corp": corp,
        "env": env,
        "url": canonical_pangu_url(
            config_key=config_key,
            app_key=app_key,
            name_space=name_space,
            corp=corp,
            env=env,
        ),
    }


def infer_pangu_group(config_key: str, name: str = "") -> str:
    blob = f"{config_key} {name}"
    for label, needles in _GROUP_RULES:
        if any(needle in blob for needle in needles):
            return label
    return "通用"


_BAD_NAME_RE = re.compile(r"给我|设置为|地址|帮我|查询|读取|打开|把.+配置")


def _name_from_context(text: str, config_key: str) -> str:
    blob = _URL_RE.sub(" ", text or "")
    blob = re.sub(r"\s+", " ", blob).strip()
    blob = re.sub(r"(配置|链接|盘古)$", "", blob).strip()
    if (
        2 <= len(blob) <= 24
        and re.search(r"[\u4e00-\u9fff]", blob)
        and not _BAD_NAME_RE.search(blob)
    ):
        return blob
    return config_key


def empty_pangu_payload() -> dict[str, Any]:
    return {"version": 2, "folderId": PANGU_FOLDER_ID, "items": [], "groups": []}


def load_pangu_links(path: Path | None = None) -> dict[str, Any]:
    target = path or PANGU_LINKS_PATH
    if not target.is_file():
        return empty_pangu_payload()
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return empty_pangu_payload()
    if not isinstance(data, dict):
        return empty_pangu_payload()
    items = data.get("items")
    groups = data.get("groups")
    return {
        "version": 2,
        "folderId": str(data.get("folderId") or PANGU_FOLDER_ID),
        "items": [item for item in items if isinstance(item, dict)] if isinstance(items, list) else [],
        "groups": [group for group in groups if isinstance(group, dict)] if isinstance(groups, list) else [],
    }


def _rebuild_groups(payload: dict[str, Any]) -> None:
    items = [item for item in payload.get("items") or [] if isinstance(item, dict)]
    existing = [group for group in payload.get("groups") or [] if isinstance(group, dict)]
    by_label: dict[str, dict[str, Any]] = {}
    ordered: list[dict[str, Any]] = []
    for group in existing:
        label = str(group.get("label") or "").strip()
        folder_id = str(group.get("id") or "").strip()
        if not label:
            continue
        entry = {
            "id": folder_id or f"nav-pangu-{re.sub(r'[^A-Za-z0-9]+', '-', label).strip('-').lower() or 'group'}",
            "label": label,
            "itemIds": [],
        }
        by_label[label] = entry
        ordered.append(entry)
    for item in items:
        item_id = str(item.get("id") or "").strip()
        if not item_id:
            continue
        inferred = infer_pangu_group(
            str(item.get("configKey") or ""),
            str(item.get("name") or ""),
        )
        label = str(item.get("group") or "").strip()
        if not label or (label == "通用" and inferred != "通用"):
            label = inferred
        item["group"] = label
        group = by_label.get(label)
        if group is None:
            slug = re.sub(r"[^A-Za-z0-9\u4e00-\u9fff]+", "-", label).strip("-").lower() or "group"
            group = {"id": f"nav-pangu-{slug}", "label": label, "itemIds": []}
            by_label[label] = group
            ordered.append(group)
        if item_id not in group["itemIds"]:
            group["itemIds"].append(item_id)
    payload["groups"] = [group for group in ordered if group.get("itemIds")]
    payload["items"] = items
    payload["version"] = 2
    payload["folderId"] = PANGU_FOLDER_ID


def dedupe_pangu_items(payload: dict[str, Any]) -> int:
    """同一 configKey 只保留先写入的一条。"""
    items = [item for item in payload.get("items") or [] if isinstance(item, dict)]
    seen: set[str] = set()
    kept: list[dict[str, Any]] = []
    dropped = 0
    for item in items:
        key = _item_identity(item)
        if not key or key in seen:
            dropped += 1
            continue
        seen.add(key)
        kept.append(item)
    payload["items"] = kept
    return dropped


def save_pangu_links(payload: dict[str, Any], path: Path | None = None) -> None:
    target = path or PANGU_LINKS_PATH
    target.parent.mkdir(parents=True, exist_ok=True)
    dedupe_pangu_items(payload)
    _rebuild_groups(payload)
    target.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _item_identity(item: dict[str, Any]) -> str:
    return str(item.get("configKey") or "").strip()


def remember_pangu_config(
    *,
    config_key: str,
    app_key: str,
    name_space: str = "Application",
    name: str = "",
    group: str = "",
    corp: str = "alpha",
    env: str = "stage",
    path: Path | None = None,
) -> dict[str, Any] | None:
    """将一条盘古配置写入清单；已存在则跳过。仅收录预上线 corp=alpha env=stage。"""
    key = _sanitize_config_key(config_key)
    app = (app_key or "").strip()
    ns = _display_namespace(name_space)
    resolved_corp = (corp or "alpha").strip() or "alpha"
    resolved_env = (env or "stage").strip() or "stage"
    if not key or not app:
        return None
    if resolved_corp != "alpha" or resolved_env != "stage":
        return None
    label = (name or "").strip() or key
    group_label = (group or "").strip() or infer_pangu_group(key, label)
    url = canonical_pangu_url(
        config_key=key,
        app_key=app,
        name_space=ns,
        corp=resolved_corp,
        env=resolved_env,
    )
    with _LOCK:
        payload = load_pangu_links(path)
        items = payload["items"]
        for item in items:
            if _item_identity(item) != key:
                continue
            changed = False
            current_name = str(item.get("name") or "").strip()
            if label and label != key and current_name in {"", key}:
                item["name"] = label
                changed = True
            current_group = str(item.get("group") or "").strip()
            if (group or "").strip():
                if current_group != group_label:
                    item["group"] = group_label
                    changed = True
            elif current_group in {"", "通用"} and group_label != "通用":
                item["group"] = group_label
                changed = True
            if changed:
                payload["items"] = items
                save_pangu_links(payload, path)
                return item
            return None
        used_ids = {str(item.get("id") or "").strip() for item in items}
        item_id = _slug_id(key)
        suffix = 2
        base_id = item_id
        while item_id in used_ids:
            item_id = f"{base_id}-{suffix}"
            suffix += 1
        entry = {
            "id": item_id,
            "name": label,
            "configKey": key,
            "appKey": app,
            "nameSpace": ns,
            "url": url,
            "group": group_label,
        }
        items.append(entry)
        payload["items"] = items
        save_pangu_links(payload, path)
        return entry


def remember_pangu_url(url: str, *, name: str = "", path: Path | None = None) -> dict[str, Any] | None:
    parsed = parse_pangu_url(url)
    if not parsed:
        return None
    return remember_pangu_config(
        config_key=parsed["configKey"],
        app_key=parsed["appKey"],
        name_space=parsed["nameSpace"],
        name=name,
        corp=parsed["corp"],
        env=parsed["env"],
        path=path,
    )


def ingest_pangu_urls_from_text(text: str, *, context: str = "", path: Path | None = None) -> list[dict[str, Any]]:
    added: list[dict[str, Any]] = []
    blob = text or ""
    hint = context or blob
    for match in _URL_RE.finditer(blob):
        parsed = parse_pangu_url(match.group(0))
        if not parsed:
            continue
        name = _name_from_context(hint, parsed["configKey"])
        entry = remember_pangu_config(
            config_key=parsed["configKey"],
            app_key=parsed["appKey"],
            name_space=parsed["nameSpace"],
            name=name,
            corp=parsed["corp"],
            env=parsed["env"],
            path=path,
        )
        if entry:
            added.append(entry)
    return added


def ingest_pangu_from_messages(
    messages_dir: Path | None = None,
    *,
    path: Path | None = None,
    force: bool = False,
) -> list[dict[str, Any]]:
    global _INGEST_FINGERPRINT
    root = messages_dir or _messages_dir()
    if not root.is_dir():
        return []
    latest = 0
    files: list[Path] = []
    for file_path in root.glob("*.json"):
        files.append(file_path)
        try:
            latest = max(latest, int(file_path.stat().st_mtime_ns))
        except OSError:
            continue
    fingerprint = f"{root}:{latest}:{len(files)}"
    if not force and fingerprint == _INGEST_FINGERPRINT:
        return []
    added: list[dict[str, Any]] = []
    for file_path in files:
        try:
            data = json.loads(file_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, list):
            continue
        prev_user = ""
        for msg in data:
            if not isinstance(msg, dict):
                continue
            content = str(msg.get("content") or "")
            if str(msg.get("role") or "") == "user":
                prev_user = content
            added.extend(ingest_pangu_urls_from_text(content, context=prev_user, path=path))
    _INGEST_FINGERPRINT = fingerprint
    return added


def _link_node_from_item(item: dict[str, Any]) -> dict[str, Any] | None:
    item_id = str(item.get("id") or "").strip()
    label = str(item.get("name") or item.get("label") or "").strip()
    url = str(item.get("url") or "").strip()
    if not item_id or not label or not url.startswith(_MSE_PREFIX):
        return None
    return {"kind": "link", "id": item_id, "label": label, "url": url}


def _refresh_nav_links_from_items(nodes: Any, items_by_id: dict[str, dict[str, Any]]) -> None:
    if not isinstance(nodes, list):
        return
    for node in nodes:
        if not isinstance(node, dict):
            continue
        if str(node.get("kind") or "") == "link":
            item = items_by_id.get(str(node.get("id") or "").strip())
            refreshed = _link_node_from_item(item or {})
            if refreshed:
                node["label"] = refreshed["label"]
                node["url"] = refreshed["url"]
        _refresh_nav_links_from_items(node.get("children"), items_by_id)


def _collect_link_ids(nodes: Any, out: set[str] | None = None) -> set[str]:
    found = out if out is not None else set()
    if not isinstance(nodes, list):
        return found
    for node in nodes:
        if not isinstance(node, dict):
            continue
        if str(node.get("kind") or "") == "link":
            link_id = str(node.get("id") or "").strip()
            if link_id:
                found.add(link_id)
        _collect_link_ids(node.get("children"), found)
    return found


def _find_folder(nodes: Any, folder_id: str) -> dict[str, Any] | None:
    if not isinstance(nodes, list):
        return None
    for node in nodes:
        if not isinstance(node, dict):
            continue
        if str(node.get("id") or "") == folder_id:
            return node
        found = _find_folder(node.get("children"), folder_id)
        if found:
            return found
    return None


def _ensure_pangu_folder(tree: list[Any], folder_id: str) -> dict[str, Any]:
    """导航树缺少「盘古配置」时补回该目录，插在歌唱比赛之后。"""
    folder = _find_folder(tree, folder_id)
    if folder is not None:
        folder["kind"] = "folder"
        folder["id"] = folder_id
        folder["label"] = str(folder.get("label") or "").strip() or PANGU_FOLDER_LABEL
        if not isinstance(folder.get("children"), list):
            folder["children"] = []
        return folder
    folder = {
        "kind": "folder",
        "id": folder_id,
        "label": PANGU_FOLDER_LABEL,
        "children": [],
    }
    insert_at = len(tree)
    for index, node in enumerate(tree):
        if not isinstance(node, dict):
            continue
        node_id = str(node.get("id") or "").strip()
        label = str(node.get("label") or node.get("navLabel") or "").strip()
        if node_id == "nav-sing-contest" or label == "歌唱比赛":
            insert_at = index + 1
            break
    tree.insert(insert_at, folder)
    return folder


def merge_pangu_links_into_nav_tree(
    tree: list[Any],
    payload: dict[str, Any] | None = None,
) -> list[Any]:
    """把清单里尚未出现的盘古链接补进「盘古配置」目录，保留已有顺序。"""
    if not isinstance(tree, list):
        return tree
    store = payload if isinstance(payload, dict) else load_pangu_links()
    folder_id = str(store.get("folderId") or PANGU_FOLDER_ID)
    folder = _ensure_pangu_folder(tree, folder_id)
    children = folder.get("children")
    if not isinstance(children, list):
        children = []
        folder["children"] = children
    existing_ids = _collect_link_ids(children)
    items_by_id = {
        str(item.get("id") or "").strip(): item
        for item in store.get("items") or []
        if isinstance(item, dict) and str(item.get("id") or "").strip()
    }
    _refresh_nav_links_from_items(children, items_by_id)
    groups = [group for group in store.get("groups") or [] if isinstance(group, dict)]
    group_folders = {
        str(child.get("label") or "").strip(): child
        for child in children
        if isinstance(child, dict) and str(child.get("kind") or "") == "folder"
    }
    for group in groups:
        label = str(group.get("label") or "").strip()
        group_id = str(group.get("id") or "").strip()
        if not label:
            continue
        target = group_folders.get(label)
        if target is None:
            target = {
                "kind": "folder",
                "id": group_id or f"nav-pangu-{label}",
                "label": label,
                "children": [],
                "subfolder": True,
            }
            children.append(target)
            group_folders[label] = target
        kids = target.get("children")
        if not isinstance(kids, list):
            kids = []
            target["children"] = kids
        for raw_id in group.get("itemIds") or []:
            item_id = str(raw_id or "").strip()
            if not item_id or item_id in existing_ids:
                continue
            node = _link_node_from_item(items_by_id.get(item_id) or {})
            if not node:
                continue
            kids.append(node)
            existing_ids.add(item_id)
    for item in store.get("items") or []:
        if not isinstance(item, dict):
            continue
        item_id = str(item.get("id") or "").strip()
        if not item_id or item_id in existing_ids:
            continue
        node = _link_node_from_item(item)
        if not node:
            continue
        label = str(item.get("group") or "").strip() or "通用"
        target = group_folders.get(label)
        if target is None:
            target = {
                "kind": "folder",
                "id": f"nav-pangu-{label}",
                "label": label,
                "children": [],
                "subfolder": True,
            }
            children.append(target)
            group_folders[label] = target
        kids = target.get("children")
        if not isinstance(kids, list):
            kids = []
            target["children"] = kids
        kids.append(node)
        existing_ids.add(item_id)
    return tree


def sync_pangu_catalog(*, ingest_messages: bool = True) -> dict[str, Any]:
    added = ingest_pangu_from_messages() if ingest_messages else []
    payload = load_pangu_links()
    dropped = dedupe_pangu_items(payload)
    if dropped:
        save_pangu_links(payload)
        payload = load_pangu_links()
    return {"added": added, "count": len(payload.get("items") or []), "payload": payload}


def remember_pangu_from_mse(
    *,
    config_key: str,
    app_key: str,
    name_space: str = "",
    name: str = "",
    cluster: str = "",
    env: str = "",
) -> dict[str, Any] | None:
    """MSE CLI 成功读写/出链后调用；失败不影响主流程。"""
    cluster_name = (cluster or "").strip()
    env_name = (env or "").strip()
    # 预上线以 cluster=stage 为准；仅 env=alpha 而 cluster 为空时不入库
    is_stage = cluster_name == "stage" or env_name == "stage"
    if not is_stage:
        return None
    label = (name or "").strip()
    if label in {"-", "无"}:
        label = ""
    if len(label) > 32:
        label = label[:32]
    try:
        return remember_pangu_config(
            config_key=config_key,
            app_key=app_key,
            name_space=name_space or "Application",
            name=label,
            corp="alpha",
            env="stage",
        )
    except (OSError, TypeError, ValueError):
        return None


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="盘古配置写入工具台目录")
    sub = parser.add_subparsers(dest="cmd", required=True)
    add = sub.add_parser("add", help="写入一条盘古配置")
    add.add_argument("--config-key", required=True)
    add.add_argument("--app-key", required=True)
    add.add_argument("--name-space", default="Application")
    add.add_argument("--name", default="")
    add.add_argument("--group", default="")
    add.add_argument("--url", default="")
    sub.add_parser("ingest-messages", help="从 Web 会话消息补全新盘古链接")
    sub.add_parser("sync", help="扫描会话并输出当前条数")
    args = parser.parse_args()
    if args.cmd == "add":
        if args.url:
            entry = remember_pangu_url(args.url, name=args.name)
        else:
            entry = remember_pangu_config(
                config_key=args.config_key,
                app_key=args.app_key,
                name_space=args.name_space,
                name=args.name,
                group=args.group,
            )
        print(json.dumps({"ok": True, "added": entry, "count": len(load_pangu_links()["items"])}, ensure_ascii=False))
        return 0
    result = sync_pangu_catalog(ingest_messages=True)
    print(json.dumps({"ok": True, "added": len(result["added"]), "count": result["count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
