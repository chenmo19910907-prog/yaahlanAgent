#!/usr/bin/env python3
"""pangu_links_store 单测。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

WEB_AGENT_DIR = Path(__file__).resolve().parent
if str(WEB_AGENT_DIR) not in sys.path:
    sys.path.insert(0, str(WEB_AGENT_DIR))

from pangu_links_store import (  # noqa: E402
    dedupe_pangu_items,
    infer_pangu_group,
    ingest_pangu_from_messages,
    merge_pangu_links_into_nav_tree,
    parse_pangu_url,
    remember_pangu_config,
)


class PanguLinksStoreTest(unittest.TestCase):
    def test_parse_stage_url(self) -> None:
        parsed = parse_pangu_url(
            "https://mse.wemomo.com/#/config/app?corp=alpha&env=stage"
            "&appKey=momo.bpm.biz.gameplatform.overseas-voga-mts-vas"
            "&nameSpace=Application&configKey=yahaThirdPartyPayChannelWhitelist"
        )
        self.assertIsNotNone(parsed)
        assert parsed is not None
        self.assertEqual(parsed["configKey"], "yahaThirdPartyPayChannelWhitelist")
        self.assertEqual(parsed["env"], "stage")

    def test_remember_and_merge_into_nav(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pangu_links.json"
            path.write_text(
                json.dumps(
                    {
                        "version": 2,
                        "folderId": "nav-mxyjzqffk3m7",
                        "items": [
                            {
                                "id": "pangu-room-box",
                                "name": "房间宝箱配置",
                                "configKey": "roomBoxConfig",
                                "appKey": "room.app",
                                "nameSpace": "voga-common",
                                "url": "https://mse.wemomo.com/#/config/app?corp=alpha&env=stage&appKey=room.app&nameSpace=voga-common&configKey=roomBoxConfig",
                                "group": "房间宝箱",
                            }
                        ],
                        "groups": [
                            {
                                "id": "nav-pangu-room-box",
                                "label": "房间宝箱",
                                "itemIds": ["pangu-room-box"],
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            added = remember_pangu_config(
                config_key="yahaThirdPartyPayChannelWhitelist",
                app_key="momo.bpm.biz.gameplatform.overseas-voga-mts-vas",
                name_space="Application",
                name="yaha三方充值白名单",
                path=path,
            )
            self.assertIsNotNone(added)
            skipped = remember_pangu_config(
                config_key="yahaThirdPartyPayChannelWhitelist",
                app_key="momo.bpm.biz.gameplatform.overseas-voga-mts-vas",
                name_space="Application",
                path=path,
            )
            self.assertIsNone(skipped)
            payload = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(len(payload["items"]), 2)
            tree = [
                {
                    "kind": "folder",
                    "id": "nav-mxyjzqffk3m7",
                    "label": "盘古配置",
                    "children": [
                        {
                            "kind": "folder",
                            "id": "nav-pangu-room-box",
                            "label": "房间宝箱",
                            "subfolder": True,
                            "children": [
                                {
                                    "kind": "link",
                                    "id": "pangu-room-box",
                                    "label": "房间宝箱配置",
                                    "url": "https://mse.wemomo.com/#/config/app?x=1",
                                }
                            ],
                        }
                    ],
                }
            ]
            merge_pangu_links_into_nav_tree(tree, payload)
            folder = tree[0]
            labels = [child.get("label") for child in folder["children"]]
            self.assertIn("Yaha", labels)
            yaha = next(child for child in folder["children"] if child.get("label") == "Yaha")
            self.assertEqual(yaha["children"][0]["label"], "yaha三方充值白名单")

    def test_merge_recreates_missing_pangu_folder(self) -> None:
        payload = {
            "version": 2,
            "folderId": "nav-mxyjzqffk3m7",
            "items": [
                {
                    "id": "pangu-room-box",
                    "name": "房间宝箱配置",
                    "configKey": "roomBoxConfig",
                    "appKey": "room.app",
                    "nameSpace": "voga-common",
                    "url": "https://mse.wemomo.com/#/config/app?corp=alpha&env=stage&appKey=room.app&nameSpace=voga-common&configKey=roomBoxConfig",
                    "group": "房间宝箱",
                }
            ],
            "groups": [
                {
                    "id": "nav-pangu-room-box",
                    "label": "房间宝箱",
                    "itemIds": ["pangu-room-box"],
                }
            ],
        }
        tree = [
            {"kind": "folder", "id": "nav-sing-contest", "label": "歌唱比赛", "children": []},
            {"kind": "module", "moduleId": "动态"},
        ]
        merge_pangu_links_into_nav_tree(tree, payload)
        self.assertEqual(tree[1]["id"], "nav-mxyjzqffk3m7")
        self.assertEqual(tree[1]["label"], "盘古配置")
        room_box = next(child for child in tree[1]["children"] if child.get("label") == "房间宝箱")
        self.assertEqual(room_box["children"][0]["label"], "房间宝箱配置")

    def test_ingest_messages(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            store = Path(tmp) / "pangu_links.json"
            store.write_text(
                json.dumps({"version": 2, "folderId": "nav-mxyjzqffk3m7", "items": [], "groups": []}),
                encoding="utf-8",
            )
            messages = Path(tmp) / "messages"
            messages.mkdir()
            (messages / "s1.json").write_text(
                json.dumps(
                    [
                        {
                            "role": "user",
                            "content": (
                                "https://mse.wemomo.com/#/config/app?corp=alpha&env=stage"
                                "&appKey=demo.app&nameSpace=Application&configKey=demoKey "
                                "演示白名单配置"
                            ),
                        }
                    ],
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            added = ingest_pangu_from_messages(messages, path=store, force=True)
            self.assertEqual(len(added), 1)
            self.assertEqual(added[0]["configKey"], "demoKey")

    def test_infer_yaha_group(self) -> None:
        self.assertEqual(infer_pangu_group("yahaThirdPartyPayChannelWhitelist"), "Yaha")
        self.assertEqual(infer_pangu_group("yaha_task_show_switch"), "Yaha")

    def test_infer_sing_contest_underscore_group(self) -> None:
        self.assertEqual(infer_pangu_group("sing_contest_risk_config"), "歌唱比赛")
        self.assertEqual(infer_pangu_group("activityConfig.SingContest"), "歌唱比赛")

    def test_remember_upgrades_raw_name_and_generic_group(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pangu_links.json"
            path.write_text(
                json.dumps(
                    {
                        "version": 2,
                        "folderId": "nav-mxyjzqffk3m7",
                        "items": [
                            {
                                "id": "pangu-sing-contest-risk-config",
                                "name": "sing_contest_risk_config",
                                "configKey": "sing_contest_risk_config",
                                "appKey": "vas.app",
                                "nameSpace": "Application",
                                "url": "https://mse.wemomo.com/#/config/app?corp=alpha&env=stage&appKey=vas.app&nameSpace=Application&configKey=sing_contest_risk_config",
                                "group": "通用",
                            }
                        ],
                        "groups": [],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            updated = remember_pangu_config(
                config_key="sing_contest_risk_config",
                app_key="vas.app",
                name_space="Application",
                name="歌唱比赛黑名单",
                path=path,
            )
            self.assertIsNotNone(updated)
            payload = json.loads(path.read_text(encoding="utf-8"))
            item = payload["items"][0]
            self.assertEqual(item["name"], "歌唱比赛黑名单")
            self.assertEqual(item["group"], "歌唱比赛")
            labels = [group.get("label") for group in payload["groups"]]
            self.assertIn("歌唱比赛", labels)

    def test_same_config_key_different_app_is_duplicate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "pangu_links.json"
            path.write_text(
                json.dumps({"version": 2, "folderId": "nav-mxyjzqffk3m7", "items": [], "groups": []}),
                encoding="utf-8",
            )
            first = remember_pangu_config(
                config_key="roomBoxConfig",
                app_key="room.app",
                name_space="voga-common",
                name="房间宝箱配置",
                path=path,
            )
            second = remember_pangu_config(
                config_key="roomBoxConfig",
                app_key="vas.app",
                name_space="voga-common",
                name="把房间宝箱配置地址给我",
                path=path,
            )
            self.assertIsNotNone(first)
            self.assertIsNone(second)

    def test_dedupe_keeps_first_config_key(self) -> None:
        payload = {
            "items": [
                {"id": "a", "configKey": "roomBoxConfig", "name": "房间宝箱配置"},
                {"id": "b", "configKey": "roomBoxConfig", "name": "重复"},
            ]
        }
        dropped = dedupe_pangu_items(payload)
        self.assertEqual(dropped, 1)
        self.assertEqual(payload["items"][0]["id"], "a")


if __name__ == "__main__":
    unittest.main()
