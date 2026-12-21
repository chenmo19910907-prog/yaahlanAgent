"""MOA payload 参数构造。"""

from __future__ import annotations

import base64
import json
import random
import time
from typing import Any

from .config import section_defaults
from .p2p_custom_presets import build_p2p_custom_preset
from .room_emote_presets import resolve_room_emote

CUSTOM_GIFT_RANK_PERIODS = frozenset({"NOW", "PRE", "PRE_PRE"})


def _param(title: str, name: str, value: Any, *, ptype: str, txt: Any | None = None, json_str: str = "") -> dict[str, Any]:
    display = txt if txt is not None else value
    return {
        "title": title,
        "name": name,
        "txt": display,
        "json": json_str,
        "type": ptype,
        "value": str(value) if ptype in ("long", "int") else value,
    }


def string_param(value: str) -> dict[str, Any]:
    return _param("参数1", "1", value, ptype="string", txt=value)


def json_param(value: dict[str, Any]) -> dict[str, Any]:
    return _param(
        "参数1",
        "1",
        value,
        ptype="json",
        txt=value,
        json_str=json.dumps(value, ensure_ascii=False, separators=(",", ":")),
    )


def json_array_param(values: list[Any]) -> dict[str, Any]:
    return _param(
        "参数1",
        "1",
        values,
        ptype="json",
        txt=values,
        json_str=json.dumps(values, ensure_ascii=False, separators=(",", ":")),
    )


def two_params(first: str, second: int | str, *, second_type: str = "long") -> list[dict[str, Any]]:
    second_str = str(second)
    return [
        _param("参数1", "1", first, ptype="string", txt=first),
        _param("参数2", "2", second_str, ptype=second_type, txt=second_str),
    ]


def three_params(room_id: str, second: int, third: int, *, second_type: str = "int", third_type: str = "int") -> list[dict[str, Any]]:
    return [
        _param("参数1", "1", room_id, ptype="string", txt=room_id),
        _param("参数2", "2", str(second), ptype=second_type, txt=str(second)),
        _param("参数3", "3", str(third), ptype=third_type, txt=str(third)),
    ]


def three_params_str_str_long(first: str, second: str, third: int) -> list[dict[str, Any]]:
    third_str = str(third)
    return [
        _param("参数1", "1", first, ptype="string", txt=first),
        _param("参数2", "2", second, ptype="string", txt=second),
        _param("参数3", "3", third_str, ptype="long", txt=third_str),
    ]


def set_new_user_invite_test_add_user_params(
    payload: dict[str, Any],
    inviter_user_id: str,
    invitee_user_id: str,
    extra: str = "",
) -> None:
    """星光大使拉新测试：testAddUser（params=邀请人 uid、被邀请人 uid；仅 2 参，勿传空第三参）。"""
    inviter_user_id = str(inviter_user_id).strip()
    invitee_user_id = str(invitee_user_id).strip()
    if not inviter_user_id or not invitee_user_id:
        raise ValueError("邀请人与被邀请人 userId 均不能为空")
    payload["key"] = "momo.bpm.biz.gameplatform.overseas-voga-mts-vas"
    payload["url"] = "/service/vas/activity/new-user-invite"
    payload["method"] = "testAddUser"
    payload["params"] = [
        _param("参数1", "1", inviter_user_id, ptype="string", txt=inviter_user_id),
        _param("参数2", "2", invitee_user_id, ptype="string", txt=invitee_user_id),
    ]


YAHA_APPSFLYER_DEFAULT_REGION_TAG = "gcc"
YAHA_APPSFLYER_DEFAULT_CHANNEL_TAG = "social"


def set_yaha_appsflyer_set_user_tag_params(
    payload: dict[str, Any],
    user_id: str,
    region_tag: str | None = None,
    channel_tag: str | None = None,
) -> None:
    """Yaha 买量归因：setUserTag（userId、地区标签、投放标签；仅 3 参，勿传空第四参）。"""
    user_id = str(user_id).strip()
    region_tag = (str(region_tag).strip() if region_tag else "") or YAHA_APPSFLYER_DEFAULT_REGION_TAG
    channel_tag = (str(channel_tag).strip() if channel_tag else "") or YAHA_APPSFLYER_DEFAULT_CHANNEL_TAG
    if not user_id:
        raise ValueError("买量归因 setUserTag：userId 不能为空")
    payload["key"] = "momo.pt.toB.cosmos-server.quality-platform.codequality"
    payload["url"] = "/service/yaahlan/user/appsflyer-moa"
    payload["method"] = "setUserTag"
    payload["params"] = [
        _param("参数1", "1", user_id, ptype="string", txt=user_id),
        _param("参数2", "2", region_tag, ptype="string", txt=region_tag),
        _param("参数3", "3", channel_tag, ptype="string", txt=channel_tag),
    ]


def set_yaha_task_door_add_companion_users_params(
    payload: dict[str, Any],
    task_id: str,
    user_ids: list[str],
) -> None:
    """Yaha 主播任务后门：doorAdCompanionTaskUserId（任务 id + userId 列表 JSON 数组；仅 2 参）。"""
    task_id = str(task_id).strip()
    cleaned = [str(uid).strip() for uid in user_ids if str(uid).strip()]
    if not task_id:
        raise ValueError("Yaha 任务用户列表：任务/活动 id 不能为空")
    if not cleaned:
        raise ValueError("Yaha 任务用户列表：至少提供一个 userId")
    user_ids_json = json.dumps(cleaned, ensure_ascii=False, separators=(",", ":"))
    payload["key"] = "momo.pt.toB.cosmos-server.quality-platform.codequality"
    payload["url"] = "/service/yaahlan-trick/internal/yaha-task"
    payload["method"] = "doorAdCompanionTaskUserId"
    payload["params"] = [
        _param("参数1", "1", task_id, ptype="string", txt=task_id),
        _param("参数2", "2", cleaned, ptype="json", txt=cleaned, json_str=user_ids_json),
    ]


def set_cp_love_value_add_params(
    payload: dict[str, Any],
    user_id: str,
    remote_id: str,
    value: int,
) -> None:
    """cp-moa addCpLoveValue：CP 总恩爱值 loveValue（须已有 CP；不更新宝箱 currentLoveValue）。"""
    user_id = str(user_id).strip()
    remote_id = str(remote_id).strip()
    if not user_id or not remote_id:
        raise ValueError("userId 与 remoteId 均不能为空")
    if value == 0:
        raise ValueError("value 不能为 0")
    from .project_paths import moa_service_url

    payload["url"] = moa_service_url("cpMoa", "/service/yaahlan/user/cp-moa")
    payload["method"] = "addCpLoveValue"
    payload["params"] = three_params_str_str_long(user_id, remote_id, value)


def set_cp_ferris_wheel_value_add_params(
    payload: dict[str, Any],
    user_id: str,
    remote_id: str,
    value: int,
) -> None:
    """cp-stage addCpFerrisWheelValue：摩天轮活动期周期榜（内部 diamonds*10；不是宝箱 currentLoveValue）。"""
    user_id = str(user_id).strip()
    remote_id = str(remote_id).strip()
    if not user_id or not remote_id:
        raise ValueError("userId 与 remoteId 均不能为空")
    if value <= 0:
        raise ValueError("value 必须为正整数")
    payload["url"] = "/service/vas/external/cp-stage"
    payload["method"] = "addCpFerrisWheelValue"
    payload["params"] = three_params_str_str_long(user_id, remote_id, value)


def random_five_digit_out_order_id(prefix: str = "system") -> str:
    return f"{prefix}-{random.randint(10000, 99999)}"


def random_thirteen_digit() -> int:
    return random.randint(10**12, 10**13 - 1)


def random_package_gift_out_order_id(prefix: str, middle: str) -> str:
    return f"{prefix}-{middle}-{random_thirteen_digit()}"


def set_vip_params(payload: dict[str, Any], user_id: str, vip_exp_delta: int) -> None:
    if vip_exp_delta < 0:
        raise ValueError("vip_exp_delta 不能为负数")
    payload["params"] = two_params(str(user_id), vip_exp_delta, second_type="int")


