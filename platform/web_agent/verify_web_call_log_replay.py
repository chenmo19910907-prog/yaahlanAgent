#!/usr/bin/env python3
"""操作记录重跑：registry 匹配与参数映射单测。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class CallLogReplayTests(unittest.TestCase):
    def test_find_moa_capability_by_operation_name(self) -> None:
        from web_call_log_replay import find_capability_for_entry

        entry = {
            "source": "moa",
            "environment": "test",
            "operation": "用户-按手机号查 userId",
            "serviceUrl": "/service/yaahlan/mdp-user-login",
            "method": "queryLoginStatusV2",
            "paramsSummary": "thirdUid=13311111166",
        }
        cap = find_capability_for_entry(entry)
        self.assertIsNotNone(cap)
        assert cap is not None
        self.assertEqual(cap.module_id, "moa")

    def test_build_substitute_user_id(self) -> None:
        from web_call_log_replay import _build_substitute_params, find_capability_for_entry

        entry = {
            "source": "admin",
            "environment": "test",
            "operation": "Admin 查询用户 100299850 详情",
            "serviceUrl": "/admin/user/queryUserDetail",
            "method": "POST",
            "paramsSummary": "userId=100299850",
        }
        cap = find_capability_for_entry(entry)
        self.assertIsNotNone(cap)
        assert cap is not None
        sub = _build_substitute_params(cap, {"userId": "100299850"})
        self.assertTrue(any(v == "100299850" for v in sub.values()))

    def test_find_diamond_query_by_semantic_operation_title(self) -> None:
        from web_call_log_replay import find_capability_for_entry, params_rows_for_entry

        entry = {
            "source": "moa",
            "environment": "test",
            "operation": "100218396 等 6 个账号 查询钻石余额",
            "serviceUrl": "/service/voga-base-service-middle-pay-stage",
            "method": "queryUserAccount",
            "paramsSummary": "1=100218396（共 6 个账号，不逐一列出）",
            "accountSummary": "100218396 等 6 个账号",
            "callCount": 6,
        }
        cap = find_capability_for_entry(entry)
        self.assertIsNotNone(cap)
        assert cap is not None
        self.assertEqual(cap.name, "钻石-查询余额")
        rows = params_rows_for_entry(entry, cap)
        by_key = {r["key"]: r for r in rows}
        self.assertEqual(by_key["userId"]["value"], "100218396")
        self.assertNotIn("1", by_key)

    def test_batch_record_replay_uses_first_account_only(self) -> None:
        from web_call_log_replay import (
            _build_substitute_params,
            _raw_params_from_entry,
            find_capability_for_entry,
            params_rows_for_entry,
        )

        entry = {
            "source": "moa",
            "environment": "test",
            "operation": "100299850 等 6 个账号 查询钻石余额",
            "serviceUrl": "/service/voga-base-service-middle-pay-stage",
            "method": "queryUserAccount",
            "paramsSummary": "userId=100299850",
            "accountSummary": "100299850 等 6 个账号",
            "callCount": 6,
        }
        raw = _raw_params_from_entry(entry)
        self.assertEqual(raw.get("userId"), "100299850")
        cap = find_capability_for_entry(entry)
        assert cap is not None
        rows = params_rows_for_entry(entry, cap)
        self.assertEqual(len([r for r in rows if r["key"] == "userId"]), 1)
        sub = _build_substitute_params(cap, raw)
        self.assertEqual(sub.get("userId"), "100299850")

    def test_execute_replay_records_to_call_log(self) -> None:
        from web_agent_audit_context import BATCH_KEY_ENV, RUN_ID_ENV
        from web_call_log_replay import execute_replay

        with tempfile.TemporaryDirectory() as tmp:
            log_path = Path(tmp) / "moa_call_log.json"
            log_path.write_text("[]\n", encoding="utf-8")
            entry = {
                "id": "abc123deadbeef",
                "source": "moa",
                "environment": "test",
                "operation": "100299850 查询钻石余额",
                "serviceUrl": "/service/voga-base-service-middle-pay-stage",
                "method": "queryUserAccount",
                "paramsSummary": "userId=100299850",
                "accountSummary": "100299850",
            }
            log_path.write_text(f"[{__import__('json').dumps(entry, ensure_ascii=False)}]\n", encoding="utf-8")

            captured_env: dict[str, str] = {}

            def fake_run_argv(argv, *, timeout_sec=120, env=None):
                captured_env.update(env or {})
                return {"ok": False, "exit_code": 1, "stdout": "", "stderr": "boom", "argv": argv}

            with patch("web_moa_call_log.LOG_PATH", log_path):
                with patch("web_call_log_replay.run_argv", side_effect=fake_run_argv):
                    out = execute_replay(
                        entry_id="abc123deadbeef",
                        params_rows=[],
                        operator_staff_id="staff1",
                        operator_name="测试员",
                    )
            self.assertFalse(out["ok"])
            self.assertEqual(captured_env.get(BATCH_KEY_ENV), captured_env[BATCH_KEY_ENV])
            self.assertTrue(captured_env.get(RUN_ID_ENV))
            rows = __import__("json").loads(log_path.read_text(encoding="utf-8"))
            self.assertEqual(len(rows), 2)
            latest = rows[-1]
            self.assertEqual(latest.get("operatorStaffId"), "staff1")
            self.assertEqual(latest.get("operatorName"), "测试员")
            self.assertIn("失败", str(latest.get("resultSummary") or ""))

    def test_replay_result_view_prefers_stdout_json(self) -> None:
        from web_call_log_replay import _build_replay_result_view

        run = {
            "ok": True,
            "stdout": json.dumps(
                {
                    "areaCode": "86",
                    "mobile": "13311111111",
                    "fullNumber": "+8613311111111",
                    "registered": True,
                    "userId": "100414599",
                },
                ensure_ascii=False,
            ),
            "stderr": '请求信息: entry_url="https://example.com", method="queryLoginStatusV2"',
            "data": json.loads(
                '{"areaCode":"86","mobile":"13311111111","registered":true,"userId":"100414599"}'
            ),
        }
        view = _build_replay_result_view(run, ok=True, fallback_summary="成功")
        self.assertIn("100414599", view["displaySummary"])
        labels = [r["label"] for r in view["resultRows"]]
        self.assertIn("userId", labels)

    def test_find_online_admin_relation_list_by_audit_title(self) -> None:
        from web_call_log_replay import find_capability_for_entry

        entry = {
            "source": "admin",
            "environment": "online",
            "operation": "Admin 用户-查询关系列表",
            "serviceUrl": "/admin/user/queryUserRelationList",
            "method": "POST",
            "paramsSummary": "userId=107427060，relationType=friend，index=0，pageSize=20",
        }
        cap = find_capability_for_entry(entry)
        self.assertIsNotNone(cap)
        assert cap is not None
        self.assertEqual(cap.name, "Admin-查询关系列表")
        self.assertEqual(cap.module_id, "online")

    def test_find_online_admin_relation_list_by_service_url_only(self) -> None:
        from web_call_log_replay import find_capability_for_entry

        entry = {
            "source": "admin",
            "environment": "online",
            "operation": "Admin /admin/user/queryUserRelationList",
            "serviceUrl": "/admin/user/queryUserRelationList",
            "method": "POST",
            "paramsSummary": "userId=107427060，relationType=friend",
        }
        cap = find_capability_for_entry(entry)
        self.assertIsNotNone(cap)
        assert cap is not None
        self.assertEqual(cap.name, "Admin-查询关系列表")

    def test_find_risk_release_test_device_by_service_url(self) -> None:
        from web_call_log_replay import find_capability_for_entry, params_rows_for_entry

        entry = {
            "source": "risk",
            "environment": "test",
            "operation": "风控 解除测试机 GZ3021030074,GZ3019060023 设备风控",
            "serviceUrl": "/risk/release_test_device",
            "method": "POST",
            "moaInterface": "风控 · release_test_device",
            "paramsSummary": "device=GZ3021030074，reason=测试",
            "operationKey": "risk#/risk/release_test_device#POST",
        }
        cap = find_capability_for_entry(entry)
        self.assertIsNotNone(cap)
        assert cap is not None
        self.assertEqual(cap.id, "release_test_device")
        self.assertEqual(cap.name, "测试机-解除设备风控")
        rows = params_rows_for_entry(entry, cap)
        by_key = {r["key"]: r for r in rows}
        self.assertEqual(by_key["assetId"]["value"], "GZ3021030074")

    def test_find_generative_moa_by_operation_title(self) -> None:
        from web_call_log_replay import find_capability_for_entry

        entry = {
            "source": "moa",
            "environment": "test",
            "operation": "生成式MOA-跨房PK赛况信息",
            "serviceUrl": "/service/room/external/room-pk-api",
            "method": "getAcrossRoomPkInfo",
            "paramsSummary": "userId=100079102，roomId=50861924",
        }
        cap = find_capability_for_entry(entry)
        self.assertIsNotNone(cap)
        assert cap is not None
        self.assertEqual(cap.module_id, "moa-generative")

    def test_find_risk_menu_operate_alias(self) -> None:
        from web_call_log_replay import find_capability_for_entry

        entry = {
            "source": "risk",
            "environment": "test",
            "operation": "批量 2 项 · 风控 菜单加白",
            "serviceUrl": "/risk/risk_menu_operate",
            "method": "POST",
            "paramsSummary": "reason=测试",
        }
        cap = find_capability_for_entry(entry)
        self.assertIsNotNone(cap)
        assert cap is not None
        self.assertEqual(cap.id, "generic_menu_operate")

    def test_find_online_risk_release_login_device(self) -> None:
        from web_call_log_replay import find_capability_for_entry

        entry = {
            "source": "risk",
            "environment": "online",
            "operation": "风控 线上解除 116622633 登录设备/手机号",
            "serviceUrl": "/risk/release_online_login_device",
            "method": "POST",
            "paramsSummary": "userId=116622633",
        }
        cap = find_capability_for_entry(entry)
        self.assertIsNotNone(cap)
        assert cap is not None
        self.assertEqual(cap.id, "release_online_login_device")

    def test_find_moa_method_embedded_service_url(self) -> None:
        from web_call_log_replay import find_capability_for_entry

        entry = {
            "source": "moa",
            "environment": "test",
            "operation": "activity",
            "serviceUrl": "",
            "method": "customerSendProp（/service/vas/activity）",
            "paramsSummary": "userId=100422986",
        }
        cap = find_capability_for_entry(entry)
        self.assertIsNotNone(cap)
        assert cap is not None
        self.assertIn("客服", cap.name)

    def test_find_admin_add_im_by_path(self) -> None:
        from web_call_log_replay import find_capability_for_entry

        entry = {
            "source": "admin",
            "environment": "test",
            "operation": "Admin /yaahlan/cms/activity/addIm",
            "serviceUrl": "/yaahlan/cms/activity/addIm",
            "method": "POST",
            "paramsSummary": "whiteList=100299850",
        }
        cap = find_capability_for_entry(entry)
        self.assertIsNotNone(cap)
        assert cap is not None
        self.assertEqual(cap.id, "add_im_whitelist_task")

    def test_room_add_bots_chinese_param_labels(self) -> None:
        from web_call_log_replay import find_capability_for_entry, params_rows_for_entry

        entry = {
            "source": "moa",
            "environment": "test",
            "operation": "房间-增加机器人",
            "serviceUrl": "/service/voga-mts-room-backdoor",
            "method": "addOnlineUsersToRoom",
            "paramsSummary": "roomId=80949067，总数=1，麦上数=0",
        }
        cap = find_capability_for_entry(entry)
        self.assertIsNotNone(cap)
        assert cap is not None
        rows = params_rows_for_entry(entry, cap)
        by_key = {r["key"]: r for r in rows}
        self.assertEqual(by_key["roomId"]["value"], "80949067")
        self.assertEqual(by_key["total"]["value"], "1")
        self.assertEqual(by_key["onMic"]["value"], "0")
        self.assertNotIn("总数", by_key)
        self.assertNotIn("麦上数", by_key)
        self.assertEqual(by_key["total"]["label"], "机器人总数")
        self.assertEqual(by_key["onMic"]["label"], "上麦数")


    def test_list_replayable_capabilities_dedup(self) -> None:
        from web_call_log_replay import list_replayable_capabilities

        sample = [
            {
                "id": "e1",
                "source": "admin",
                "environment": "test",
                "operation": "Admin 查询用户 100299850 详情",
                "serviceUrl": "/admin/user/queryUserDetail",
                "method": "POST",
                "paramsSummary": "userId=100299850",
                "callCount": 2,
                "ts": "2026-11-01T10:00:00+00:00",
            },
            {
                "id": "e2",
                "source": "admin",
                "environment": "test",
                "operation": "Admin 查询用户 100465989 详情",
                "serviceUrl": "/admin/user/queryUserDetail",
                "method": "POST",
                "paramsSummary": "userId=100465989",
                "callCount": 1,
                "ts": "2026-11-02T10:00:00+00:00",
            },
        ]
        from web_call_log_replay import _REPLAYABLE_CAPS_CACHE

        _REPLAYABLE_CAPS_CACHE["token"] = None
        _REPLAYABLE_CAPS_CACHE["payload"] = None
        with patch("web_call_log_replay._load_entries", return_value=sample):
            with patch("web_moa_call_log.LOG_PATH") as mock_path:
                mock_path.stat.return_value.st_mtime_ns = 1
                payload = list_replayable_capabilities(limit=5000)
        self.assertGreaterEqual(payload["total"], 1)
        items = payload.get("items") or []
        admin_query = [i for i in items if str(i.get("capabilityName") or "") == "用户-查询详情"]
        self.assertTrue(admin_query)
        self.assertGreaterEqual(admin_query[0].get("callCount"), 3)
        self.assertEqual(admin_query[0].get("sampleEntryId"), "e2")
        self.assertEqual(admin_query[0].get("functionalGroup"), "用户")

    def test_list_includes_registry_caps_without_log(self) -> None:
        from web_call_log_replay import _REPLAYABLE_CAPS_CACHE, list_replayable_capabilities

        _REPLAYABLE_CAPS_CACHE["token"] = None
        _REPLAYABLE_CAPS_CACHE["payload"] = None
        with patch("web_call_log_replay._load_entries", return_value=[]):
            payload = list_replayable_capabilities(limit=5000)
        self.assertGreater(payload["total"], 50)
        names = {str(i.get("capabilityName") or "") for i in payload.get("items") or []}
        self.assertIn("钻石-查询余额", names)
        self.assertIn("Stage送礼-房间内", names)

    def test_replay_spec_for_capability_without_entry(self) -> None:
        from web_call_log_replay import replay_spec_for_capability

        spec = replay_spec_for_capability("moa", "diamond_query_account")
        self.assertTrue(spec.get("canReplay"))
        self.assertEqual(spec.get("capabilityName"), "钻石-查询余额")
        rows = spec.get("paramsRows") or []
        by_key = {r["key"]: r for r in rows}
        self.assertIn("userId", by_key)
        self.assertEqual(by_key["userId"].get("value"), "")
        self.assertEqual(by_key["userId"].get("placeholder"), by_key["userId"].get("label"))

    def test_list_fast_registry_skips_log_scan(self) -> None:
        from web_call_log_replay import list_replayable_capabilities

        with patch("web_call_log_replay._load_entries") as load_entries:
            payload = list_replayable_capabilities(limit=200, fast=True)
        load_entries.assert_not_called()
        self.assertEqual(payload.get("listPhase"), "registry")
        self.assertGreater(payload.get("total") or 0, 200)

    def test_direct_caps_crud_name_only(self) -> None:
        from web_call_log_replay import (
            _capability_has_params,
            _is_crud_direct_capability_name,
            _is_direct_replay_capability,
            load_catalog,
        )

        self.assertTrue(_is_crud_direct_capability_name("钻石-查询余额"))
        self.assertTrue(_is_crud_direct_capability_name("用户-按手机号查 userId"))
        self.assertFalse(_is_crud_direct_capability_name("Stage送礼-房间内"))
        self.assertFalse(_is_crud_direct_capability_name("代码×用例交叉审查"))
        _, caps = load_catalog()
        gift = next((c for c in caps.values() if (c.name or "") == "Stage送礼-房间内"), None)
        if gift is not None:
            can, _ = _is_direct_replay_capability(gift)
            if _capability_has_params(gift):
                self.assertTrue(can)
            else:
                self.assertFalse(can)

    def test_list_excludes_capabilities_without_params(self) -> None:
        from web_call_log_replay import _REPLAYABLE_CAPS_CACHE, list_replayable_capabilities

        _REPLAYABLE_CAPS_CACHE["token"] = None
        _REPLAYABLE_CAPS_CACHE["payload"] = None
        with patch("web_call_log_replay._load_entries", return_value=[]):
            payload = list_replayable_capabilities(limit=5000)
        names = {str(i.get("capabilityName") or "") for i in payload.get("items") or []}
        self.assertIn("钻石-查询余额", names)
        self.assertNotIn("礼物-查询列表", names)

    def test_direct_caps_favorites_store(self) -> None:
        from direct_caps_favorites_store import (
            load_direct_caps_favorites,
            normalize_direct_caps_favorites_payload,
            save_direct_caps_favorites,
        )
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "fav.json"
            save_direct_caps_favorites({"version": 1, "keys": []}, path=path)
            self.assertEqual(load_direct_caps_favorites(path).get("keys"), [])
            norm = normalize_direct_caps_favorites_payload({
                "keys": ["c:moa:diamond_query", "bad", "", "c:moa:diamond_query", "e:abc"],
            })
            assert norm is not None
            self.assertEqual(norm["keys"], ["c:moa:diamond_query", "e:abc"])
            save_direct_caps_favorites(norm, path=path)
            self.assertEqual(load_direct_caps_favorites(path)["keys"], ["c:moa:diamond_query", "e:abc"])

    def test_admin_vip_try_replay_spec_form(self) -> None:
        from web_call_log_replay import replay_spec_for_capability

        spec = replay_spec_for_capability("admin", "admin_vip_try_dispatch")
        self.assertTrue(spec.get("canReplay"))
        self.assertEqual(spec.get("environment"), "online")
        from web_call_log_replay import get_capability

        cap = get_capability("admin", "admin_vip_try_dispatch")
        self.assertIsNotNone(cap)
        assert cap is not None
        self.assertIn("online/online_execute.py", cap.command)
        self.assertIn("yaahlan-admin.wemomo.com", cap.description)
        rows = spec.get("paramsRows") or []
        by_key = {r["key"]: r for r in rows}
        self.assertNotIn("dayNum", by_key)
        self.assertEqual(by_key["userId"].get("widget"), "select")
        self.assertFalse(by_key["userId"].get("allowRecord"))
        self.assertIsInstance(by_key["userId"].get("options"), list)
        self.assertTrue(by_key["userId"].get("options"))
        self.assertEqual(by_key["userId"].get("value"), "")
        self.assertEqual(by_key["userId"].get("placeholder"), "请选择已录入 userId")
        option_values = []
        option_labels = []
        for item in by_key["userId"].get("options") or []:
            if isinstance(item, dict):
                option_values.append(str(item.get("value") or ""))
                option_labels.append(str(item.get("label") or ""))
            else:
                option_values.append(str(item or ""))
                option_labels.append(str(item or ""))
        self.assertNotIn("请选择已录入 userId", option_labels)
        self.assertNotIn("", option_values)
        self.assertEqual(option_values, ["107427060", "107347491", "107488084", "107343529"])
        self.assertEqual(
            option_labels,
            [
                "107427060 (966|13311111111)",
                "107347491 (966|13311111112)",
                "107488084 (966|13311111114)",
                "107343529 (966|13311111113)",
            ],
        )
        js = (Path(__file__).resolve().parent / "chat-app.js").read_text(encoding="utf-8")
        self.assertIn('control = `<select id="${inputId}" aria-label="${label}">${optionHtml}</select>`;', js)
        self.assertIn('disabled hidden', js)
        self.assertNotIn("录入 userId", js)
        self.assertNotIn("data-record-id-input", js)
        self.assertNotIn('<option value="">${ph || \'请选择\'}</option>', js)
        self.assertEqual(by_key["level"].get("widget"), "number")
        self.assertEqual(by_key["level"].get("min"), 1)
        self.assertEqual(by_key["level"].get("max"), 10)

    def test_admin_vip_try_rejects_unrecorded_user_id(self) -> None:
        from web_call_log_replay import _validate_admin_vip_try_replay_params, get_capability

        cap = get_capability("admin", "admin_vip_try_dispatch")
        self.assertIsNotNone(cap)
        assert cap is not None
        with self.assertRaises(ValueError):
            _validate_admin_vip_try_replay_params(cap, {"userId": "100000001", "level": "1"})
        with self.assertRaises(ValueError):
            _validate_admin_vip_try_replay_params(cap, {"userId": "100000001", "level": "11"})

    def test_functional_group_from_category(self) -> None:
        from web_call_log_replay import _functional_group_for_cap, find_capability_for_entry

        entry = {
            "source": "moa",
            "environment": "test",
            "operation": "钻石-查询余额",
            "serviceUrl": "/service/voga-base-service-middle-pay-stage",
            "method": "queryUserAccount",
            "paramsSummary": "userId=100218396",
        }
        cap = find_capability_for_entry(entry)
        self.assertIsNotNone(cap)
        assert cap is not None
        self.assertEqual(_functional_group_for_cap(cap, "test"), "支付")


if __name__ == "__main__":
    unittest.main()