def set_vip_info_query_params(payload: dict[str, Any], user_id: str) -> None:
    user_id = str(user_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    payload["method"] = "getVipInfo"
    payload["params"] = [string_param(user_id)]


def set_noble_params(payload: dict[str, Any], user_id: str, noble_exp_delta: int) -> None:
    if noble_exp_delta < 0:
        raise ValueError("noble_exp_delta 不能为负数")
    payload["params"] = two_params(str(user_id), noble_exp_delta, second_type="long")


def set_gift_statistics_incr_params(
    payload: dict[str, Any],
    user_id: str,
    num: int,
    *,
    kind: str,
) -> None:
    """gift-statistics-stage：incrUserSendGiftDiamondsNum（财富）/ incrUserReceiveGiftDiamondsNum（魅力）。"""
    user_id = str(user_id).strip()
    if not user_id:
        raise ValueError("userId 不能为空")
    if num <= 0:
        raise ValueError("num 必须为正整数")
    kind = kind.strip().lower()
    if kind == "wealth":
        payload["url"] = "/service/vas/internal/gift-statistics-stage"
        payload["method"] = "incrUserSendGiftDiamondsNum"
    elif kind == "charm":
        payload["url"] = "/service/vas/internal/gift-statistics-stage"
        payload["method"] = "incrUserReceiveGiftDiamondsNum"
    else:
        raise ValueError(f"未知 kind: {kind!r}（wealth 或 charm）")
    payload["params"] = two_params(user_id, num, second_type="long")


def set_gift_statistics_decr_params(
    payload: dict[str, Any],
    user_id: str,
    num: int,
    *,
    kind: str,
) -> None:
    """gift-statistics-stage 减少：无独立 decr method，incr* 传负 num。"""
    user_id = str(user_id).strip()
    if not user_id:
        raise ValueError("userId 不能为空")
    if num <= 0:
        raise ValueError("num 必须为正整数（脚本会自动传负值）")
    kind = kind.strip().lower()
    if kind == "wealth":
        payload["url"] = "/service/vas/internal/gift-statistics-stage"
        payload["method"] = "incrUserSendGiftDiamondsNum"
    elif kind == "charm":
        payload["url"] = "/service/vas/internal/gift-statistics-stage"
        payload["method"] = "incrUserReceiveGiftDiamondsNum"
    else:
        raise ValueError(f"未知 kind: {kind!r}（wealth 或 charm）")
    payload["params"] = two_params(user_id, -num, second_type="long")


def set_family_exp_params(payload: dict[str, Any], family_id: str, exp_delta: int) -> None:
    family_id = str(family_id).strip()
    if not family_id:
        raise ValueError("family_id 不能为空")
    if exp_delta < 0:
        raise ValueError("exp_delta 不能为负数")
    payload["params"] = two_params(family_id, exp_delta, second_type="long")


def set_family_decrease_exp_params(payload: dict[str, Any], family_id: str, decrease_exp: int) -> None:
    family_id = str(family_id).strip()
    if not family_id:
        raise ValueError("family_id 不能为空")
    if decrease_exp <= 0:
        raise ValueError("decrease_exp 必须为正整数（脚本会自动传负值）")
    payload["params"] = two_params(family_id, -decrease_exp, second_type="long")


def set_family_members_query_params(payload: dict[str, Any], family_id: str) -> None:
    family_id = str(family_id).strip()
    if not family_id:
        raise ValueError("family_id 不能为空")
    payload["params"] = [string_param(family_id)]


def set_family_monster_reset_params(payload: dict[str, Any], family_id: str) -> None:
    family_id = str(family_id).strip()
    if not family_id:
        raise ValueError("family_id 不能为空")
    payload["params"] = [json_param({"familyId": family_id})]


def set_family_monster_detail_params(
    payload: dict[str, Any],
    *,
    family_id: str,
    user_id: str,
) -> None:
    family_id = str(family_id).strip()
    user_id = str(user_id).strip()
    if not family_id:
        raise ValueError("family_id 不能为空")
    if not user_id:
        raise ValueError("user_id 不能为空")
    payload["params"] = [json_param({"familyId": family_id, "userId": user_id})]


def set_family_monster_room_damage_params(
    payload: dict[str, Any],
    *,
    user_id: str,
    room_id: str,
    area: str = "MENA",
) -> None:
    user_id = str(user_id).strip()
    room_id = str(room_id).strip()
    area = str(area or "MENA").strip().upper()
    if not user_id:
        raise ValueError("user_id 不能为空")
    if not room_id:
        raise ValueError("room_id 不能为空")

    body: dict[str, Any] = {}
    params = payload.get("params")
    if isinstance(params, list) and params:
        first = params[0]
        if isinstance(first, dict) and isinstance(first.get("value"), dict):
            body = dict(first["value"])
    if not body:
        raise ValueError("家族怪兽-查房间伤害 payload 缺少 params[0].value")

    body["userId"] = user_id
    body["uid"] = user_id
    body["roomId"] = room_id
    body["area"] = area

    header_s = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    payload["header"] = header_s
    settings = payload.setdefault("settings", {})
    if isinstance(settings, dict):
        settings["headerType"] = "TXT"
    payload["params"] = [
        {
            "name": 0,
            "title": 0,
            "txt": "",
            "json": header_s,
            "type": "json",
            "value": body,
        }
    ]


def set_family_create_time_query_params(payload: dict[str, Any], family_id: str) -> None:
    family_id = str(family_id).strip()
    if not family_id:
        raise ValueError("family_id 不能为空")
    payload["params"] = [string_param(family_id)]


def set_user_joined_family_query_params(payload: dict[str, Any], user_id: str) -> None:
    user_id = str(user_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    payload["params"] = [string_param(user_id)]


def set_guild_device_mmuidv3_query_params(payload: dict[str, Any], device_id: str) -> None:
    device_id = str(device_id).strip()
    if not device_id:
        raise ValueError("mmuid/mmuidv3 不能为空")
    payload["params"] = [string_param(device_id)]


def set_activity_reward_im_send_params(
    payload: dict[str, Any],
    user_id: str,
    im_id: str,
    *,
    replace: str = "",
) -> None:
    user_id = str(user_id).strip()
    im_id = str(im_id).strip()
    if not user_id:
        raise ValueError("activity-reward-im-user-id 不能为空")
    if not im_id:
        raise ValueError("activity-reward-im-id 不能为空")
    payload["url"] = "/service/vas/internal/activity-reward-im"
    payload["method"] = "sendActivityRewardIm"
    payload["params"] = [
        json_param({"userId": user_id, "imId": im_id, "replace": str(replace or "")})
    ]


def set_guild_clear_super_trade_president_daily_invite_record_params(
    payload: dict[str, Any], record_date: str, user_id: str
) -> None:
    record_date = str(record_date).strip()
    user_id = str(user_id).strip()
    if not record_date:
        raise ValueError("guild_super_trade_invite_record_date 不能为空（格式 yyyyMMdd）")
    if not user_id:
        raise ValueError("guild_super_trade_invite_record_user_id 不能为空")
    if len(record_date) != 8 or not record_date.isdigit():
        raise ValueError("guild_super_trade_invite_record_date 须为 8 位数字 yyyyMMdd")
    expr = (
        f'context.getBean("userNodeDao").del("1","sub:trade:invite:record:{record_date}:{user_id}")'
    )
    set_backdoor_execute_expr(payload, expr)


def set_bd_center_update_bigr_settle_date_params(
    payload: dict[str, Any], bigr_user_id: str, settle_date: str
) -> None:
    bigr_user_id = str(bigr_user_id).strip()
    settle_date = str(settle_date).strip()
    if not bigr_user_id:
        raise ValueError("bd_bigr_settle_user_id 不能为空")
    if not settle_date:
        raise ValueError("bd_bigr_settle_date 不能为空（格式 yyyyMMdd）")
    if len(settle_date) != 8 or not settle_date.isdigit():
        raise ValueError("bd_bigr_settle_date 须为 8 位数字 yyyyMMdd")
    payload["url"] = "/service/yaahlan-cms/bd-center-moa-stage"
    payload["method"] = "updateBigrSettleDate"
    payload["params"] = [
        _param("大R用户ID", "1", bigr_user_id, ptype="long", txt=bigr_user_id),
        _param("结算日期", "2", settle_date, ptype="long", txt=settle_date),
    ]


def set_bd_center_trigger_trade_settle_by_period_start_params(
    payload: dict[str, Any], period_start: str, trade_union_id: str
) -> None:
    period_start = str(period_start).strip()
    trade_union_id = str(trade_union_id).strip()
    if not period_start:
        raise ValueError("bd_guild_settle_period_start 不能为空（格式 yyyyMMdd）")
    if not trade_union_id:
        raise ValueError("bd_guild_settle_trade_union_id 不能为空")
    if len(period_start) != 8 or not period_start.isdigit():
        raise ValueError("bd_guild_settle_period_start 须为 8 位数字 yyyyMMdd")
    payload["url"] = "/service/yaahlan-cms/bd-center-moa-stage"
    payload["method"] = "triggerTradeSettleByPeriodStart"
    payload["params"] = [
        _param("返利起算日", "1", period_start, ptype="int", txt=period_start),
        _param("公会ID", "2", trade_union_id, ptype="long", txt=trade_union_id),
    ]


def set_guild_force_update_trade_level_params(
    payload: dict[str, Any], level: int, trade_union_id: str
) -> None:
    trade_union_id = str(trade_union_id).strip()
    if not trade_union_id:
        raise ValueError("guild_force_trade_id 不能为空")
    if level < 1:
        raise ValueError("guild_force_trade_level 必须为正整数")
    level_str = str(level)
    payload["url"] = "/service/yaahlan-anchor-recruit-moa-stage"
    payload["method"] = "testUpdateTradeLevel"
    payload["params"] = [
        _param("参数1", "1", level_str, ptype="int", txt=level_str),
        _param("参数2", "2", trade_union_id, ptype="string", txt=trade_union_id),
    ]


def set_guild_batch_del_anchor_mmuidv3_params(payload: dict[str, Any], user_ids: list[str]) -> None:
    if not user_ids:
        raise ValueError("userIds 不能为空")
    ids = [str(x).strip() for x in user_ids if str(x).strip()]
    if not ids:
        raise ValueError("userIds 不能为空")
    payload["params"] = [
        {
            "name": 0,
            "title": "userIds",
            "txt": ids,
            "json": json.dumps(ids, ensure_ascii=False, separators=(",", ":")),
            "type": "json",
            "value": ids,
        }
    ]


def set_family_leave_params(payload: dict[str, Any], user_id: str) -> None:
    user_id = str(user_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    body = {"userId": user_id}
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    settings = payload.setdefault("settings", {})
    if isinstance(settings, dict):
        settings["headerType"] = "KV"
    payload["params"] = [
        {
            "name": 0,
            "title": "",
            "txt": '{""}',
            "json": json.dumps(body, ensure_ascii=False, separators=(",", ":")),
            "type": "json",
            "value": body,
        }
    ]


def set_family_kick_member_params(
    payload: dict[str, Any],
    *,
    family_id: str,
    operator_id: str,
    remote_id: str,
) -> None:
    family_id = str(family_id).strip()
    operator_id = str(operator_id).strip()
    remote_id = str(remote_id).strip()
    if not family_id:
        raise ValueError("family_id 不能为空")
    if not operator_id:
        raise ValueError("operator_id 不能为空")
    if not remote_id:
        raise ValueError("remote_id 不能为空")
    body = {"familyId": family_id, "userId": operator_id, "remoteId": remote_id}
    header = {"userId": operator_id}
    payload["header"] = json.dumps(header, ensure_ascii=False, separators=(",", ":"))
    settings = payload.setdefault("settings", {})
    if isinstance(settings, dict):
        settings["headerType"] = "KV"
    payload["params"] = [
        {
            "name": 0,
            "title": "",
            "txt": "",
            "json": json.dumps(body, ensure_ascii=False, separators=(",", ":")),
            "type": "json",
            "value": body,
        }
    ]


def set_family_pk_member_list_params(
    payload: dict[str, Any],
    *,
    user_id: str,
    family_id: str,
    date: str,
    offset: int = 0,
    limit: int = 20,
    area: str = "MENA",
) -> None:
    user_id = str(user_id).strip()
    family_id = str(family_id).strip()
    date = str(date).strip()
    area = str(area or "MENA").strip().upper()
    if not user_id:
        raise ValueError("user_id 不能为空")
    if not family_id:
        raise ValueError("family_id 不能为空")
    if not date:
        raise ValueError("date 不能为空")

    body: dict[str, Any] = {}
    params = payload.get("params")
    if isinstance(params, list) and params:
        first = params[0]
        if isinstance(first, dict) and isinstance(first.get("value"), dict):
            body = dict(first["value"])
    if not body:
        raise ValueError("家族PK-成员贡献列表 payload 缺少 params[0].value")

    body["userId"] = user_id
    body["uid"] = user_id
    body["_uid_"] = user_id
    body["familyId"] = family_id
    body["date"] = date
    body["offset"] = int(offset)
    body["limit"] = int(limit)
    body["area"] = area
    header_s = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    payload["header"] = header_s
    settings = payload.setdefault("settings", {})
    if isinstance(settings, dict):
        settings["headerType"] = "TXT"
    payload["params"] = [
        {
            "name": 0,
            "title": 0,
            "txt": "",
            "json": header_s,
            "type": "json",
            "value": body,
        }
    ]


def set_gift_panel_backpack_params(
    payload: dict[str, Any],
    *,
    user_id: str,
    room_id: str | None = None,
    area: str = "MENA",
    clear_hash: bool = False,
    service_url: str | None = None,
) -> None:
    user_id = str(user_id).strip()
    area = str(area or "MENA").strip().upper()
    if not user_id:
        raise ValueError("user_id 不能为空")

    body: dict[str, Any] = {}
    params = payload.get("params")
    if isinstance(params, list) and params:
        first = params[0]
        if isinstance(first, dict) and isinstance(first.get("value"), dict):
            body = dict(first["value"])
    if not body:
        raise ValueError("礼物面板背包 payload 缺少 params[0].value")

    body["userId"] = user_id
    body["uid"] = user_id
    body["area"] = area
    if room_id:
        body["roomId"] = str(room_id).strip()
    if clear_hash:
        body.pop("giftListHash", None)

    header_s = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    payload["header"] = header_s
    if service_url:
        payload["url"] = str(service_url).strip()
    settings = payload.setdefault("settings", {})
    if isinstance(settings, dict):
        settings["headerType"] = "TXT"
    payload["params"] = [
        {
            "name": 0,
            "title": 0,
            "txt": "",
            "json": header_s,
            "type": "json",
            "value": body,
        }
    ]


def set_treasure_hunter_prize_draw_params(
    payload: dict[str, Any],
    *,
    user_id: str,
    card_id: str,
) -> None:
    """treasure-hunter-stage prizeDraw：探索翻牌抽奖。"""
    user_id = str(user_id).strip()
    card_id = str(card_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    if not card_id:
        raise ValueError("card_id 不能为空")
    parts = card_id.split("_", 1)
    if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
        raise ValueError("card_id 格式须为 {轮次}_{10xx}，如 14_1002、15_1033")
    slot = int(parts[1])
    if slot < 1001 or slot > 1036:
        raise ValueError("card_id 格子段须为 1001~1036（6×6 共 36 格）")

    body: dict[str, Any] = {}
    params = payload.get("params")
    if isinstance(params, list) and params:
        first = params[0]
        if isinstance(first, dict) and isinstance(first.get("value"), dict):
            body = dict(first["value"])
    if not body:
        raise ValueError("宝藏猎人-翻牌抽奖 payload 缺少 params[0].value")

    body["userId"] = user_id
    body["uid"] = user_id
    body["_uid_"] = user_id
    body["cardId"] = card_id
    header_s = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    payload["header"] = header_s
    settings = payload.setdefault("settings", {})
    if isinstance(settings, dict):
        settings["headerType"] = "TXT"
    payload["params"] = [
        {
            "name": 0,
            "title": 0,
            "txt": "",
            "json": header_s,
            "type": "json",
            "value": body,
        }
    ]


def set_family_pk_page_params(
    payload: dict[str, Any],
    *,
    user_id: str,
    date: str,
    area: str = "MENA",
) -> None:
    user_id = str(user_id).strip()
    date = str(date).strip()
    area = str(area or "MENA").strip().upper()
    if not user_id:
        raise ValueError("user_id 不能为空")
    if not date:
        raise ValueError("date 不能为空")

    body: dict[str, Any] = {}
    params = payload.get("params")
    if isinstance(params, list) and params:
        first = params[0]
        if isinstance(first, dict) and isinstance(first.get("value"), dict):
            body = dict(first["value"])
    if not body:
        raise ValueError("家族PK-请求页面 payload 缺少 params[0].value")

    body["userId"] = user_id
    body["uid"] = user_id
    body["_uid_"] = user_id
    body["date"] = date
    body["area"] = area
    header_s = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    payload["header"] = header_s
    settings = payload.setdefault("settings", {})
    if isinstance(settings, dict):
        settings["headerType"] = "TXT"
    payload["params"] = [
        {
            "name": 0,
            "title": 0,
            "txt": "",
            "json": header_s,
            "type": "json",
            "value": body,
        }
    ]


def set_pk_atm_match_reward_detail_params(
    payload: dict[str, Any],
    *,
    user_id: str,
    room_id: str,
    pk_id: str,
    area: str = "MENA",
) -> None:
    user_id = str(user_id).strip()
    room_id = str(room_id).strip()
    pk_id = str(pk_id).strip()
    area = str(area or "MENA").strip().upper()
    if not user_id or not room_id or not pk_id:
        raise ValueError("user_id / room_id / pk_id 均不能为空")

    body: dict[str, Any] = {}
    params = payload.get("params")
    if isinstance(params, list) and params:
        first = params[0]
        if isinstance(first, dict) and isinstance(first.get("value"), dict):
            body = dict(first["value"])
    if not body:
        raise ValueError("PK提款机-PK结束返钻弹窗 payload 缺少 params[0].value")

    body["userId"] = user_id
    body["uid"] = user_id
    body["roomId"] = room_id
    body["pkId"] = pk_id
    body["area"] = area
    header_s = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    payload["header"] = header_s
    settings = payload.setdefault("settings", {})
    if isinstance(settings, dict):
        settings["headerType"] = "TXT"
    payload["params"] = [
        {
            "name": 0,
            "title": 0,
            "txt": "",
            "json": header_s,
            "type": "json",
            "value": body,
        }
    ]


def set_pk_atm_withdraw_rank_params(
    payload: dict[str, Any],
    *,
    user_id: str,
    cycle: str = "1",
    area: str = "MENA",
) -> None:
    user_id = str(user_id).strip()
    cycle = str(cycle or "1").strip()
    area = str(area or "MENA").strip().upper()
    if not user_id:
        raise ValueError("user_id 不能为空")

    body: dict[str, Any] = {}
    params = payload.get("params")
    if isinstance(params, list) and params:
        first = params[0]
        if isinstance(first, dict) and isinstance(first.get("value"), dict):
            body = dict(first["value"])
    if not body:
        raise ValueError("PK提款机-提款排名 payload 缺少 params[0].value")

    body["userId"] = user_id
    body["uid"] = user_id
    body["cycle"] = cycle
    body["area"] = area
    header_s = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    payload["header"] = header_s
    settings = payload.setdefault("settings", {})
    if isinstance(settings, dict):
        settings["headerType"] = "TXT"
    payload["params"] = [
        {
            "name": 0,
            "title": 0,
            "txt": "",
            "json": header_s,
            "type": "json",
            "value": body,
        }
    ]


def set_family_delete_params(payload: dict[str, Any], family_id: str, owner_user_id: str) -> None:
    family_id = str(family_id).strip()
    owner_user_id = str(owner_user_id).strip()
    if not family_id:
        raise ValueError("family_id 不能为空")
    if not owner_user_id:
        raise ValueError("owner_user_id 不能为空")
    body = {"familyId": family_id, "userId": owner_user_id}
    header = {"userId": owner_user_id}
    payload["header"] = json.dumps(header, ensure_ascii=False, separators=(",", ":"))
    settings = payload.setdefault("settings", {})
    if isinstance(settings, dict):
        settings["headerType"] = "KV"
    payload["params"] = [
        {
            "name": 0,
            "title": "",
            "txt": "",
            "json": json.dumps(body, ensure_ascii=False, separators=(",", ":")),
            "type": "json",
            "value": body,
        }
    ]


FAMILY_FUND_TIERS = frozenset({"A", "B", "C"})
FAMILY_MEMBER_FUND_API_SCALE = 2


def family_member_fund_api_value(contrib: int) -> str:
    if contrib <= 0:
        raise ValueError("family_member_fund_contrib 必须为正整数")
    return str(contrib * FAMILY_MEMBER_FUND_API_SCALE)


def set_family_member_fund_contrib_params(
    payload: dict[str, Any],
    family_id: str,
    week_key: str,
    user_contributions: dict[str, int],
) -> None:
    family_id = str(family_id).strip()
    if not family_id:
        raise ValueError("family_id 不能为空")
    week_key = str(week_key).strip()
    if not week_key.endswith("-week"):
        raise ValueError(f"week_key 格式无效: {week_key}，应为 YYYYMMDD-week")
    if not user_contributions:
        raise ValueError("user_contributions 不能为空")
    api_map = {
        str(user_id).strip(): family_member_fund_api_value(contrib)
        for user_id, contrib in user_contributions.items()
        if str(user_id).strip()
    }
    if not api_map:
        raise ValueError("user_contributions 不能为空")
    payload["params"] = [
        _param("参数1", "1", family_id, ptype="string", txt=family_id),
        _param("参数2", "2", week_key, ptype="string", txt=week_key),
        _param(
            "参数3",
            "3",
            api_map,
            ptype="json",
            txt=api_map,
            json_str=json.dumps(api_map, ensure_ascii=False, separators=(",", ":")),
        ),
    ]


def set_family_fund_tier_params(
    payload: dict[str, Any],
    family_ids: str | list[str],
    tier: str,
    *,
    flag: int = 0,
) -> None:
    if isinstance(family_ids, str):
        ids = [item.strip() for item in family_ids.split(",") if item.strip()]
    else:
        ids = [str(item).strip() for item in family_ids if str(item).strip()]
    if not ids:
        raise ValueError("family_ids 不能为空")
    tier = str(tier).strip().upper()
    if tier not in FAMILY_FUND_TIERS:
        raise ValueError(f"family_fund_tier 无效: {tier}，支持: {sorted(FAMILY_FUND_TIERS)}")
    payload["params"] = [
        json_array_param(ids),
        _param("参数2", "2", tier, ptype="string", txt=tier),
        _param("参数3", "3", str(flag), ptype="int", txt=str(flag)),
    ]


def set_backdoor_execute_expr(payload: dict[str, Any], expr: str) -> None:
    expr = str(expr).strip()
    if not expr:
        raise ValueError("backdoor expr 不能为空")
    payload["params"] = [string_param(expr)]


def build_game_exp_add_expr(user_id: str, amount: int) -> str:
    uid = str(user_id).strip()
    amt = int(amount)
    if not uid:
        raise ValueError("userId 不能为空")
    if amt <= 0:
        raise ValueError("游戏经验 bettingAmount 须 > 0")
    return (
        'reqClass = Class.forName("com.immomo.voga.mts.user.api.req.gamelevel.GameLevelUpdateReq");\n'
        "req = reqClass.newInstance();\n"
        f'req.setUserId("{uid}");\n'
        f"req.setBettingAmount({amt});\n"
        'context.getBean("gameLevelMoaServiceImpl").gameLevelUpdate(req);\n'
        f'return context.getBean("gameLevelDao").getGameLevel("{uid}");'
    )


def build_game_level_target_expr(user_id: str, target_level: int) -> str:
    uid = str(user_id).strip()
    target = int(target_level)
    if not uid:
        raise ValueError("userId 不能为空")
    if target < 1 or target > 21:
        raise ValueError("目标游戏等级须在 1-21")
    return (
        f'String uid="{uid}";\n'
        f"int target={target};\n"
        'com.immomo.voga.mts.user.service.gamelevel.GameLevelBaseService base='
        'context.getBean("gameLevelBaseService");\n'
        "long lo=0L, hi=100000000000L;\n"
        "while (lo < hi) {\n"
        "  long mid = (lo + hi) / 2L;\n"
        "  if (base.calcLevel(mid) < target) lo = mid + 1L;\n"
        "  else hi = mid;\n"
        "}\n"
        "long needScore = lo;\n"
        "long cur = 0L;\n"
        'model = context.getBean("gameLevelDao").getGameLevel(uid);\n'
        "if (model != null) cur = model.getScore();\n"
        "long delta = needScore - cur;\n"
        'if (delta <= 0L) return context.getBean("gameLevelDao").getGameLevel(uid);\n'
        "if (delta > 2147483647L) delta = 2147483647L;\n"
        'reqClass = Class.forName("com.immomo.voga.mts.user.api.req.gamelevel.GameLevelUpdateReq");\n'
        "req = reqClass.newInstance();\n"
        "req.setUserId(uid);\n"
        "req.setBettingAmount((int)delta);\n"
        'context.getBean("gameLevelMoaServiceImpl").gameLevelUpdate(req);\n'
        'return context.getBean("gameLevelDao").getGameLevel(uid);'
    )


def set_vip_del_params(payload: dict[str, Any], user_id: str) -> None:
    user_id = str(user_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    payload["params"] = [string_param(user_id)]


def set_vip_try_dispatch_params(
    payload: dict[str, Any],
    user_id: str,
    try_level: int,
    duration_seconds: int,
) -> None:
    user_id = str(user_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    if try_level < 1 or try_level > 10:
        raise ValueError("vip_try_level 必须在 1-10 之间")
    if duration_seconds < 1:
        raise ValueError("vip_try_duration_seconds 必须为正整数")
    payload["method"] = "dispatchTryVip"
    payload["params"] = three_params(user_id, try_level, duration_seconds)


def set_room_downgrade_level_params(payload: dict[str, Any], room_id: str, level: int) -> None:
    room_id = str(room_id).strip()
    if not room_id:
        raise ValueError("room_id 不能为空")
    if level < 1:
        raise ValueError("room_set_level 必须为正整数")
    payload["url"] = "/service/room/internal/room-test-stage"
    payload["method"] = "downgradeRoomLevelForTest"
    payload["params"] = two_params(room_id, level, second_type="int")


def set_custom_gift_reset_expire_params(payload: dict[str, Any], user_id: str) -> None:
    user_id = str(user_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    payload["url"] = "/service/voga-components/gateway/custom-gift-stage"
    payload["method"] = "resetExpireTime"
    payload["params"] = [string_param(user_id)]


def custom_gift_rank_defaults() -> dict[str, Any]:
    return section_defaults(
        "custom_gift_rank",
        {
            "defaultUserId": "100493343",
            "defaultPeriod": "PRE",
            "defaultArea": "MENA",
            "headerTemplate": {},
        },
    )


def _indexed_param(name: int, value: Any, *, ptype: str, json_str: str = "") -> dict[str, Any]:
    display = str(value)
    return {
        "title": "",
        "name": name,
        "txt": display,
        "json": json_str,
        "type": ptype,
        "value": display if ptype in ("long", "int") else value,
    }


def build_custom_gift_rank_header(*, user_id: str, area: str) -> str:
    user_id = str(user_id).strip()
    area = str(area).strip().upper()
    if not user_id:
        raise ValueError("user_id 不能为空")
    if not area:
        raise ValueError("area 不能为空")

    defaults = custom_gift_rank_defaults()
    template = defaults.get("headerTemplate")
    if not isinstance(template, dict):
        template = {}

    header = dict(template)
    header["localTime"] = int(time.time() * 1000)
    header["uid"] = user_id
    header["userId"] = user_id
    header["area"] = area
    if "mmuid" not in header and "deviceId" in header:
        header["mmuid"] = header["deviceId"]
    return json.dumps(header, ensure_ascii=False, separators=(",", ": "))


def set_custom_gift_rank_active_params(
    payload: dict[str, Any],
    *,
    period: str,
    area: str,
    gift_id: str,
    active_value: int,
    user_id: str,
) -> None:
    period = str(period).strip().upper()
    area = str(area).strip().upper()
    gift_id = str(gift_id).strip()
    user_id = str(user_id).strip()

    if period not in CUSTOM_GIFT_RANK_PERIODS:
        raise ValueError(f"period 必须是 {sorted(CUSTOM_GIFT_RANK_PERIODS)} 之一")
    if not area:
        raise ValueError("area 不能为空")
    if not gift_id:
        raise ValueError("gift_id 不能为空")
    if active_value <= 0:
        raise ValueError("active_value 必须为正整数")
    if not user_id:
        raise ValueError("user_id 不能为空")

    header_str = build_custom_gift_rank_header(user_id=user_id, area=area)
    payload["url"] = "/service/room/internal/room-rank-list-stage"
    payload["method"] = "mockCustomGiftRankData"
    payload["header"] = header_str
    payload["params"] = [
        _indexed_param(0, period, ptype="string", json_str=header_str),
        _indexed_param(1, area, ptype="string"),
        _indexed_param(2, gift_id, ptype="string"),
        _indexed_param(3, active_value, ptype="long"),
    ]


def set_custom_gift_rank_delete_params(
    payload: dict[str, Any],
    *,
    area: str,
    gift_id: str,
) -> None:
    area = str(area).strip().upper()
    gift_id = str(gift_id).strip()
    if not area:
        raise ValueError("area 不能为空")
    if not gift_id:
        raise ValueError("gift_id 不能为空")

    payload["url"] = "/service/room/internal/room-rank-list-stage"
    payload["method"] = "delCustomGiftRankData"
    payload["header"] = ""
    payload["params"] = [
        _indexed_param(0, area, ptype="string"),
        _indexed_param(1, gift_id, ptype="string"),
    ]


def set_id_auth_params(payload: dict[str, Any], user_id: str) -> None:
    user_id = str(user_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    payload["params"] = [json_param({"userId": user_id})]


def set_id_auth_reset_expire_params(payload: dict[str, Any], user_id: str, expire_ms: int) -> None:
    user_id = str(user_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    if expire_ms <= 0:
        raise ValueError("expire_ms 必须为正整数（毫秒时间戳）")
    payload["params"] = two_params(user_id, expire_ms)


def set_id_auth_delete_person_params(payload: dict[str, Any], user_id: str) -> None:
    user_id = str(user_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    payload["params"] = [string_param(user_id)]


def set_id_auth_del_relation_by_scene_params(
    payload: dict[str, Any],
    user_id: str,
    scene: str,
) -> None:
    user_id = str(user_id).strip()
    scene = str(scene).strip().upper()
    if not user_id:
        raise ValueError("user_id 不能为空")
    if scene not in ("DEALER", "ANCHOR"):
        raise ValueError("scene 须为 DEALER（币商）或 ANCHOR（普通/主播）")
    payload["params"] = two_params(user_id, scene, second_type="string")


def diamond_provide_defaults() -> dict[str, str]:
    return section_defaults(
        "diamond_provide",
        {
            "activityId": "2005000496",
            "taskId": "2005000497",
            "signKey": "189ad0ec4e41438abf29e2f2874d94eb",
            "outOrderIdPrefix": "system",
            "maxNum": 100_000_000,
        },
    )


def diamond_provide_max_num() -> int:
    raw = diamond_provide_defaults().get("maxNum", 100_000_000)
    return int(raw)


def query_login_status_defaults() -> dict[str, Any]:
    return section_defaults(
        "query_login_status",
        {
            "appId": 2005,
            "loginType": "MOBILE",
            "areaCode": "86",
        },
    )


def set_query_login_status_params(
    payload: dict[str, Any],
    *,
    area_code: str,
    mobile: str,
    app_id: int | None = None,
    login_type: str | None = None,
) -> None:
    area_code = str(area_code).strip().lstrip("+")
    mobile = str(mobile).strip()
    if not area_code:
        raise ValueError("area_code 不能为空")
    if not mobile:
        raise ValueError("mobile 不能为空")

    defaults = query_login_status_defaults()
    value = {
        "loginType": login_type or str(defaults["loginType"]),
        "areaCode": area_code,
        "thirdUid": mobile,
        "appId": int(app_id if app_id is not None else defaults["appId"]),
    }
    payload["params"] = [json_param(value)]


def set_change_user_area_params(payload: dict[str, Any], user_id: str, area_code: str) -> None:
    user_id = str(user_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    area_code = str(area_code).strip().upper()
    if not area_code:
        raise ValueError("area_code 不能为空")
    payload["params"] = two_params(user_id, area_code, second_type="string")


def set_diamond_query_params(payload: dict[str, Any], user_id: str) -> None:
    user_id = str(user_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    payload["params"] = [string_param(user_id)]


def set_diamond_provide_params(payload: dict[str, Any], user_id: str, num: int) -> None:
    user_id = str(user_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    if num <= 0:
        raise ValueError("num 必须为正整数（钻石数量）")
    max_num = diamond_provide_max_num()
    if num > max_num:
        raise ValueError(f"单次发放钻石数量不能超过 {max_num}（1亿）")

    defaults = diamond_provide_defaults()
    value = {
        "userId": user_id,
        "num": num,
        "activityId": defaults["activityId"],
        "taskId": defaults["taskId"],
        "outOrderId": random_five_digit_out_order_id(defaults["outOrderIdPrefix"]),
        "signKey": defaults["signKey"],
    }
    payload["params"] = [json_param(value)]


def package_gift_defaults() -> dict[str, Any]:
    default_gifts = [
        {"baseProductId": "2005001272", "productNum": 100},
        {"baseProductId": "2005001282", "productNum": 100},
    ]
    return section_defaults(
        "package_gift",
        {
            "outOrderIdPrefix": "PACKAGE_GIFT",
            "outOrderIdMiddle": "100328136",
            "category": "2005000189",
            "source": 2005001287,
            "signKey": "76b26f6deb1e4851b728e3b0770629db",
            "realFee": "0",
            "expireSeconds": 86339,
            "giftDetails": default_gifts,
        },
    )


def build_package_gift_request_value(
    user_id: str,
    *,
    give_user_id: str = "",
    base_product_id: str | None = None,
    product_num: int | None = None,
    out_order_id: str | None = None,
) -> dict[str, Any]:
    user_id = str(user_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")

    defaults = package_gift_defaults()
    gift_details: list[dict[str, Any]] = []

    if base_product_id is not None and str(base_product_id).strip():
        num = product_num if product_num is not None else 1
        try:
            num_int = int(num)
        except (TypeError, ValueError) as e:
            raise ValueError(f"gift productNum 无效: {num}") from e
        if num_int <= 0:
            raise ValueError("gift productNum 必须为正整数")
        gift_details.append({"baseProductId": str(base_product_id).strip(), "productNum": num_int})
    else:
        for item in defaults["giftDetails"]:
            if not isinstance(item, dict) or item.get("baseProductId") is None:
                continue
            num = product_num if product_num is not None else item.get("productNum", 100)
            try:
                num_int = int(num)
            except (TypeError, ValueError) as e:
                raise ValueError(f"gift productNum 无效: {num}") from e
            if num_int <= 0:
                raise ValueError("gift productNum 必须为正整数")
            gift_details.append({"baseProductId": str(item["baseProductId"]), "productNum": num_int})

    if not gift_details:
        raise ValueError("package_gift.giftDetails 配置为空或无效")

    return {
        "userId": user_id,
        "giveUserId": str(give_user_id or "").strip(),
        "outOrderId": out_order_id
        or random_package_gift_out_order_id(
            str(defaults["outOrderIdPrefix"]),
            str(defaults["outOrderIdMiddle"]),
        ),
        "category": str(defaults["category"]),
        "source": int(defaults["source"]),
        "giftDetails": gift_details,
        "realFee": str(defaults["realFee"]),
        "expireSeconds": int(defaults["expireSeconds"]),
        "signKey": str(defaults["signKey"]),
    }


def set_package_gift_params(
    payload: dict[str, Any],
    user_id: str,
    *,
    product_num: int | None = None,
    give_user_id: str = "",
    base_product_id: str | None = None,
) -> None:
    value = build_package_gift_request_value(
        user_id,
        give_user_id=give_user_id,
        base_product_id=base_product_id,
        product_num=product_num,
    )
    payload["params"] = [json_param(value)]


ANNIVERSARY_EGG_DEFAULT_BATCH = 10


def resolve_anniversary_egg_batch_count(
    *,
    remaining: int | None = None,
    explicit_count: int | None = None,
) -> int:
    """默认一次砸蛋数量：剩余 >10 → 10；剩余 ≤10 → 剩余次数。

    显式传入 explicit_count 时按其值。
    未传剩余次数时，默认按一次砸 10 个（仅日志期望值；实际次数以返回值/剩余差值为准）。
    """
    if explicit_count is not None:
        count = int(explicit_count)
        if count <= 0:
            raise ValueError("anniversary_egg smashCount 须为正整数")
        return count
    if remaining is not None:
        left = int(remaining)
        if left <= 0:
            raise ValueError("剩余砸蛋次数为 0，无法砸蛋")
        return min(ANNIVERSARY_EGG_DEFAULT_BATCH, left)
    return ANNIVERSARY_EGG_DEFAULT_BATCH


def anniversary_egg_batch_calls_for_target(target_eggs: int) -> int:
    """按目标砸蛋总数估算需调用 smashEgg 的次数（每次最多 DEFAULT_BATCH）。"""
    target = int(target_eggs)
    if target <= 0:
        raise ValueError("anniversary_egg smashCount 须为正整数")
    return (target + ANNIVERSARY_EGG_DEFAULT_BATCH - 1) // ANNIVERSARY_EGG_DEFAULT_BATCH


def set_anniversary_egg_smash_params(
    payload: dict[str, Any],
    *,
    user_id: str,
    room_id: str,
    smash_count: int | None = None,
    remaining: int | None = None,
    lang: str = "en",
) -> None:
    """year3GiftService.smashEgg(userId, roomId, lang)。

    房间应传用户自己的房间；本次砸蛋次数以接口返回 / 剩余次数差值为准。
    """
    user_id = str(user_id).strip()
    room_id = str(room_id).strip()
    lang = str(lang or "en").strip() or "en"
    if not user_id:
        raise ValueError("anniversary_egg userId 不能为空")
    if not room_id:
        raise ValueError("anniversary_egg roomId 不能为空（默认取 Admin 自己的房间）")
    batch = resolve_anniversary_egg_batch_count(
        remaining=remaining,
        explicit_count=smash_count,
    )
    expr = (
        f'return context.getBean("year3GiftService")'
        f'.smashEgg("{user_id}","{room_id}","{lang}");'
    )
    payload["url"] = "/service/voga-mts-vas-backdoor"
    payload["method"] = "execute"
    payload["params"] = [string_param(expr)]
    payload["_anniversaryEggBatch"] = batch


def set_room_online_params(payload: dict[str, Any], room_id: str, entry_limit: int, auto_mic: int) -> None:
    room_id = str(room_id).strip()
    if not room_id:
        raise ValueError("room_id 不能为空")
    if entry_limit < 0:
        raise ValueError("entry_limit 不能为负数")
    if auto_mic < 0:
        raise ValueError("auto_mic 不能为负数")
    payload["params"] = [
        _param("参数1", "1", room_id, ptype="string", txt=room_id),
        _param("参数2", "2", str(entry_limit), ptype="int", txt=str(entry_limit)),
        _param("参数3", "3", str(auto_mic), ptype="int", txt=str(auto_mic)),
        _param("参数4", "4", "", ptype="string", txt=""),
    ]


def set_room_bot_params(payload: dict[str, Any], room_id: str, total_bots: int, on_mic_bots: int) -> None:
    room_id = str(room_id).strip()
    if not room_id:
        raise ValueError("room_id 不能为空")
    if total_bots <= 0:
        raise ValueError("total_bots 必须为正整数")
    if on_mic_bots < 0:
        raise ValueError("on_mic_bots 不能为负数")
    if on_mic_bots > total_bots:
        raise ValueError("on_mic_bots 不能大于 total_bots")
    payload["params"] = three_params(room_id, total_bots, on_mic_bots)


def set_room_member_lv_params(payload: dict[str, Any], room_id: str, user_id: str, exp_delta: int) -> None:
    room_id = str(room_id).strip()
    user_id = str(user_id).strip()
    if not room_id:
        raise ValueError("room_id 不能为空")
    if not user_id:
        raise ValueError("user_id 不能为空")
    if exp_delta < 0:
        raise ValueError("exp_delta 不能为负数")
    payload["params"] = [
        _param("参数1", "1", room_id, ptype="string", txt=room_id),
        _param("参数2", "2", user_id, ptype="string", txt=user_id),
        _param("参数3", "3", str(exp_delta), ptype="int", txt=str(exp_delta)),
    ]


def normalize_cp_pair_key(uid_a: str, uid_b: str) -> str:
    a = int(str(uid_a).strip())
    b = int(str(uid_b).strip())
    small, large = (a, b) if a < b else (b, a)
    return f"{small}-{large}"


def parse_cp_pair_keys(raw: str) -> list[str]:
    text = str(raw).strip()
    if not text:
        raise ValueError("cp-pairs 不能为空")
    keys: list[str] = []
    for part in text.split(","):
        key = part.strip()
        if not key:
            continue
        if "-" not in key:
            raise ValueError(f"CP 对格式错误（应为小uid-大uid）: {key}")
        left, right = key.split("-", 1)
        keys.append(normalize_cp_pair_key(left, right))
    if not keys:
        raise ValueError("cp-pairs 不能为空")
    return keys


def set_cp_ferris_wheel_tier_params(payload: dict[str, Any], tier: int, pair_keys: list[str]) -> None:
    if tier < 1 or tier > 5:
        raise ValueError("cp-ferris-tier 必须在 1–5 之间（1=D、2=C、3=B、4=A、5=S）")
    if not pair_keys:
        raise ValueError("cp-pairs 不能为空")
    cp_json = json.dumps(pair_keys, ensure_ascii=False, separators=(",", ":"))
    payload["params"] = [
        _param("参数1", "1", str(tier), ptype="string", txt=str(tier)),
        _param("参数2", "2", pair_keys, ptype="json", txt=pair_keys, json_str=cp_json),
    ]


def set_cp_ferris_wheel_area_params(payload: dict[str, Any], area: str) -> None:
    area_code = str(area).strip().upper()
    if not area_code:
        raise ValueError("cp-ferris-area 不能为空")
    payload["params"] = [_param("参数1", "1", area_code, ptype="string", txt=area_code)]


def user_prop_query_defaults() -> dict[str, Any]:
    return section_defaults("user_prop_query", {"appId": 2005, "lang": "en"})


def set_user_app_language_params(
    payload: dict[str, Any],
    *,
    user_id: str,
    lang: str = "en",
) -> None:
    user_id = str(user_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    value = {"userId": user_id, "lang": str(lang or "en")}
    payload["params"] = [json_param(value)]


def set_user_prop_query_params(
    payload: dict[str, Any],
    *,
    user_id: str,
    prop_type_code: str,
    lang: str | None = None,
    app_id: int | None = None,
) -> None:
    user_id = str(user_id).strip()
    prop_type_code = str(prop_type_code).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    if not prop_type_code:
        raise ValueError("prop_type_code 不能为空")
    defaults = user_prop_query_defaults()
    value = {
        "appId": int(app_id if app_id is not None else defaults.get("appId", 2005)),
        "userId": user_id,
        "propTypeCode": prop_type_code,
        "lang": str(lang or defaults.get("lang", "en")),
    }
    payload["params"] = [json_param(value)]


def set_user_prop_wear_params(
    payload: dict[str, Any],
    *,
    user_id: str,
    prop_id: str,
    wear_state: int = 1,
    lang: str | None = None,
    app_id: int | None = None,
) -> None:
    user_id = str(user_id).strip()
    prop_id = str(prop_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    if not prop_id:
        raise ValueError("prop_id 不能为空")
    wear = int(wear_state)
    if wear not in (0, 1):
        raise ValueError("wear_state 须为 0（卸下）或 1（佩戴）")
    defaults = user_prop_query_defaults()
    value = {
        "appId": int(app_id if app_id is not None else defaults.get("appId", 2005)),
        "userId": user_id,
        "propId": prop_id,
        "wearState": wear,
        "lang": str(lang or defaults.get("lang", "en")),
    }
    payload["params"] = [json_param(value)]


def set_user_follow_params(
    payload: dict[str, Any],
    uid: str,
    remote_uid: str,
    *,
    relation_type: int = 1,
) -> None:
    uid = str(uid).strip()
    remote_uid = str(remote_uid).strip()
    if not uid:
        raise ValueError("uid 不能为空")
    if not remote_uid:
        raise ValueError("remoteUid 不能为空")
    if relation_type != 1:
        raise ValueError("relationType 目前仅支持 1（关注）")
    body = {"uid": uid, "remoteUid": remote_uid, "relationType": relation_type}
    payload["url"] = "/service/voga-mts-user-relation-stage"
    payload["method"] = "addUserRelation"
    payload["params"] = [
        json_param(body),
        _param("参数2", "2", "", ptype="string", txt=""),
    ]


def set_feed_publish_params(
    payload: dict[str, Any],
    user_id: str,
    text: str,
    *,
    scope: str = "",
    source: str = "discover",
    area: str = "MENA",
    lang: str = "en",
    os_name: str = "android",
    original_feed_id: str | None = None,
    topic_id: str | None = None,
) -> None:
    uid = str(user_id).strip()
    content = str(text).strip()
    original_id = str(original_feed_id or "").strip()
    if not uid:
        raise ValueError("userId 不能为空")
    if not content and not original_id:
        raise ValueError("发动态须提供 --feed-publish-text 或 --feed-publish-original-feed-id")
    body: dict[str, Any] = {
        "appId": 2005,
        "area": str(area or "MENA").strip() or "MENA",
        "lang": str(lang or "en").strip() or "en",
        "os": str(os_name or "android").strip() or "android",
        "source": str(source or "discover").strip() or "discover",
        "userId": uid,
        "scope": str(scope or "").strip(),
    }
    if original_id:
        body["originalFeedId"] = original_id
    if content:
        body["texts"] = json.dumps([{"text": content, "type": "1"}], ensure_ascii=False)
    tid = str(topic_id or "").strip()
    if tid:
        body["topicId"] = tid
    payload["url"] = "/service/feed/external/feed-stage"
    payload["method"] = "publishFeed"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def set_room_channel_message_params(
    payload: dict[str, Any],
    user_id: str,
    room_id: str,
    text: str,
    *,
    event_id: str = "816",
    source: str = "0",
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "android",
    country: str = "SG",
) -> None:
    uid = str(user_id).strip()
    rid = str(room_id).strip()
    content = str(text).strip()
    if not uid:
        raise ValueError("userId 不能为空")
    if not rid:
        raise ValueError("roomId 不能为空")
    if not content:
        raise ValueError("公屏文案不能为空")
    body: dict[str, Any] = {
        "userId": uid,
        "roomId": rid,
        "eventId": str(event_id or "816").strip() or "816",
        "json": json.dumps({"content": content}, ensure_ascii=False),
        "source": str(source or "0").strip() or "0",
        "lang": str(lang or "en").strip() or "en",
        "area": str(area or "MENA").strip() or "MENA",
        "appId": "2005",
        "osType": str(os_name or "android").strip() or "android",
        "os": str(os_name or "android").strip() or "android",
        "channelKey": "primary",
        "country": str(country or "SG").strip() or "SG",
    }
    payload["url"] = "/service/yaahlan/room/external/room-im-api"
    payload["method"] = "sendChannelMessage"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def set_room_dismiss_params(
    payload: dict[str, Any],
    user_id: str,
    room_id: str,
    *,
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "android",
) -> None:
    uid = str(user_id).strip()
    rid = str(room_id).strip()
    if not uid:
        raise ValueError("userId 不能为空")
    if not rid:
        raise ValueError("roomId 不能为空")
    body: dict[str, Any] = {
        "userId": uid,
        "roomId": rid,
        "lang": str(lang or "en").strip() or "en",
        "area": str(area or "MENA").strip() or "MENA",
        "appId": "2005",
        "osType": str(os_name or "android").strip() or "android",
        "os": str(os_name or "android").strip() or "android",
    }
    payload["url"] = "/service/room/external/room-behave-stage"
    payload["method"] = "dismissRoom"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    settings = payload.setdefault("settings", {})
    if isinstance(settings, dict):
        settings["headerType"] = "TXT"


def set_room_leave_seat_params(
    payload: dict[str, Any],
    user_id: str,
    room_id: str,
    *,
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "android",
    country: str = "B1",
) -> None:
    uid = str(user_id).strip()
    rid = str(room_id).strip()
    if not uid:
        raise ValueError("userId 不能为空")
    if not rid:
        raise ValueError("roomId 不能为空")
    body: dict[str, Any] = {
        "userId": uid,
        "roomId": rid,
        "lang": str(lang or "en").strip() or "en",
        "area": str(area or "MENA").strip() or "MENA",
        "appId": "2005",
        "osType": str(os_name or "android").strip() or "android",
        "os": str(os_name or "android").strip() or "android",
        "channelKey": "primary",
        "country": str(country or "B1").strip() or "B1",
    }
    payload["url"] = "/service/room/external/room-seat-stage"
    payload["method"] = "leaveSeat"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def set_room_red_packet_send_params(
    payload: dict[str, Any],
    user_id: str,
    room_id: str,
    diamond_amount: int,
    count: int,
    *,
    target_type: int = 1,
    condition_type: int = 1,
    delay_second: int = 0,
    member_level: int = 0,
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "ios",
) -> None:
    uid = str(user_id).strip()
    rid = str(room_id).strip()
    if not uid:
        raise ValueError("userId 不能为空")
    if not rid:
        raise ValueError("roomId 不能为空")
    if diamond_amount <= 0:
        raise ValueError("diamondAmount 须为正整数")
    if count <= 0:
        raise ValueError("count 须为正整数")
    body: dict[str, Any] = {
        "userId": uid,
        "roomId": rid,
        "diamondAmount": int(diamond_amount),
        "count": int(count),
        "targetType": int(target_type),
        "conditionType": int(condition_type),
        "delaySecond": int(delay_second),
        "memberLevel": int(member_level),
        "lang": str(lang or "en").strip() or "en",
        "area": str(area or "MENA").strip() or "MENA",
        "appId": "2005",
        "osType": str(os_name or "ios").strip() or "ios",
        "os": str(os_name or "ios").strip() or "ios",
    }
    payload["url"] = "/service/room/external/room-share-stage"
    payload["method"] = "sendRedPacket"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def set_room_red_packet_claim_params(
    payload: dict[str, Any],
    user_id: str,
    room_id: str,
    packet_id: str,
    *,
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "ios",
) -> None:
    uid = str(user_id).strip()
    rid = str(room_id).strip()
    pid = str(packet_id).strip()
    if not uid:
        raise ValueError("userId 不能为空")
    if not rid:
        raise ValueError("roomId 不能为空")
    if not pid or pid == "<packetId>":
        raise ValueError("packetId 不能为空")
    body: dict[str, Any] = {
        "userId": uid,
        "roomId": rid,
        "packetId": pid,
        "lang": str(lang or "en").strip() or "en",
        "area": str(area or "MENA").strip() or "MENA",
        "appId": "2005",
        "osType": str(os_name or "ios").strip() or "ios",
        "os": str(os_name or "ios").strip() or "ios",
    }
    payload["url"] = "/service/room/external/room-share-stage"
    payload["method"] = "claimRedPacket"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def set_room_create_params(
    payload: dict[str, Any],
    user_id: str,
    *,
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "android",
    country: str = "B1",
) -> None:
    uid = str(user_id).strip()
    if not uid:
        raise ValueError("userId 不能为空")
    body: dict[str, Any] = {
        "userId": uid,
        "lang": str(lang or "en").strip() or "en",
        "area": str(area or "MENA").strip() or "MENA",
        "appId": "2005",
        "osType": str(os_name or "android").strip() or "android",
        "os": str(os_name or "android").strip() or "android",
        "channelKey": "primary",
        "country": str(country or "B1").strip() or "B1",
    }
    payload["url"] = "/service/room/external/room-profile-stage"
    payload["method"] = "getUserCreateRoom"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def _room_behave_enter_body(
    user_id: str,
    room_id: str,
    *,
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "android",
    country: str = "B1",
) -> dict[str, Any]:
    uid = str(user_id).strip()
    rid = str(room_id).strip()
    if not uid:
        raise ValueError("userId 不能为空")
    if not rid:
        raise ValueError("roomId 不能为空")
    return {
        "userId": uid,
        "roomId": rid,
        "lang": str(lang or "en").strip() or "en",
        "area": str(area or "MENA").strip() or "MENA",
        "appId": "2005",
        "osType": str(os_name or "android").strip() or "android",
        "os": str(os_name or "android").strip() or "android",
        "channelKey": "primary",
        "country": str(country or "B1").strip() or "B1",
    }


def set_room_enter_room_params(
    payload: dict[str, Any],
    user_id: str,
    room_id: str,
    *,
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "android",
    country: str = "B1",
) -> None:
    body = _room_behave_enter_body(
        user_id, room_id, lang=lang, area=area, os_name=os_name, country=country
    )
    payload["url"] = "/service/room/external/room-behave-stage"
    payload["method"] = "enterRoom"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def set_room_enter_room_basic_info_params(
    payload: dict[str, Any],
    user_id: str,
    room_id: str,
    *,
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "android",
    country: str = "B1",
) -> None:
    body = _room_behave_enter_body(
        user_id, room_id, lang=lang, area=area, os_name=os_name, country=country
    )
    payload["url"] = "/service/room/external/room-behave-stage"
    payload["method"] = "enterRoomBasicInfo"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def set_room_leave_room_params(
    payload: dict[str, Any],
    user_id: str,
    room_id: str,
    *,
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "android",
    country: str = "B1",
) -> None:
    body = _room_behave_enter_body(
        user_id, room_id, lang=lang, area=area, os_name=os_name, country=country
    )
    payload["url"] = "/service/room/external/room-behave-stage"
    payload["method"] = "leaveRoom"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def set_room_close_status_params(
    payload: dict[str, Any],
    user_id: str,
    room_id: str,
    status: str | int,
    *,
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "android",
    country: str = "B1",
) -> None:
    uid = str(user_id).strip()
    rid = str(room_id).strip()
    st = str(status).strip()
    if not uid:
        raise ValueError("userId 不能为空")
    if not rid:
        raise ValueError("roomId 不能为空")
    if st not in ("0", "1"):
        raise ValueError("status 须为 0（开启）或 1（关闭）")
    body: dict[str, Any] = {
        "userId": uid,
        "roomId": rid,
        "status": st,
        "lang": str(lang or "en").strip() or "en",
        "area": str(area or "MENA").strip() or "MENA",
        "appId": "2005",
        "osType": str(os_name or "android").strip() or "android",
        "os": str(os_name or "android").strip() or "android",
        "channelKey": "primary",
        "country": str(country or "B1").strip() or "B1",
    }
    payload["url"] = "/service/room/external/room-behave-stage"
    payload["method"] = "setCloseStatus"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def set_room_kick_user_params(
    payload: dict[str, Any],
    user_id: str,
    room_id: str,
    remote_user_id: str,
  *,
    kick_duration_hours: str = "1",
    source: str = "popup",
    req_source: str = "mini_profile",
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "android",
    country: str = "B1",
) -> None:
    uid = str(user_id).strip()
    rid = str(room_id).strip()
    remote = str(remote_user_id).strip()
    hours = str(kick_duration_hours).strip() or "1"
    if not uid:
        raise ValueError("userId 不能为空")
    if not rid:
        raise ValueError("roomId 不能为空")
    if not remote:
        raise ValueError("remoteUserId 不能为空")
    body: dict[str, Any] = {
        "userId": uid,
        "roomId": rid,
        "remoteUserId": remote,
        "kickDurationHours": hours,
        "source": str(source or "popup").strip() or "popup",
        "reqSource": str(req_source or "mini_profile").strip() or "mini_profile",
        "lang": str(lang or "en").strip() or "en",
        "area": str(area or "MENA").strip() or "MENA",
        "appId": "2005",
        "osType": str(os_name or "android").strip() or "android",
        "os": str(os_name or "android").strip() or "android",
        "channelKey": "primary",
        "country": str(country or "B1").strip() or "B1",
    }
    payload["url"] = "/service/room/external/room-behave-stage"
    payload["method"] = "kickOutOfRoom"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def set_room_blacklist_remove_params(
    payload: dict[str, Any],
    user_id: str,
    room_id: str,
    remote_user_id: str,
    *,
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "android",
    country: str = "B1",
) -> None:
    uid = str(user_id).strip()
    rid = str(room_id).strip()
    remote = str(remote_user_id).strip()
    if not uid:
        raise ValueError("userId 不能为空")
    if not rid:
        raise ValueError("roomId 不能为空")
    if not remote:
        raise ValueError("remoteUserId 不能为空")
    body: dict[str, Any] = {
        "userId": uid,
        "roomId": rid,
        "remoteUserId": remote,
        "lang": str(lang or "en").strip() or "en",
        "area": str(area or "MENA").strip() or "MENA",
        "appId": "2005",
        "osType": str(os_name or "android").strip() or "android",
        "os": str(os_name or "android").strip() or "android",
        "channelKey": "primary",
        "country": str(country or "B1").strip() or "B1",
    }
    payload["url"] = "/service/room/external/room-blacklist-stage"
    payload["method"] = "removeUserFromBlacklist"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def set_room_kick_out_list_params(
    payload: dict[str, Any],
    user_id: str,
    room_id: str,
    *,
    offset: int = 0,
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "android",
    country: str = "B1",
) -> None:
    uid = str(user_id).strip()
    rid = str(room_id).strip()
    if not uid:
        raise ValueError("userId 不能为空")
    if not rid:
        raise ValueError("roomId 不能为空")
    body: dict[str, Any] = {
        "userId": uid,
        "roomId": rid,
        "offset": int(offset),
        "lang": str(lang or "en").strip() or "en",
        "area": str(area or "MENA").strip() or "MENA",
        "appId": "2005",
        "osType": str(os_name or "android").strip() or "android",
        "os": str(os_name or "android").strip() or "android",
        "channelKey": "primary",
        "country": str(country or "B1").strip() or "B1",
    }
    payload["url"] = "/service/room/external/room-behave-stage"
    payload["method"] = "kickOutOfRoomUsers"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def set_room_kick_out_remove_params(
    payload: dict[str, Any],
    user_id: str,
    room_id: str,
    remote_user_id: str,
    *,
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "android",
    country: str = "B1",
) -> None:
    uid = str(user_id).strip()
    rid = str(room_id).strip()
    remote = str(remote_user_id).strip()
    if not uid:
        raise ValueError("userId 不能为空")
    if not rid:
        raise ValueError("roomId 不能为空")
    if not remote:
        raise ValueError("remoteUserId 不能为空")
    body: dict[str, Any] = {
        "userId": uid,
        "roomId": rid,
        "remoteUserId": remote,
        "lang": str(lang or "en").strip() or "en",
        "area": str(area or "MENA").strip() or "MENA",
        "appId": "2005",
        "osType": str(os_name or "android").strip() or "android",
        "os": str(os_name or "android").strip() or "android",
        "channelKey": "primary",
        "country": str(country or "B1").strip() or "B1",
    }
    payload["url"] = "/service/room/external/room-behave-stage"
    payload["method"] = "removeKickOutOfRoomUser"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def set_room_clear_room_msg_params(
    payload: dict[str, Any],
    user_id: str,
    room_id: str,
    *,
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "android",
    country: str = "B1",
) -> None:
    uid = str(user_id).strip()
    rid = str(room_id).strip()
    if not uid:
        raise ValueError("userId 不能为空")
    if not rid:
        raise ValueError("roomId 不能为空")
    body: dict[str, Any] = {
        "userId": uid,
        "roomId": rid,
        "lang": str(lang or "en").strip() or "en",
        "area": str(area or "MENA").strip() or "MENA",
        "appId": "2005",
        "osType": str(os_name or "android").strip() or "android",
        "os": str(os_name or "android").strip() or "android",
        "channelKey": "primary",
        "country": str(country or "B1").strip() or "B1",
    }
    payload["url"] = "/service/room/external/room-manage-stage"
    payload["method"] = "clearRoomMsg"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def set_room_apply_seat_params(
    payload: dict[str, Any],
    user_id: str,
    room_id: str,
    seat_id: str | int,
    *,
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "android",
    country: str = "B1",
) -> None:
    uid = str(user_id).strip()
    rid = str(room_id).strip()
    sid = str(seat_id).strip()
    if not uid:
        raise ValueError("userId 不能为空")
    if not rid:
        raise ValueError("roomId 不能为空")
    if not sid:
        raise ValueError("seatId 不能为空")
    body: dict[str, Any] = {
        "userId": uid,
        "roomId": rid,
        "seatId": sid,
        "lang": str(lang or "en").strip() or "en",
        "area": str(area or "MENA").strip() or "MENA",
        "appId": "2005",
        "osType": str(os_name or "android").strip() or "android",
        "os": str(os_name or "android").strip() or "android",
        "channelKey": "primary",
        "country": str(country or "B1").strip() or "B1",
    }
    payload["url"] = "/service/room/external/room-seat-stage"
    payload["method"] = "applySeat"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def set_room_channel_emote_params(
    payload: dict[str, Any],
    user_id: str,
    room_id: str,
    emote: dict[str, Any] | str | None = None,
    *,
    emote_name: str | None = None,
    event_id: str = "1831",
    source: str = "0",
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "android",
    country: str = "SG",
) -> None:
    uid = str(user_id).strip()
    rid = str(room_id).strip()
    if not uid:
        raise ValueError("userId 不能为空")
    if not rid:
        raise ValueError("roomId 不能为空")
    parsed_emote: dict[str, Any] | None = None
    if isinstance(emote, str) and emote.strip():
        parsed = json.loads(emote.strip())
        if not isinstance(parsed, dict):
            raise ValueError("emote 必须是 JSON object")
        parsed_emote = parsed
    elif isinstance(emote, dict) and emote:
        parsed_emote = emote
    preset = str(emote_name or "").strip().lower() or None
    if parsed_emote and str(parsed_emote.get("url") or "").strip() and str(parsed_emote.get("thumbnail") or "").strip():
        emote_obj = parsed_emote
    else:
        emote_obj = resolve_room_emote(name=preset or (parsed_emote or {}).get("name"), emote=parsed_emote)
    if not emote_obj:
        raise ValueError("emote 不能为空")
    emote_inner = json.dumps(emote_obj, ensure_ascii=False, separators=(",", ":"))
    body: dict[str, Any] = {
        "userId": uid,
        "roomId": rid,
        "eventId": str(event_id or "1831").strip() or "1831",
        "json": json.dumps({"emote": emote_inner}, ensure_ascii=False, separators=(",", ":")),
        "source": str(source or "0").strip() or "0",
        "lang": str(lang or "en").strip() or "en",
        "area": str(area or "MENA").strip() or "MENA",
        "appId": "2005",
        "osType": str(os_name or "android").strip() or "android",
        "os": str(os_name or "android").strip() or "android",
        "channelKey": "primary",
        "country": str(country or "SG").strip() or "SG",
    }
    payload["url"] = "/service/yaahlan/room/external/room-im-api"
    payload["method"] = "sendChannelMessage"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def set_room_channel_image_params(
    payload: dict[str, Any],
    user_id: str,
    room_id: str,
    image_url: str,
    *,
    event_id: str = "891",
    lang: str = "en",
    area: str = "MENA",
    os_name: str = "android",
    country: str = "SG",
) -> None:
    uid = str(user_id).strip()
    rid = str(room_id).strip()
    url = str(image_url).strip()
    if not uid:
        raise ValueError("userId 不能为空")
    if not rid:
        raise ValueError("roomId 不能为空")
    if not url:
        raise ValueError("imageUrl 不能为空")
    body: dict[str, Any] = {
        "userId": uid,
        "roomId": rid,
        "eventId": str(event_id or "891").strip() or "891",
        "imageUrl": url,
        "lang": str(lang or "en").strip() or "en",
        "area": str(area or "MENA").strip() or "MENA",
        "appId": "2005",
        "osType": str(os_name or "android").strip() or "android",
        "os": str(os_name or "android").strip() or "android",
        "channelKey": "primary",
        "country": str(country or "SG").strip() or "SG",
    }
    payload["url"] = "/service/yaahlan/room/external/room-im-api"
    payload["method"] = "roomSendImage"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


def set_feed_comment_params(
    payload: dict[str, Any],
    user_id: str,
    feed_id: str,
    content: str,
    *,
    source: str = "discover",
    area: str = "MENA",
    lang: str = "en",
    os_name: str = "android",
) -> None:
    uid = str(user_id).strip()
    fid = str(feed_id).strip()
    text = str(content).strip()
    if not uid:
        raise ValueError("userId 不能为空")
    if not fid:
        raise ValueError("feedId 不能为空")
    if not text:
        raise ValueError("content 不能为空")
    body = {
        "userId": uid,
        "uid": uid,
        "feedId": fid,
        "content": text,
        "source": str(source or "discover").strip() or "discover",
        "appId": "2005",
        "area": str(area or "MENA").strip() or "MENA",
        "lang": str(lang or "en").strip() or "en",
        "os": str(os_name or "android").strip() or "android",
        "osType": str(os_name or "android").strip() or "android",
    }
    payload["url"] = "/service/feed/external/feed-comment-stage"
    payload["method"] = "publishComment"
    payload["params"] = [json_param(body)]


def set_feed_like_feed_params(
    payload: dict[str, Any],
    user_id: str,
    feed_id: str,
    *,
    area: str = "MENA",
    lang: str = "en",
    os_name: str = "android",
) -> None:
    uid = str(user_id).strip()
    fid = str(feed_id).strip()
    if not uid:
        raise ValueError("userId 不能为空")
    if not fid:
        raise ValueError("feedId 不能为空")
    body = {
        "userId": uid,
        "uid": uid,
        "action": "LIKE_FEED",
        "contentId": fid,
        "appId": "2005",
        "area": str(area or "MENA").strip() or "MENA",
        "lang": str(lang or "en").strip() or "en",
        "os": str(os_name or "android").strip() or "android",
        "osType": str(os_name or "android").strip() or "android",
    }
    payload["url"] = "/service/feed/external/feed-interact-stage"
    payload["method"] = "likeContent"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))


_P2P_MSG_TYPES = frozenset({"TEXT", "IMG", "AUDIO", "VIDEO", "CUSTOM"})


_P2P_SEND_MODES = frozenset({"SEND_RECEIVER_ONLY", "SEND_SENDER_ONLY", "SEND_SENDER_AND_RECEIVER"})


def _p2p_message_extra(
    *,
    send_mode: str = "SEND_SENDER_AND_RECEIVER",
    need_push: bool = True,
    need_save_msg: bool = True,
    add_unread_count: bool = True,
) -> dict[str, Any]:
    mode = str(send_mode or "SEND_SENDER_AND_RECEIVER").strip().upper()
    if mode not in _P2P_SEND_MODES:
        raise ValueError(f"sendMode 不支持 {mode}，可选: {', '.join(sorted(_P2P_SEND_MODES))}")
    return {
        "needPush": need_push,
        "sendMode": mode,
        "needSaveMsg": need_save_msg,
        "addUnReadCount": add_unread_count,
    }


def _encode_custom_im_data(data_info: dict[str, Any]) -> str:
    raw = json.dumps(data_info, ensure_ascii=False, separators=(",", ":"))
    return base64.b64encode(raw.encode("utf-8")).decode("ascii")


def set_p2p_message_params(
    payload: dict[str, Any],
    from_uid: str,
    to_uid: str,
    msg_type: str = "TEXT",
    *,
    text: str | None = None,
    url: str | None = None,
    thumb_url: str | None = None,
    cover_url: str | None = None,
    audio_time: int | None = None,
    video_time: int | None = None,
    wh_ratio: float | None = None,
    custom_event_id: int | None = None,
    custom_data: dict[str, Any] | None = None,
    custom_preset: str | None = None,
    goto_text: str | None = None,
    goto_click: str | None = None,
    send_mode: str = "SEND_SENDER_AND_RECEIVER",
    need_push: bool = True,
    need_save_msg: bool = True,
    add_unread_count: bool = True,
    is_greet: int = 0,
) -> None:
    sender = str(from_uid).strip()
    receiver = str(to_uid).strip()
    kind = str(msg_type or "TEXT").strip().upper()
    if not sender:
        raise ValueError("fromUid 不能为空")
    if not receiver:
        raise ValueError("toUid 不能为空")
    if sender == receiver:
        raise ValueError("fromUid 与 toUid 不能相同")
    if kind not in _P2P_MSG_TYPES:
        raise ValueError(f"p2p-type 不支持 {kind}，可选: {', '.join(sorted(_P2P_MSG_TYPES))}")

    body: dict[str, Any] = {
        "fromUid": sender,
        "receiverList": [receiver],
        "imDataTypeEnum": kind,
        "mustReach": True,
        "imCallBackTag": 0,
        "extra": {"is_greet": int(is_greet)},
        "messageExtraDto": _p2p_message_extra(
            send_mode=send_mode,
            need_push=need_push,
            need_save_msg=need_save_msg,
            add_unread_count=add_unread_count,
        ),
    }

    if kind == "TEXT":
        content = str(text or "").strip()
        if not content:
            raise ValueError("TEXT 类型须提供 --p2p-text")
        body["text"] = content
    elif kind == "IMG":
        img_url = str(url or "").strip()
        if not img_url:
            raise ValueError("IMG 类型须提供 --p2p-url")
        body["url"] = img_url
        body["thumbUrl"] = str(thumb_url or img_url).strip() or img_url
    elif kind == "AUDIO":
        audio_url = str(url or "").strip()
        if not audio_url:
            raise ValueError("AUDIO 类型须提供 --p2p-url")
        if audio_time is None:
            raise ValueError("AUDIO 类型须提供 --p2p-audio-time（秒）")
        body["url"] = audio_url
        body["audioTime"] = int(audio_time)
    elif kind == "VIDEO":
        video_url = str(url or "").strip()
        if not video_url:
            raise ValueError("VIDEO 类型须提供 --p2p-url")
        if video_time is None:
            raise ValueError("VIDEO 类型须提供 --p2p-video-time（秒）")
        cover = str(cover_url or "").strip()
        if not cover:
            raise ValueError("VIDEO 类型须提供 --p2p-cover-url")
        body["url"] = video_url
        body["videoTime"] = int(video_time)
        body["whRatio"] = float(wh_ratio if wh_ratio is not None else 1.0)
        body["coverUrl"] = cover
    else:
        event_id = custom_event_id
        data_info = custom_data
        if event_id is not None and data_info:
            pass
        elif custom_preset or (event_id is None and not data_info):
            preset = custom_preset or "text_goto"
            event_id, data_info = build_p2p_custom_preset(
                preset,
                sender,
                receiver,
                text=text,
                url=url,
                goto_text=goto_text,
                goto_click=goto_click,
            )
        else:
            raise ValueError(
                "CUSTOM 类型须提供 --p2p-custom-preset，或同时提供 --p2p-custom-event-id 与 --p2p-custom-data-json"
            )
        body["customIMDataDto"] = {
            "eventId": int(event_id),
            "dataInfo": data_info,
            "data": _encode_custom_im_data(data_info),
        }

    payload["url"] = "/service/voga-base-service-im-stage"
    payload["method"] = "sendP2PMessage" if int(is_greet) == 1 else "sendP2PMessageWithNoGreet"
    payload["params"] = [json_param(body)]


def set_p2p_greeting_message_params(
    payload: dict[str, Any],
    from_uid: str,
    to_uid: str,
    text: str,
    **kwargs: Any,
) -> None:
    set_p2p_message_params(
        payload,
        from_uid,
        to_uid,
        "TEXT",
        text=text,
        is_greet=1,
        **kwargs,
    )


def set_p2p_text_message_params(
    payload: dict[str, Any],
    from_uid: str,
    to_uid: str,
    text: str,
    **kwargs: Any,
) -> None:
    set_p2p_message_params(payload, from_uid, to_uid, "TEXT", text=text, **kwargs)


INTIMATE_BUDDY_TYPES = frozenset({"friend", "bestie", "brother", "sister", "soulmate"})


def intimate_id_for_users(user_id: str, partner_user_id: str) -> str:
    a, b = str(user_id).strip(), str(partner_user_id).strip()
    if not a or not b:
        raise ValueError("user_id 与 partner_user_id 均不能为空")
    return f"{a}-{b}" if int(a) <= int(b) else f"{b}-{a}"


def set_intimate_buddy_change_params(
    payload: dict[str, Any],
    *,
    user_id: str,
    intimate_id: str,
    buddy_type: str,
    relationship_type: str = "2",
    accept: bool = False,
) -> None:
    user_id = str(user_id).strip()
    intimate_id = str(intimate_id).strip()
    buddy_type = str(buddy_type).strip().lower()
    if not user_id or not intimate_id:
        raise ValueError("user_id 与 intimate_id 不能为空")
    if buddy_type not in INTIMATE_BUDDY_TYPES:
        raise ValueError(
            f"buddy_type 须为 {', '.join(sorted(INTIMATE_BUDDY_TYPES))} 之一，当前: {buddy_type!r}"
        )
    method = "acceptChangeBuddyTypeInvitation" if accept else "applyChangeBuddyTypeInvitation"
    body = {
        "userId": user_id,
        "uid": user_id,
        "_uid_": user_id,
        "relationshipType": str(relationship_type),
        "intimateId": intimate_id,
        "buddyType": buddy_type,
        "area": "MENA",
        "lang": "en",
        "appId": "2005",
        "osType": "ios",
    }
    payload["url"] = "/service/yaahlan/user/intimate-api"
    payload["method"] = method
    payload["header"] = json.dumps({"userId": user_id}, ensure_ascii=False, separators=(",", ":"))
    settings = payload.setdefault("settings", {})
    if isinstance(settings, dict):
        settings["headerType"] = "TXT"
    payload["params"] = [json_param(body)]


SING_CONTEST_SIGNUP_DEFAULT_AUDIO_GUID = "3269FF4C-CC25-133F-D9D1-503D5862C69220261211"


def sing_contest_signup_defaults() -> dict[str, str]:
    """对齐 Tunnel 100079102 signupSubmit 抓包（房主 roomId=50861924）。"""
    return {
        "userId": "100079102",
        "roomId": "50861924",
        "whatsappNumber": "1111111",
        "lang": "en",
        "appVersion": "999",
        "osVersion": "16",
        "mmuid": "27181982501bd25c7bc2a66e3b9a8ed42c64b4f8",
        "osType": "android",
        "area": "MENA",
    }


def _sing_contest_signup_audios_json(guid: str, *, duration: int = 53) -> str:
    return json.dumps(
        [{"guid": guid, "audioFormat": "opus", "duration": duration}],
        ensure_ascii=False,
        separators=(",", ":"),
    )


def set_sing_contest_signup_submit_params(
    payload: dict[str, Any],
    *,
    user_id: str,
    room_id: str,
    whatsapp_number: str | None = None,
    audio_guid: str | None = None,
    mmuid: str | None = None,
) -> None:
    user_id = str(user_id).strip()
    room_id = str(room_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    if not room_id:
        raise ValueError("room_id 不能为空（须为报名用户房主房间）")

    defaults = sing_contest_signup_defaults()
    guid = str(audio_guid or SING_CONTEST_SIGNUP_DEFAULT_AUDIO_GUID).strip()
    body: dict[str, Any] = {
        "userId": user_id,
        "lang": defaults["lang"],
        "appVersion": defaults["appVersion"],
        "osVersion": defaults["osVersion"],
        "mmuid": str(mmuid or defaults["mmuid"]).strip(),
        "osType": defaults["osType"],
        "roomId": room_id,
        "whatsappNumber": str(whatsapp_number or defaults["whatsappNumber"]).strip(),
        "audios": _sing_contest_signup_audios_json(guid),
        "area": defaults["area"],
    }
    header_s = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
    payload["url"] = "/service/vas/external/sing-contest"
    payload["method"] = "signupSubmit"
    payload["header"] = header_s
    settings = payload.setdefault("settings", {})
    if isinstance(settings, dict):
        settings["headerType"] = "TXT"
    payload["params"] = [
        {
            "title": "req",
            "name": "1",
            "txt": "",
            "json": header_s,
            "type": "json",
            "value": body,
        }
    ]


def set_sing_contest_update_contestant_params(
    payload: dict[str, Any],
    *,
    user_id: str,
    room_id: str,
    diff_stage_vote_num: int,
    phone_country: str = "65",
    whatsapp: str = "5556558",
) -> None:
    user_id = str(user_id).strip()
    room_id = str(room_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    if not room_id:
        raise ValueError("room_id 不能为空")
    body: dict[str, Any] = {
        "userId": user_id,
        "roomId": room_id,
        "phoneCountry": str(phone_country).strip() or "65",
        "whatsapp": str(whatsapp).strip(),
        "diffStageVoteNum": int(diff_stage_vote_num),
    }
    payload["url"] = "/service/vas/internal/sing-contest"
    payload["method"] = "updateContestant"
    payload["params"] = [json_param(body)]


def set_sing_contest_draw_lottery_params(
    payload: dict[str, Any],
    *,
    user_id: str,
    lang: str = "en",
    app_version: str = "999",
    area: str = "MENA",
) -> None:
    user_id = str(user_id).strip()
    if not user_id:
        raise ValueError("user_id 不能为空")
    body: dict[str, Any] = {
        "userId": user_id,
        "lang": str(lang).strip() or "en",
        "appVersion": str(app_version).strip() or "999",
        "area": str(area).strip() or "MENA",
    }
    payload["url"] = "/service/vas/external/sing-contest"
    payload["method"] = "drawLottery"
    payload["params"] = [json_param(body)]
    payload["header"] = json.dumps(body, ensure_ascii=False, separators=(",", ":"))
