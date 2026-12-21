"""Payload 加载与操作路由。"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from collections.abc import Callable
from typing import Any

from .config import (
    build_family_fund_contrib_expr,
    build_family_fund_tier_set_expr,
    build_family_fund_clear_expr,
    build_family_fund_dispatch_lock_clear_expr,
    build_family_fund_tier_cache_clear_expr,
    build_room_exp_expr,
    build_room_member_join_expr,
    describe_level_upgrade_plan,
    family_level_thresholds,
    member_level_thresholds,
    noble_level_thresholds,
    room_level_thresholds,
    vip_level_thresholds,
)
from .activity_gift import set_activity_mock_gift_params
from .params import (
    family_member_fund_api_value,
    set_diamond_provide_params,
    set_diamond_query_params,
    set_family_exp_params,
    set_gift_statistics_incr_params,
    set_family_decrease_exp_params,
    set_gift_statistics_decr_params,
    set_family_member_fund_contrib_params,
    set_family_leave_params,
    set_family_kick_member_params,
    set_family_pk_page_params,
    set_treasure_hunter_prize_draw_params,
    set_family_pk_member_list_params,
    set_pk_atm_withdraw_rank_params,
    set_pk_atm_match_reward_detail_params,
    set_gift_panel_backpack_params,
    set_family_delete_params,
    set_family_create_time_query_params,
    set_family_members_query_params,
    set_family_monster_reset_params,
    set_family_monster_detail_params,
    set_family_monster_room_damage_params,
    set_user_joined_family_query_params,
    build_game_exp_add_expr,
    build_game_level_target_expr,
    set_backdoor_execute_expr,
    set_id_auth_delete_person_params,
    set_id_auth_del_relation_by_scene_params,
    set_id_auth_params,
    set_id_auth_reset_expire_params,
    set_noble_params,
    set_new_user_invite_test_add_user_params,
    YAHA_APPSFLYER_DEFAULT_CHANNEL_TAG,
    YAHA_APPSFLYER_DEFAULT_REGION_TAG,
    set_yaha_appsflyer_set_user_tag_params,
    set_yaha_task_door_add_companion_users_params,
    set_anniversary_egg_smash_params,
    set_package_gift_params,
    set_change_user_area_params,
    set_guild_batch_del_anchor_mmuidv3_params,
    set_guild_device_mmuidv3_query_params,
    set_activity_reward_im_send_params,
    set_bd_center_trigger_trade_settle_by_period_start_params,
    set_bd_center_update_bigr_settle_date_params,
    set_guild_clear_super_trade_president_daily_invite_record_params,
    set_guild_force_update_trade_level_params,
    normalize_cp_pair_key,
    random_five_digit_out_order_id,
    parse_cp_pair_keys,
    set_cp_ferris_wheel_area_params,
    set_cp_ferris_wheel_tier_params,
    set_cp_ferris_wheel_value_add_params,
    set_cp_love_value_add_params,
    set_query_login_status_params,
    set_room_bot_params,
    set_room_online_params,
    set_room_member_lv_params,
    set_room_downgrade_level_params,
    set_custom_gift_reset_expire_params,
    set_custom_gift_rank_active_params,
    set_custom_gift_rank_delete_params,
    custom_gift_rank_defaults,
    set_vip_del_params,
    set_vip_info_query_params,
    set_vip_params,
    set_vip_try_dispatch_params,
    set_user_app_language_params,
    set_user_prop_query_params,
    set_user_prop_wear_params,
    set_user_follow_params,
    set_feed_comment_params,
    set_feed_like_feed_params,
    set_feed_publish_params,
    set_p2p_message_params,
    set_room_channel_emote_params,
    set_room_channel_image_params,
    set_room_channel_message_params,
    set_room_apply_seat_params,
    set_room_close_status_params,
    set_room_create_params,
    set_room_red_packet_claim_params,
    set_room_red_packet_send_params,
    set_room_kick_user_params,
    set_room_kick_out_list_params,
    set_room_kick_out_remove_params,
    set_room_blacklist_remove_params,
    set_room_clear_room_msg_params,
    set_room_enter_room_basic_info_params,
    set_room_enter_room_params,
    set_room_leave_room_params,
    set_room_leave_seat_params,
    set_room_dismiss_params,
    intimate_id_for_users,
    set_intimate_buddy_change_params,
    set_sing_contest_signup_submit_params,
    set_sing_contest_draw_lottery_params,
    set_sing_contest_update_contestant_params,
)
from .time_utils import resolve_expire_ms, resolve_family_fund_week_key, resolve_family_fund_week_key_with_offset
from .user_area import describe_user_area, normalize_user_area
from .user_login import normalize_mobile_login, resolve_phone_area_code
from .wealth_charm import build_wealth_charm_query_expr

PayloadBuilder = Callable[[argparse.Namespace, dict[str, Any]], None]


def _ensure_settings(payload: dict[str, Any]) -> dict[str, Any]:
    settings = payload.get("settings")
    if settings is None:
        settings = {}
        payload["settings"] = settings
    if not isinstance(settings, dict):
        raise ValueError("payload.settings 必须是 object")
    return settings


def apply_top_level_overrides(payload: dict[str, Any], args: argparse.Namespace) -> None:
    for arg_name, key in (
        ("service_url", "url"),
        ("moa_method", "method"),
        ("region", "region"),
        ("env", "env"),
        ("cluster", "cluster"),
        ("server", "server"),
        ("momo_id", "momoId"),
        ("momo_name", "momoName"),
        ("header", "header"),
    ):
        value = getattr(args, arg_name, None)
        if value is not None:
            payload[key] = value

    if getattr(args, "host", None) is not None:
        _ensure_settings(payload)["host"] = args.host
    if getattr(args, "moa_time", None) is not None:
        _ensure_settings(payload)["time"] = str(args.moa_time)
    if getattr(args, "group", None) is not None:
        _ensure_settings(payload)["group"] = args.group
    if getattr(args, "header_type", None) is not None:
        _ensure_settings(payload)["headerType"] = args.header_type


def _apply_reward_risk_precheck(payload: dict[str, Any], args: argparse.Namespace) -> None:
    if payload.get("method") != "rewardRiskQuery":
        return
    params = payload.get("params")
    if not isinstance(params, list) or len(params) < 3:
        return
    touched = False
    if args.expr is not None:
        params[0]["value"] = str(args.expr).strip()
        params[0]["txt"] = str(args.expr).strip()
        touched = True
    if args.reward_risk_rule_id is not None:
        rule_id = str(args.reward_risk_rule_id).strip()
        params[1]["value"] = rule_id
        params[1]["txt"] = rule_id
        touched = True
    if args.reward_risk_scene is not None:
        scene = str(args.reward_risk_scene).strip()
        params[2]["value"] = scene
        params[2]["txt"] = scene
        touched = True
    if not touched:
        return


def _apply_room_expr(payload: dict[str, Any], args: argparse.Namespace) -> None:
    expr: str | None = None
    if args.expr is not None:
        expr = args.expr
    elif args.room_id is not None:
        if args.query_current:
            expr = build_room_exp_expr(args.room_id, 0)
        elif args.exp is not None:
            expr = build_room_exp_expr(args.room_id, args.exp)
        elif args.level is not None:
            current = args.current_exp if args.current_exp is not None else 0
            delta, _, message = describe_level_upgrade_plan(
                level=args.level,
                current_exp=current,
                thresholds=room_level_thresholds(),
                label="房间",
                mode=args.level_exp_mode,
            )
            print(message, file=sys.stderr)
            expr = build_room_exp_expr(args.room_id, delta)
        else:
            raise ValueError("提供了 --room-id 时，必须同时提供 --exp 或 --level 或 --query-current")
    elif args.exp is not None or args.level is not None:
        raise ValueError("使用 --exp/--level 时必须提供 --room-id")

    if expr is None:
        return

    params = payload.get("params")
    if not isinstance(params, list) or not params or not isinstance(params[0], dict):
        raise ValueError("payload.params 必须是非空数组，才能覆盖 params[0].value/txt")
    params[0]["value"] = expr
    params[0]["txt"] = expr


def _op_id_auth_query(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/internal/user/id-auth-api"
    payload["method"] = "queryRealPersonRecord"
    set_id_auth_params(payload, user_id=args.id_auth_user_id)


def _op_id_auth_reset_expire(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/internal/user/id-auth-api"
    payload["method"] = "resetRelationPersonExpireTime"
    expire_ms = resolve_expire_ms(expire_ms=args.id_auth_expire_ms, expire_at=args.id_auth_expire_at)
    set_id_auth_reset_expire_params(payload, user_id=args.id_auth_reset_expire_user_id, expire_ms=expire_ms)


def _op_id_auth_del_relation_by_scene(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if not args.id_auth_relation_scene:
        raise ValueError(
            "按场景删除真人认证须指定 --id-auth-relation-scene（DEALER=币商，ANCHOR=普通/主播）"
        )
    payload["url"] = "/service/internal/user/id-auth-api"
    payload["method"] = "delRelationPersonInfoByScene"
    set_id_auth_del_relation_by_scene_params(
        payload,
        user_id=args.id_auth_del_relation_user_id,
        scene=args.id_auth_relation_scene,
    )


def _op_id_auth_delete(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/internal/user/id-auth-api"
    payload["method"] = "internalAuthDeletePerson"
    set_id_auth_delete_person_params(payload, user_id=args.id_auth_delete_user_id)


def _op_vip_del(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/voga-mts-user-vip-stage"
    payload["method"] = "delVipInfo"
    set_vip_del_params(payload, user_id=args.vip_del_user_id)


def _vip_try_mode(args: argparse.Namespace) -> bool:
    return args.vip_try_user_id is not None


def _op_vip_try_dispatch(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/voga-mts-user-vip-stage"
    if args.vip_try_level is None or args.vip_try_duration_seconds is None:
        raise ValueError("下发 VIP 体验卡时，必须同时提供 --vip-try-level 与 --vip-try-duration-seconds")
    set_vip_try_dispatch_params(
        payload,
        user_id=args.vip_try_user_id,
        try_level=args.vip_try_level,
        duration_seconds=args.vip_try_duration_seconds,
    )


def _op_custom_gift_reset_expire(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    set_custom_gift_reset_expire_params(payload, user_id=args.custom_gift_reset_user_id)


def _custom_gift_rank_add_mode(args: argparse.Namespace) -> bool:
    return args.custom_gift_rank_gift_id is not None and not args.custom_gift_rank_delete


def _custom_gift_rank_delete_mode(args: argparse.Namespace) -> bool:
    return args.custom_gift_rank_gift_id is not None and args.custom_gift_rank_delete


def _op_custom_gift_rank_delete(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    defaults = custom_gift_rank_defaults()
    area = args.custom_gift_rank_area or defaults.get("defaultArea", "MENA")
    set_custom_gift_rank_delete_params(
        payload,
        area=str(area),
        gift_id=args.custom_gift_rank_gift_id,
    )
    print(
        f"清除定制礼物榜单：giftId={args.custom_gift_rank_gift_id} area={area}",
        file=sys.stderr,
    )


def _op_custom_gift_rank_active(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if args.custom_gift_rank_active_value is None:
        raise ValueError("必须提供 --custom-gift-rank-active-value（活跃值增量）")
    defaults = custom_gift_rank_defaults()
    period = args.custom_gift_rank_period or defaults.get("defaultPeriod", "PRE")
    area = args.custom_gift_rank_area or defaults.get("defaultArea", "MENA")
    user_id = args.custom_gift_rank_user_id or defaults.get("defaultUserId", "")
    set_custom_gift_rank_active_params(
        payload,
        period=str(period),
        area=str(area),
        gift_id=args.custom_gift_rank_gift_id,
        active_value=args.custom_gift_rank_active_value,
        user_id=str(user_id),
    )
    print(
        f"定制礼物榜单活跃值：giftId={args.custom_gift_rank_gift_id} +{args.custom_gift_rank_active_value} "
        f"period={period} area={area}",
        file=sys.stderr,
    )


def _cp_ferris_tier_mode(args: argparse.Namespace) -> bool:
    return args.cp_ferris_tier is not None


def _cp_ferris_area_mode(args: argparse.Namespace) -> bool:
    return args.cp_ferris_area is not None


def _cp_love_value_mode(args: argparse.Namespace) -> bool:
    return args.cp_love_user_id is not None


def _cp_ferris_value_mode(args: argparse.Namespace) -> bool:
    return args.cp_ferris_user_id is not None


def _op_cp_ferris_tier(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    pair_keys: list[str] = []
    if args.cp_pairs:
        pair_keys.extend(parse_cp_pair_keys(args.cp_pairs))
    if args.cp_pair_left is not None and args.cp_pair_right is not None:
        pair_keys.append(normalize_cp_pair_key(args.cp_pair_left, args.cp_pair_right))
    if not pair_keys:
        raise ValueError("设置 CP 档位需提供 --cp-pairs 或同时提供 --cp-pair-left 与 --cp-pair-right")
    set_cp_ferris_wheel_tier_params(payload, tier=args.cp_ferris_tier, pair_keys=pair_keys)


def _op_cp_ferris_area(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    set_cp_ferris_wheel_area_params(payload, args.cp_ferris_area)


def _op_cp_love_value_add(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if args.cp_love_remote_id is None:
        raise ValueError("增加 CP 总恩爱值需提供 --cp-love-remote-id")
    if args.cp_love_value is None:
        raise ValueError("增加 CP 总恩爱值需提供 --cp-love-value")
    set_cp_love_value_add_params(
        payload,
        user_id=args.cp_love_user_id,
        remote_id=args.cp_love_remote_id,
        value=args.cp_love_value,
    )
    print(
        f"增加 CP 爱意值 userId={args.cp_love_user_id} remoteId={args.cp_love_remote_id} value={args.cp_love_value}",
        file=sys.stderr,
    )


def _op_cp_ferris_wheel_value_add(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if args.cp_ferris_remote_id is None:
        raise ValueError("增加 CP 周期爱意值需提供 --cp-ferris-remote-id")
    if args.cp_ferris_value is None:
        raise ValueError("增加 CP 周期爱意值需提供 --cp-ferris-value")
    set_cp_ferris_wheel_value_add_params(
        payload,
        user_id=args.cp_ferris_user_id,
        remote_id=args.cp_ferris_remote_id,
        value=args.cp_ferris_value,
    )
    print(
        f"增加 CP 摩天轮周期爱意值 userId={args.cp_ferris_user_id} remoteId={args.cp_ferris_remote_id} value={args.cp_ferris_value}",
        file=sys.stderr,
    )


def _op_change_user_area(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    from .project_paths import moa_service_url

    payload["url"] = moa_service_url(
        "userAreaCallback", "/service/yaahlan/components/callback/user-area"
    )
    payload["method"] = "changeAreaForTest"
    area = normalize_user_area(args.user_area)
    set_change_user_area_params(payload, user_id=args.change_user_area_user_id, area_code=area)
    meta = describe_user_area(area)
    print(
        f"切换用户 {args.change_user_area_user_id} 大区为 {area}（{meta['name']}，{meta['time_label']} {meta['timezone']}）",
        file=sys.stderr,
    )
    if meta.get("note"):
        print(f"  说明: {meta['note']}", file=sys.stderr)


def _op_query_user_by_phone(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    from .project_paths import moa_service_url

    payload["url"] = moa_service_url("mdpUserLogin", "/service/yaahlan/mdp-user-login")
    payload["method"] = "queryLoginStatusV2"
    area_code, mobile = normalize_mobile_login(args.query_user_by_phone, resolve_phone_area_code(args))
    set_query_login_status_params(
        payload,
        area_code=area_code,
        mobile=mobile,
        app_id=args.phone_app_id,
    )


def _op_cancel_user(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    """注销账号（voga-mts-user-backdoor execute；userCancelService.cancelUserReal）。"""
    payload["url"] = "/service/voga-mts-user-backdoor"
    payload["method"] = "execute"
    user_id = str(args.cancel_user_id).strip()
    if not user_id:
        raise ValueError("注销账号时 userId 不能为空")
    expr = f'context.getBean("userCancelService").cancelUserReal("{user_id}")'
    print(f"注销账号 userId={user_id}", file=sys.stderr)
    set_backdoor_execute_expr(payload, expr)


def _op_charm_query(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    """查询魅力等级（voga-mts-user-backdoor execute；getCharmInfoNoAvatar）。"""
    payload["url"] = "/service/voga-mts-user-backdoor"
    payload["method"] = "execute"
    expr = build_wealth_charm_query_expr("getCharmInfoNoAvatar", args.charm_query_user_id)
    set_backdoor_execute_expr(payload, expr)


def _op_wealth_query(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    """查询财富等级（voga-mts-user-backdoor execute；getWealthInfoNoAvatar）。"""
    payload["url"] = "/service/voga-mts-user-backdoor"
    payload["method"] = "execute"
    expr = build_wealth_charm_query_expr("getWealthInfoNoAvatar", args.wealth_query_user_id)
    set_backdoor_execute_expr(payload, expr)


def _op_game_exp_add(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if args.game_exp_amount is None:
        raise ValueError("增加游戏经验需提供 --game-exp-amount")
    expr = build_game_exp_add_expr(args.game_exp_user_id, args.game_exp_amount)
    set_backdoor_execute_expr(payload, expr)
    print(
        f"增加游戏经验 userId={args.game_exp_user_id} bettingAmount={args.game_exp_amount}",
        file=sys.stderr,
    )


def _op_game_level_target(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if args.game_level_target is None:
        raise ValueError("升至目标游戏等级需提供 --game-level-target")
    expr = build_game_level_target_expr(args.game_level_user_id, args.game_level_target)
    set_backdoor_execute_expr(payload, expr)
    print(
        f"游戏等级升至 target={args.game_level_target} userId={args.game_level_user_id}（gameLevelUpdate 补经验）",
        file=sys.stderr,
    )


def _op_wealth_incr(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    """增加财富值（gift-statistics-stage；incrUserSendGiftDiamondsNum）。"""
    if args.wealth_incr_num is None:
        raise ValueError("增加财富值需提供 --wealth-incr-num")
    set_gift_statistics_incr_params(
        payload,
        user_id=args.wealth_incr_user_id,
        num=args.wealth_incr_num,
        kind="wealth",
    )
    print(
        f"增加财富值 userId={args.wealth_incr_user_id} num={args.wealth_incr_num}",
        file=sys.stderr,
    )


def _op_charm_incr(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    """增加魅力值（gift-statistics-stage；incrUserReceiveGiftDiamondsNum）。"""
    if args.charm_incr_num is None:
        raise ValueError("增加魅力值需提供 --charm-incr-num")
    set_gift_statistics_incr_params(
        payload,
        user_id=args.charm_incr_user_id,
        num=args.charm_incr_num,
        kind="charm",
    )
    print(
        f"增加魅力值 userId={args.charm_incr_user_id} num={args.charm_incr_num}",
        file=sys.stderr,
    )


def _op_wealth_decr(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    """减少财富值（gift-statistics-stage；incrUserSendGiftDiamondsNum 传负 num）。"""
    if args.wealth_decr_num is None:
        raise ValueError("减少财富值需提供 --wealth-decr-num")
    set_gift_statistics_decr_params(
        payload,
        user_id=args.wealth_decr_user_id,
        num=args.wealth_decr_num,
        kind="wealth",
    )
    print(
        f"减少财富值 userId={args.wealth_decr_user_id} num={args.wealth_decr_num}",
        file=sys.stderr,
    )


def _op_charm_decr(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    """减少魅力值（gift-statistics-stage；incrUserReceiveGiftDiamondsNum 传负 num）。"""
    if args.charm_decr_num is None:
        raise ValueError("减少魅力值需提供 --charm-decr-num")
    set_gift_statistics_decr_params(
        payload,
        user_id=args.charm_decr_user_id,
        num=args.charm_decr_num,
        kind="charm",
    )
    print(
        f"减少魅力值 userId={args.charm_decr_user_id} num={args.charm_decr_num}",
        file=sys.stderr,
    )


def _op_user_app_language_query(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/voga-mts-user-profile-stage"
    payload["method"] = "getUserVersionInfo"
    set_user_app_language_params(
        payload,
        user_id=args.user_app_language_user_id,
        lang=getattr(args, "user_app_language_lang", None) or "en",
    )


def _op_user_prop_query(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/mdp-prop/user-prop-api-service-test"
    payload["method"] = "queryOwnPropList"
    if args.user_prop_type_code is None:
        raise ValueError("查询用户装扮时必须提供 --user-prop-type-code")
    set_user_prop_query_params(
        payload,
        user_id=args.user_prop_query_user_id,
        prop_type_code=args.user_prop_type_code,
        lang=args.user_prop_lang,
        app_id=args.user_prop_app_id,
    )


def _op_user_prop_wear(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/mdp-prop/user-prop-api-service-test"
    payload["method"] = "updatePropWearState"
    if args.user_prop_wear_prop_id is None:
        raise ValueError("佩戴装扮时必须提供 --user-prop-wear-prop-id")
    wear_state = args.user_prop_wear_state if args.user_prop_wear_state is not None else 1
    set_user_prop_wear_params(
        payload,
        user_id=args.user_prop_wear_user_id,
        prop_id=args.user_prop_wear_prop_id,
        wear_state=wear_state,
        lang=args.user_prop_lang,
        app_id=args.user_prop_app_id,
    )


def _op_diamond_query(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/voga-base-service-middle-pay-stage"
    payload["method"] = "queryUserAccount"
    set_diamond_query_params(payload, user_id=args.diamond_query_user_id)


def _op_guild_device_mmuidv3_query(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    set_guild_device_mmuidv3_query_params(payload, args.guild_device_mmuidv3)


def _op_guild_batch_del_anchor_mmuidv3(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    raw = args.guild_anchor_user_ids_json
    if not raw:
        raise ValueError("需提供 --guild-anchor-user-ids-json")
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"guild-anchor-user-ids-json 不是合法 JSON: {e}") from e
    if not isinstance(parsed, list):
        raise ValueError("guild-anchor-user-ids-json 必须是 JSON 数组")
    set_guild_batch_del_anchor_mmuidv3_params(payload, [str(x) for x in parsed])


def _activity_reward_im_send_mode(args: argparse.Namespace) -> bool:
    return getattr(args, "activity_reward_im_user_id", None) is not None or getattr(
        args, "activity_reward_im_id", None
    ) is not None


def _default_activity_reward_im_from_payload(payload: dict[str, Any]) -> tuple[str, str]:
    params = payload.get("params")
    if not isinstance(params, list) or not params:
        return "", ""
    raw = params[0].get("value")
    if raw is None:
        raw = params[0].get("txt")
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except json.JSONDecodeError:
            return "", ""
    if not isinstance(raw, dict):
        return "", ""
    return str(raw.get("imId") or "").strip(), str(raw.get("replace") or "")


def _op_activity_reward_im_send(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if not args.activity_reward_im_user_id:
        raise ValueError("下发活动中心聚合 IM 时须提供 --activity-reward-im-user-id")
    im_id = str(getattr(args, "activity_reward_im_id", None) or "").strip()
    replace_arg = getattr(args, "activity_reward_im_replace", None)
    default_im, default_replace = _default_activity_reward_im_from_payload(payload)
    if not im_id:
        im_id = default_im
    if not im_id:
        raise ValueError(
            "下发活动中心聚合 IM 时未提供 --activity-reward-im-id，且模板 params 中无默认 imId"
        )
    if replace_arg is None or replace_arg == "":
        replace = default_replace
    else:
        replace = str(replace_arg)
    set_activity_reward_im_send_params(
        payload,
        user_id=args.activity_reward_im_user_id,
        im_id=im_id,
        replace=replace,
    )


def _bd_center_update_bigr_settle_date_mode(args: argparse.Namespace) -> bool:
    return getattr(args, "bd_bigr_settle_user_id", None) is not None or getattr(
        args, "bd_bigr_settle_date", None
    ) is not None


def _op_bd_center_update_bigr_settle_date(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if not args.bd_bigr_settle_user_id:
        raise ValueError("设置大R结算日期须提供 --bd-bigr-settle-user-id")
    if not args.bd_bigr_settle_date:
        raise ValueError("设置大R结算日期须提供 --bd-bigr-settle-date（yyyyMMdd，通常填当日）")
    set_bd_center_update_bigr_settle_date_params(
        payload,
        bigr_user_id=args.bd_bigr_settle_user_id,
        settle_date=args.bd_bigr_settle_date,
    )


def _bd_center_trigger_trade_settle_mode(args: argparse.Namespace) -> bool:
    return getattr(args, "bd_guild_settle_period_start", None) is not None or getattr(
        args, "bd_guild_settle_trade_union_id", None
    ) is not None


def _op_bd_center_trigger_trade_settle(
    args: argparse.Namespace, payload: dict[str, Any]
) -> None:
    if not args.bd_guild_settle_period_start:
        raise ValueError("触发公会周期薪资结算须提供 --bd-guild-settle-period-start（yyyyMMdd）")
    if not args.bd_guild_settle_trade_union_id:
        raise ValueError("触发公会周期薪资结算须提供 --bd-guild-settle-trade-union-id")
    set_bd_center_trigger_trade_settle_by_period_start_params(
        payload,
        period_start=args.bd_guild_settle_period_start,
        trade_union_id=args.bd_guild_settle_trade_union_id,
    )


def _guild_clear_super_trade_president_daily_invite_record_mode(
    args: argparse.Namespace,
) -> bool:
    return (
        getattr(args, "guild_super_trade_invite_record_date", None) is not None
        or getattr(args, "guild_super_trade_invite_record_user_id", None) is not None
    )


def _op_guild_clear_super_trade_president_daily_invite_record(
    args: argparse.Namespace, payload: dict[str, Any]
) -> None:
    if not args.guild_super_trade_invite_record_date:
        raise ValueError("清除母公会长当日邀请记录须提供 --guild-super-trade-invite-record-date")
    if not args.guild_super_trade_invite_record_user_id:
        raise ValueError("清除母公会长当日邀请记录须提供 --guild-super-trade-invite-record-user-id")
    set_guild_clear_super_trade_president_daily_invite_record_params(
        payload,
        record_date=args.guild_super_trade_invite_record_date,
        user_id=args.guild_super_trade_invite_record_user_id,
    )


def _guild_force_update_trade_level_mode(args: argparse.Namespace) -> bool:
    return getattr(args, "guild_force_trade_level", None) is not None or getattr(
        args, "guild_force_trade_id", None
    ) is not None


def _op_guild_force_update_trade_level(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if args.guild_force_trade_level is None:
        raise ValueError("强制修改公会等级时须提供 --guild-force-trade-level")
    if not args.guild_force_trade_id:
        raise ValueError("强制修改公会等级时须提供 --guild-force-trade-id")
    set_guild_force_update_trade_level_params(
        payload,
        level=args.guild_force_trade_level,
        trade_union_id=args.guild_force_trade_id,
    )


def _op_diamond(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/voga-base-service-middle-pay-stage"
    payload["method"] = "provideDiamond"
    if args.diamond_num is None:
        raise ValueError("必须提供 --diamond-num（钻石数量）")
    set_diamond_provide_params(payload, user_id=args.diamond_user_id, num=args.diamond_num)


def _member_lv_mode(args: argparse.Namespace) -> bool:
    return args.member_lv_room_id is not None and args.member_lv_user_id is not None


def _op_room_member_lv(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/room/internal/room-user-active-stage"
    payload["method"] = "doorIncrMemberLv"

    if args.member_lv_exp is not None:
        set_room_member_lv_params(payload, args.member_lv_room_id, args.member_lv_user_id, exp_delta=args.member_lv_exp)
        return
    if args.member_lv_level is not None:
        current = args.member_lv_current_exp if args.member_lv_current_exp is not None else 0
        delta, _, message = describe_level_upgrade_plan(
            level=args.member_lv_level,
            current_exp=current,
            thresholds=member_level_thresholds(),
            label="房间成员",
            mode=args.level_exp_mode,
        )
        print(message, file=sys.stderr)
        set_room_member_lv_params(payload, args.member_lv_room_id, args.member_lv_user_id, exp_delta=delta)
        return
    raise ValueError(
        "提供了 --member-lv-room-id 与 --member-lv-user-id 时，"
        "必须同时提供 --member-lv-exp 或 --member-lv-level"
    )


def _room_set_level_mode(args: argparse.Namespace) -> bool:
    return args.room_set_level_room_id is not None


def _op_room_set_level(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if args.room_set_level is None:
        raise ValueError("设置房间等级时，必须提供 --room-set-level")
    set_room_downgrade_level_params(
        payload,
        room_id=args.room_set_level_room_id,
        level=args.room_set_level,
    )


def _op_user_rank_dispatch(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    area = (args.user_rank_area or "MENA").upper()
    time_type = (args.user_rank_time_type or "WEEK").upper()
    cycle = (args.user_rank_cycle or "NOW").upper()
    # MONTH 使用 V2 方法，WEEK/DAY 使用原方法
    method_name = "dispatchTotalUserRankListPrizeV2" if time_type == "MONTH" else "dispatchTotalUserRankListPrize"
    from .project_paths import app_area_enum_fqcn

    area_enum = app_area_enum_fqcn()
    expr = (
        f'context.getBean("roomGiftRankListServiceImpl")'
        f".{method_name}("
        f"com.immomo.voga.mts.room.api.enums.rank.RoomGiftRankListTimeTypeEnum.{time_type},"
        f"com.immomo.voga.mts.room.api.enums.rank.RoomGiftRankListCycleEnum.{cycle},"
        f"{area_enum}.{area})"
    )
    payload["url"] = "/service/voga-mts-room-backdoor"
    payload["method"] = "execute"
    params = payload.get("params")
    if not isinstance(params, list) or not params or not isinstance(params[0], dict):
        raise ValueError("payload.params 必须是非空数组，才能覆盖 params[0].value/txt")
    params[0]["value"] = expr
    params[0]["txt"] = expr
    print(f"用户榜单奖励下发：method={method_name} timeType={time_type} cycle={cycle} area={area}", file=sys.stderr)


def _op_contrib_day_rank_dispatch(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    from .project_paths import app_area_enum_fqcn

    area = (args.contrib_day_rank_area or "MENA").upper()
    area_enum = app_area_enum_fqcn()
    expr = (
        f'context.getBean("roomGiftRankListServiceImpl")'
        f".dispatchTotalContributionRankListPrizeV2("
        f"1,{area_enum}.{area})"
    )
    payload["url"] = "/service/voga-mts-room-backdoor"
    payload["method"] = "execute"
    params = payload.get("params")
    if not isinstance(params, list) or not params or not isinstance(params[0], dict):
        raise ValueError("payload.params 必须是非空数组，才能覆盖 params[0].value/txt")
    params[0]["value"] = expr
    params[0]["txt"] = expr
    print(f"贡献日榜奖励下发：area={area}", file=sys.stderr)


def _op_charm_day_rank_dispatch(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    from .project_paths import app_area_enum_fqcn

    area = (args.charm_day_rank_area or "MENA").upper()
    area_enum = app_area_enum_fqcn()
    expr = (
        f'context.getBean("roomGiftRankListServiceImpl")'
        f".dispatchTotalCharmRankListPrizeV2("
        f"1,{area_enum}.{area})"
    )
    payload["url"] = "/service/voga-mts-room-backdoor"
    payload["method"] = "execute"
    params = payload.get("params")
    if not isinstance(params, list) or not params or not isinstance(params[0], dict):
        raise ValueError("payload.params 必须是非空数组，才能覆盖 params[0].value/txt")
    params[0]["value"] = expr
    params[0]["txt"] = expr
    print(f"魅力日榜奖励下发：area={area}", file=sys.stderr)


def _op_room_day_rank_dispatch(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    from .project_paths import app_area_enum_fqcn

    area = (args.room_day_rank_area or "MENA").upper()
    area_enum = app_area_enum_fqcn()
    expr = (
        f'context.getBean("roomGiftRankListServiceImpl")'
        f".dispatchTotalRoomDayRankListPrize("
        f"{area_enum}.{area})"
    )
    payload["url"] = "/service/voga-mts-room-backdoor"
    payload["method"] = "execute"
    params = payload.get("params")
    if not isinstance(params, list) or not params or not isinstance(params[0], dict):
        raise ValueError("payload.params 必须是非空数组，才能覆盖 params[0].value/txt")
    params[0]["value"] = expr
    params[0]["txt"] = expr
    print(f"房间日榜奖励下发：area={area}", file=sys.stderr)


def _op_find_ip(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/pip-new-search-service"
    payload["method"] = "findIp"
    params = payload.get("params")
    if not isinstance(params, list) or not params or not isinstance(params[0], dict):
        raise ValueError("payload.params 必须是非空数组，才能覆盖 params[0].value/txt")
    params[0]["value"] = args.find_ip
    params[0]["txt"] = args.find_ip
    print(f"查询 IP 归属地：ip={args.find_ip}", file=sys.stderr)


def _op_user_home_country_update(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if args.user_home_country is None:
        raise ValueError("修改注册国家时，必须同时提供 --user-home-country")
    country = args.user_home_country.upper()
    payload["url"] = "/service/mdp-user-service"
    payload["method"] = "updateUser"
    new_value: dict[str, Any] = {"appId": 2005, "userId": args.user_home_country_user_id, "homeCountry": country}
    params = payload.get("params")
    if not isinstance(params, list) or not params or not isinstance(params[0], dict):
        raise ValueError("payload.params 必须是非空数组，才能覆盖 params[0].value/txt")
    params[0]["value"] = new_value
    params[0]["json"] = json.dumps(new_value, ensure_ascii=False)
    params[0]["txt"] = json.dumps(new_value, ensure_ascii=False)
    params[0]["type"] = "json"
    print(f"修改用户注册国家：userId={args.user_home_country_user_id} homeCountry={country}", file=sys.stderr)


def _op_user_set_reg_time(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if args.user_set_reg_time_at is None:
        raise ValueError("设置注册时间时，必须同时提供 --user-set-reg-time-at")
    # 支持直接传毫秒时间戳或自然语言日期
    raw = args.user_set_reg_time_at.strip()
    if re.fullmatch(r"\d{13}", raw):
        ts_ms = int(raw)
    else:
        ts_ms = resolve_expire_ms(expire_at=raw)
    expr = f'context.getBean("userVipTaskDao").saveUserRegTime("{args.user_set_reg_time_user_id}",{ts_ms}L)'
    payload["url"] = "/service/voga-mts-user-backdoor"
    payload["method"] = "execute"
    params = payload.get("params")
    if not isinstance(params, list) or not params or not isinstance(params[0], dict):
        raise ValueError("payload.params 必须是非空数组，才能覆盖 params[0].value/txt")
    params[0]["value"] = expr
    params[0]["txt"] = expr
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo as _ZoneInfo
    dt_str = _dt.fromtimestamp(ts_ms / 1000, tz=_ZoneInfo("Asia/Shanghai")).strftime("%Y-%m-%d %H:%M:%S")
    print(f"设置用户注册时间：userId={args.user_set_reg_time_user_id} ts={ts_ms}（{dt_str}）", file=sys.stderr)


def _op_user_reg_time_query(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    expr = f'context.getBean("userVipTaskDao").getUserRegTime("{args.user_reg_time_user_id}")'
    payload["url"] = "/service/voga-mts-user-backdoor"
    payload["method"] = "execute"
    params = payload.get("params")
    if not isinstance(params, list) or not params or not isinstance(params[0], dict):
        raise ValueError("payload.params 必须是非空数组，才能覆盖 params[0].value/txt")
    params[0]["value"] = expr
    params[0]["txt"] = expr
    print(f"查询用户注册时间：userId={args.user_reg_time_user_id}", file=sys.stderr)


def _op_recharge_rebate_blacklist_add(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.recharge_rebate_blacklist_user_id).strip()
    if not user_id:
        raise ValueError("recharge_rebate_blacklist_user_id 不能为空")
    expr = f'context.getBean("fundFlowDao").setUserBlacklist("{user_id}")'
    payload["url"] = "/service/voga-mts-vas-backdoor"
    payload["method"] = "execute"
    set_backdoor_execute_expr(payload, expr)
    print(f"Ultra Recharge 添加黑名单：userId={user_id}", file=sys.stderr)


def _op_recharge_rebate_blacklist_remove(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.recharge_rebate_blacklist_remove_user_id).strip()
    if not user_id:
        raise ValueError("recharge_rebate_blacklist_remove_user_id 不能为空")
    expr = f'context.getBean("fundFlowDao").deleteUserBlacklist("{user_id}")'
    payload["url"] = "/service/voga-mts-vas-backdoor"
    payload["method"] = "execute"
    set_backdoor_execute_expr(payload, expr)
    print(f"Ultra Recharge 删除黑名单：userId={user_id}", file=sys.stderr)


def _op_year_end_gala_event_progress(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.year_end_gala_event_user_id or "").strip()
    room_id = str(args.year_end_gala_event_room_id or "").strip()
    area = str(args.year_end_gala_event_area or "MENA").strip().upper()
    if not user_id:
        raise ValueError("year_end_gala_event_user_id 不能为空")
    if not room_id:
        raise ValueError("year_end_gala_event_room_id 不能为空")
    if not area.isalpha():
        raise ValueError("year_end_gala_event_area 须为大区枚举名，如 MENA")
    expr = (
        "return new com.fasterxml.jackson.databind.ObjectMapper().writeValueAsString("
        f'context.getBean("yearEndGalaService").getEventProgress("{user_id}","{room_id}",'
        f"com.immomo.yaahlan.business.utils.enums.AreaEnum.{area}));"
    )
    payload["url"] = "/service/voga-mts-vas-backdoor"
    payload["method"] = "execute"
    set_backdoor_execute_expr(payload, expr)
    print(
        f"年末盛典事件进度：userId={user_id} roomId={room_id} area={area}",
        file=sys.stderr,
    )


def _op_recharge_rebate_simulate(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if args.recharge_rebate_diamonds is None:
        raise ValueError("模拟充值时，必须同时提供 --recharge-rebate-diamonds")
    user_id = str(args.recharge_rebate_user_id).strip()
    diamonds = int(args.recharge_rebate_diamonds)
    if not user_id:
        raise ValueError("recharge_rebate_user_id 不能为空")
    if diamonds <= 0:
        raise ValueError("recharge_rebate_diamonds 必须为正整数")
    out_order_id = random_five_digit_out_order_id("system")
    expr = (
        f'context.getBean("rechargeRebateService").handleRecharge('
        f'"{user_id}",{diamonds}L,"{out_order_id}")'
    )
    payload["url"] = "/service/voga-mts-vas-backdoor"
    payload["method"] = "execute"
    set_backdoor_execute_expr(payload, expr)
    print(
        f"Ultra Recharge 模拟充值：userId={user_id} diamonds={diamonds} outOrderId={out_order_id}",
        file=sys.stderr,
    )


def _recharge_rebate_flow_date_yyyymmdd(raw: str | None) -> str:
    from datetime import datetime as _dt
    from zoneinfo import ZoneInfo as _ZoneInfo

    value = (raw or "").strip()
    if not value:
        return _dt.now(_ZoneInfo("Asia/Shanghai")).strftime("%Y%m%d")
    if len(value) != 8 or not value.isdigit():
        raise ValueError("recharge_rebate_flow_date 须为 yyyyMMdd，如 20260804")
    return value


def _op_recharge_rebate_incr_flow(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if args.recharge_rebate_flow_diamonds is None:
        raise ValueError("增加流水时，必须同时提供 --recharge-rebate-flow-diamonds")
    user_id = str(args.recharge_rebate_flow_user_id).strip()
    diamonds = int(args.recharge_rebate_flow_diamonds)
    if not user_id:
        raise ValueError("recharge_rebate_flow_user_id 不能为空")
    if diamonds <= 0:
        raise ValueError("recharge_rebate_flow_diamonds 必须为正整数")
    date_str = _recharge_rebate_flow_date_yyyymmdd(args.recharge_rebate_flow_date)
    expr = f'context.getBean("fundFlowService").incrRechargeFlow("{user_id}","{date_str}",{diamonds}L)'
    payload["url"] = "/service/voga-mts-vas-backdoor"
    payload["method"] = "execute"
    set_backdoor_execute_expr(payload, expr)
    print(
        f"Ultra Recharge 增加流水：userId={user_id} date={date_str} diamonds={diamonds}",
        file=sys.stderr,
    )


def _op_pk_rank_settle(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    offset = args.pk_rank_settle_week_offset  # 0=本周，-1=上周
    payload["url"] = "/service/room/internal/room-pk"
    payload["method"] = "calculateAndDistributeWeekPrize"
    params = payload.get("params")
    if not isinstance(params, list) or not params or not isinstance(params[0], dict):
        raise ValueError("payload.params 必须是非空数组，才能覆盖 params[0].value/txt")
    params[0]["value"] = str(offset)
    params[0]["txt"] = str(offset)
    params[0]["type"] = "int"
    label = "本周" if offset == 0 else (f"上周" if offset == -1 else f"偏移{offset}周")
    print(f"PK榜周结算发奖：weekOffset={offset}（{label}）", file=sys.stderr)


def _op_across_pk_week_rank_settle(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    offset = args.across_pk_week_rank_settle_offset  # 0=本周，-1=上周
    payload["url"] = "/service/room/internal/room-pk"
    payload["method"] = "settleAcrossPkWeekRank"
    params = payload.get("params")
    if not isinstance(params, list) or not params or not isinstance(params[0], dict):
        raise ValueError("payload.params 必须是非空数组，才能覆盖 params[0].value/txt")
    params[0]["value"] = str(offset)
    params[0]["txt"] = str(offset)
    params[0]["type"] = "int"
    label = "本周" if offset == 0 else (f"上周" if offset == -1 else f"偏移{offset}周")
    print(f"跨房PK周榜结算：weekOffset={offset}（{label}）", file=sys.stderr)


def _op_family_fund_reward_dispatch_clear(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    week_offset = 0 if args.family_fund_week_offset is None else args.family_fund_week_offset
    week_key = resolve_family_fund_week_key_with_offset(args.family_fund_week, week_offset=week_offset)
    payload["url"] = "/service/voga-mts-user-backdoor"
    payload["method"] = "execute"
    expr = build_family_fund_dispatch_lock_clear_expr(week_key)
    week_label = "本周" if week_offset == 0 else ("上周" if week_offset == -1 else f"偏移 {week_offset} 周")
    print(f"清除家族基金奖励下发记录: {week_label}（week_key={week_key}）", file=sys.stderr)
    set_backdoor_execute_expr(payload, expr)


def _op_family_fund_tier_cache_clear(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if not args.family_id:
        raise ValueError("清除家族基金档位缓存时，必须提供 --family-id")
    week_offset = 0 if args.family_fund_week_offset is None else args.family_fund_week_offset
    week_key = resolve_family_fund_week_key_with_offset(args.family_fund_week, week_offset=week_offset)
    payload["url"] = "/service/voga-mts-user-backdoor"
    payload["method"] = "execute"
    expr = build_family_fund_tier_cache_clear_expr(args.family_id, week_key)
    week_label = "本周" if week_offset == 0 else ("上周" if week_offset == -1 else f"偏移 {week_offset} 周")
    print(
        f"清除家族基金档位缓存: 家族 {args.family_id}，{week_label}（week_key={week_key}）",
        file=sys.stderr,
    )
    set_backdoor_execute_expr(payload, expr)


def _op_family_fund_reward_dispatch(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    offset = args.family_fund_reward_dispatch_offset  # 0=本周，-1=上周
    payload["key"] = "momo.bpm.biz.gameplatform.overseas-voga-mts-vas"
    payload["url"] = "/service/internal/user/family-moa"
    payload["method"] = "dispatchFamilyFundRewardTask"
    params = payload.get("params")
    if not isinstance(params, list) or not params or not isinstance(params[0], dict):
        raise ValueError("payload.params 必须是非空数组，才能覆盖 params[0].value/txt")
    params[0]["value"] = str(offset)
    params[0]["txt"] = str(offset)
    params[0]["type"] = "int"
    if len(params) > 1:
        payload["params"] = params[:1]
    label = "本周" if offset == 0 else (f"上周" if offset == -1 else f"偏移{offset}周")
    print(f"家族基金奖励下发：weekOffset={offset}（{label}）", file=sys.stderr)


def _op_pk_rank_query(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    # 复用 family fund week key 逻辑，去掉连字符得到 YYYYMMDDweek 格式
    raw_key = resolve_family_fund_week_key(args.pk_rank_query_week)  # -> "YYYYMMDD-week"
    week_part = raw_key.replace("-", "")  # -> "YYYYMMDDweek"
    redis_key = f"new:pk:week:rank:record:{week_part}"
    expr = f'context.getBean("roomClusterDao").get("1","{redis_key}")'
    payload["url"] = "/service/voga-mts-room-backdoor"
    payload["method"] = "execute"
    params = payload.get("params")
    if not isinstance(params, list) or not params or not isinstance(params[0], dict):
        raise ValueError("payload.params 必须是非空数组，才能覆盖 params[0].value/txt")
    params[0]["value"] = expr
    params[0]["txt"] = expr
    print(f"PK榜查询数值：redisKey={redis_key}", file=sys.stderr)


def _op_pk_rank_add(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if args.pk_rank_value is None:
        raise ValueError("增加 PK 榜值时，必须同时提供 --pk-rank-value")
    expr = f'context.getBean("pkRankService").handlePkRank("{args.pk_rank_user_id}",{args.pk_rank_value},"123",2)'
    payload["url"] = "/service/voga-mts-room-backdoor"
    payload["method"] = "execute"
    params = payload.get("params")
    if not isinstance(params, list) or not params or not isinstance(params[0], dict):
        raise ValueError("payload.params 必须是非空数组，才能覆盖 params[0].value/txt")
    params[0]["value"] = expr
    params[0]["txt"] = expr
    print(f"PK榜增加PK值：userId={args.pk_rank_user_id} value={args.pk_rank_value}", file=sys.stderr)


def _op_room_add_bots(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/room/internal/room-test-stage"
    payload["method"] = "addOnlineUsersToRoom"
    if args.room_bot_total is None or args.room_bot_on_mic is None:
        raise ValueError("增加房间机器人时，必须同时提供 --room-bot-total 与 --room-bot-on-mic")
    set_room_bot_params(
        payload,
        room_id=args.room_bot_room_id,
        total_bots=args.room_bot_total,
        on_mic_bots=args.room_bot_on_mic,
    )


def _op_room_online(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    room_id = str(args.room_online_room_id).strip()
    if not room_id:
        raise ValueError("增加房间在线人数：--room-online-room-id 不能为空")
    payload["url"] = "/service/room/internal/room-test-stage"
    payload["method"] = "addOnlineUsersToRoom"
    entry_limit = args.room_online_limit if args.room_online_limit is not None else 0
    auto_mic = args.room_online_mic if args.room_online_mic is not None else 0
    set_room_online_params(payload, room_id=room_id, entry_limit=entry_limit, auto_mic=auto_mic)
    print(
        f"增加房间在线人数：roomId={room_id} 进房上限={entry_limit}(0=不限) 自动上麦={auto_mic}(0=无)",
        file=sys.stderr,
    )


def _op_package_gift(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/voga-base-service-middle-gift-stage"
    payload["method"] = "addPackageGift"
    set_package_gift_params(
        payload,
        user_id=args.package_gift_user_id,
        product_num=args.package_gift_num,
        give_user_id=args.package_gift_give_user_id or "",
    )


def _anniversary_egg_mode(args: argparse.Namespace) -> bool:
    return (
        args.anniversary_egg_user_id is not None
        or args.anniversary_egg_room_id is not None
        or args.anniversary_egg_smash_count is not None
        or getattr(args, "anniversary_egg_remaining", None) is not None
    )


def _op_anniversary_egg_smash(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if not args.anniversary_egg_user_id:
        raise ValueError("3周年砸金蛋需提供 --anniversary-egg-user-id")
    from .anniversary_egg import get_remain_chance, resolve_own_room_id
    from .params import resolve_anniversary_egg_batch_count

    lang = getattr(args, "anniversary_egg_lang", None) or "en"
    room_id = (args.anniversary_egg_room_id or "").strip()
    if not room_id:
        room_id = resolve_own_room_id(args.anniversary_egg_user_id)
        args.anniversary_egg_room_id = room_id
        print(f"未传房间，默认自己的房间 roomId={room_id}", file=sys.stderr)

    remaining = getattr(args, "anniversary_egg_remaining", None)
    if remaining is None:
        try:
            remaining = get_remain_chance(args.anniversary_egg_user_id, room_id)
            print(f"当前剩余砸蛋次数 remain={remaining}", file=sys.stderr)
        except (RuntimeError, ValueError) as exc:
            print(f"查询剩余次数失败（仍继续砸蛋）: {exc}", file=sys.stderr)

    expected = resolve_anniversary_egg_batch_count(
        remaining=remaining,
        explicit_count=args.anniversary_egg_smash_count,
    )
    set_anniversary_egg_smash_params(
        payload,
        user_id=args.anniversary_egg_user_id,
        room_id=room_id,
        smash_count=args.anniversary_egg_smash_count,
        remaining=remaining,
        lang=lang,
    )
    print(
        f"3周年砸金蛋：userId={args.anniversary_egg_user_id} roomId={room_id} "
        f"lang={lang} 期望本批≈{expected}（实际次数以返回值/剩余差值为准）",
        file=sys.stderr,
    )


def _family_decrease_mode(args: argparse.Namespace) -> bool:
    return args.family_id is not None and args.family_decrease_exp is not None


def _family_fund_tier_mode(args: argparse.Namespace) -> bool:
    return args.family_fund_tier is not None


def _family_fund_contrib_mode(args: argparse.Namespace) -> bool:
    return args.family_fund_contrib is not None


def _family_fund_clear_mode(args: argparse.Namespace) -> bool:
    return args.family_fund_clear


def _family_fund_reward_dispatch_clear_mode(args: argparse.Namespace) -> bool:
    return args.family_fund_reward_dispatch_clear


def _family_fund_tier_cache_clear_mode(args: argparse.Namespace) -> bool:
    return args.family_fund_tier_cache_clear


def _family_member_fund_contrib_mode(args: argparse.Namespace) -> bool:
    return args.family_member_fund_user_id is not None and args.family_member_fund_contrib is not None


def _family_query_members_mode(args: argparse.Namespace) -> bool:
    return bool(args.family_query_members)


def _family_monster_reset_mode(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "family_monster_reset", False))


def _family_monster_detail_mode(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "family_monster_detail_family_id", None))


def _family_monster_room_damage_mode(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "family_monster_room_damage_user_id", None))


def _family_query_create_time_mode(args: argparse.Namespace) -> bool:
    return bool(args.family_query_create_time)


def _family_delete_mode(args: argparse.Namespace) -> bool:
    return bool(args.family_delete)


def _family_query_joined_mode(args: argparse.Namespace) -> bool:
    return args.family_query_joined_user_id is not None


def _family_add_mode(args: argparse.Namespace) -> bool:
    return (
        args.family_id is not None
        and not _family_decrease_mode(args)
        and not _family_fund_tier_mode(args)
        and not _family_fund_contrib_mode(args)
        and not _family_fund_clear_mode(args)
        and not _family_fund_tier_cache_clear_mode(args)
        and not _family_fund_reward_dispatch_clear_mode(args)
        and not _family_member_fund_contrib_mode(args)
        and not _family_query_members_mode(args)
        and not _family_monster_reset_mode(args)
        and not _family_monster_detail_mode(args)
        and not _family_monster_room_damage_mode(args)
        and not _family_query_create_time_mode(args)
        and not _family_delete_mode(args)
    )


def _op_family_query_members(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/internal/user/family-moa"
    payload["method"] = "getFamilyMembers"
    if not args.family_id:
        raise ValueError("查询家族成员时，必须提供 --family-id")
    set_family_members_query_params(payload, args.family_id)


def _op_family_monster_reset(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/vas/internal/family-monster"
    payload["method"] = "resetFamilyMonster"
    if not args.family_id:
        raise ValueError("重置家族怪兽进度时，必须提供 --family-id")
    set_family_monster_reset_params(payload, args.family_id)


def _op_family_monster_detail(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    family_id = str(getattr(args, "family_monster_detail_family_id", None) or "").strip()
    user_id = str(getattr(args, "family_monster_detail_user_id", None) or "").strip()
    if not family_id:
        raise ValueError("查家族怪兽等级血量时，必须提供 --family-monster-detail-family-id")
    if not user_id:
        raise ValueError("查家族怪兽等级血量时，必须提供 --family-monster-detail-user-id")
    payload["url"] = "/service/vas/internal/family-monster"
    payload["method"] = "getMonsterDetail"
    set_family_monster_detail_params(payload, family_id=family_id, user_id=user_id)


def _op_family_monster_room_damage(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(getattr(args, "family_monster_room_damage_user_id", None) or "").strip()
    room_id = str(getattr(args, "family_monster_room_damage_room_id", None) or "").strip()
    area = str(getattr(args, "family_monster_room_damage_area", None) or "MENA").strip().upper()
    if not user_id:
        raise ValueError("查房间怪兽伤害时，必须提供 --family-monster-room-damage-user-id")
    if not room_id:
        raise ValueError("查房间怪兽伤害时，必须提供 --family-monster-room-damage-room-id")
    set_family_monster_room_damage_params(payload, user_id=user_id, room_id=room_id, area=area)


def _op_family_query_create_time(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/internal/user/family-moa"
    payload["method"] = "getFamilyCreateTime"
    if not args.family_id:
        raise ValueError("查询家族创建时间时，必须提供 --family-id")
    set_family_create_time_query_params(payload, args.family_id)


def _op_family_query_joined(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/internal/user/family-moa"
    payload["method"] = "getUserJoinedFamily"
    set_user_joined_family_query_params(payload, args.family_query_joined_user_id)


def _family_pk_member_list_mode(args: argparse.Namespace) -> bool:
    return bool(
        getattr(args, "family_pk_member_list_user_id", None)
        or getattr(args, "family_pk_member_list_family_id", None)
    )


def _op_family_pk_member_list(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(getattr(args, "family_pk_member_list_user_id", None) or "").strip()
    family_id = str(getattr(args, "family_pk_member_list_family_id", None) or "").strip()
    date = str(getattr(args, "family_pk_member_list_date", None) or "").strip()
    offset = int(getattr(args, "family_pk_member_list_offset", None) or 0)
    limit = int(getattr(args, "family_pk_member_list_limit", None) or 20)
    area = str(getattr(args, "family_pk_member_list_area", None) or "MENA").strip().upper()
    if not date:
        first = (payload.get("params") or [{}])[0]
        if isinstance(first, dict) and isinstance(first.get("value"), dict):
            date = str(first["value"].get("date") or "").strip()
    if not user_id:
        raise ValueError("须提供 --family-pk-member-list-user-id")
    if not family_id:
        raise ValueError("须提供 --family-pk-member-list-family-id")
    if not date:
        raise ValueError("须提供 --family-pk-member-list-date 或在模板中设置 date")
    set_family_pk_member_list_params(
        payload,
        user_id=user_id,
        family_id=family_id,
        date=date,
        offset=offset,
        limit=limit,
        area=area,
    )


def _gift_panel_backpack_mode(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "gift_panel_backpack_user_id", None))


def _op_gift_panel_backpack(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(getattr(args, "gift_panel_backpack_user_id", None) or "").strip()
    room_id = str(getattr(args, "gift_panel_backpack_room_id", None) or "").strip() or None
    area = str(getattr(args, "gift_panel_backpack_area", None) or "MENA").strip().upper()
    service_url = str(getattr(args, "gift_panel_backpack_service_url", None) or "").strip() or None
    clear_hash = bool(getattr(args, "gift_panel_backpack_clear_hash", False))
    if not user_id:
        raise ValueError("须提供 --gift-panel-backpack-user-id")
    set_gift_panel_backpack_params(
        payload,
        user_id=user_id,
        room_id=room_id,
        area=area,
        clear_hash=clear_hash,
        service_url=service_url,
    )


def _treasure_hunter_prize_draw_mode(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "treasure_hunter_draw_user_id", None))


def _op_treasure_hunter_prize_draw(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(getattr(args, "treasure_hunter_draw_user_id", None) or "").strip()
    card_id = str(getattr(args, "treasure_hunter_draw_card_id", None) or "").strip()
    if not card_id:
        first = (payload.get("params") or [{}])[0]
        if isinstance(first, dict) and isinstance(first.get("value"), dict):
            card_id = str(first["value"].get("cardId") or "").strip()
    if not card_id:
        raise ValueError("须提供 --treasure-hunter-draw-card-id 或在模板中设置 cardId")
    set_treasure_hunter_prize_draw_params(payload, user_id=user_id, card_id=card_id)


def _family_pk_page_mode(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "family_pk_page_user_id", None))


def _op_family_pk_page(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(getattr(args, "family_pk_page_user_id", None) or "").strip()
    date = str(getattr(args, "family_pk_page_date", None) or "").strip()
    area = str(getattr(args, "family_pk_page_area", None) or "MENA").strip().upper()
    if not date:
        first = (payload.get("params") or [{}])[0]
        if isinstance(first, dict) and isinstance(first.get("value"), dict):
            date = str(first["value"].get("date") or "").strip()
    if not date:
        raise ValueError("须提供 --family-pk-page-date 或在模板中设置 date")
    set_family_pk_page_params(payload, user_id=user_id, date=date, area=area)


def _pk_atm_match_reward_detail_mode(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "pk_atm_reward_detail_user_id", None))


def _op_pk_atm_match_reward_detail(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    from .pk_atm import resolve_latest_pk_id

    user_id = str(getattr(args, "pk_atm_reward_detail_user_id", None) or "").strip()
    room_id = str(getattr(args, "pk_atm_reward_detail_room_id", None) or "").strip()
    pk_id = str(getattr(args, "pk_atm_reward_detail_pk_id", None) or "").strip()
    area = str(getattr(args, "pk_atm_reward_detail_area", None) or "MENA").strip().upper()
    auto_pk = getattr(args, "pk_atm_reward_detail_pk_id_auto", False) or pk_id.lower() in {
        "auto",
        "latest",
        "recent",
    }
    if auto_pk or not pk_id:
        pk_id, source = resolve_latest_pk_id(user_id, room_id)
        print(f"自动解析 pkId={pk_id} ({source})", file=sys.stderr)
    set_pk_atm_match_reward_detail_params(
        payload, user_id=user_id, room_id=room_id, pk_id=pk_id, area=area
    )


def _pk_atm_withdraw_rank_mode(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "pk_atm_withdraw_rank_user_id", None))


def _op_pk_atm_withdraw_rank(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(getattr(args, "pk_atm_withdraw_rank_user_id", None) or "").strip()
    cycle = str(getattr(args, "pk_atm_withdraw_rank_cycle", None) or "1").strip()
    area = str(getattr(args, "pk_atm_withdraw_rank_area", None) or "MENA").strip().upper()
    set_pk_atm_withdraw_rank_params(payload, user_id=user_id, cycle=cycle, area=area)


def _room_member_add_mode(args: argparse.Namespace) -> bool:
    return bool(
        getattr(args, "room_member_room_id", None) or getattr(args, "room_member_user_id", None)
    )


def _op_room_member_add(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/voga-mts-room-backdoor"
    payload["method"] = "execute"
    room_id = str(getattr(args, "room_member_room_id", None) or "").strip()
    user_id = str(getattr(args, "room_member_user_id", None) or "").strip()
    area = str(getattr(args, "room_member_area", None) or "MENA").strip().upper()
    if not room_id or not user_id:
        raise ValueError("快速添加房间成员须提供 --room-member-room-id 与 --room-member-user-id")
    expr = build_room_member_join_expr(room_id, user_id, area)
    print(f"房间成员快速添加 roomId={room_id} userId={user_id} area={area}", file=sys.stderr)
    set_backdoor_execute_expr(payload, expr)


def _op_family_leave(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/external/user/family-api"
    payload["method"] = "leave"
    user_id = str(args.family_leave_user_id).strip()
    if not user_id:
        raise ValueError("移除家族成员时 userId 不能为空")
    print(f"移除家族成员 userId={user_id}", file=sys.stderr)
    set_family_leave_params(payload, user_id)


def _family_kick_mode(args: argparse.Namespace) -> bool:
    return bool(
        getattr(args, "family_kick_operator_id", None)
        or getattr(args, "family_kick_remote_id", None)
    )


def _op_family_kick(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/external/user/family-api"
    payload["method"] = "removeMember"
    operator_id = str(getattr(args, "family_kick_operator_id", None) or "").strip()
    remote_id = str(getattr(args, "family_kick_remote_id", None) or "").strip()
    family_id = str(getattr(args, "family_id", None) or "").strip()
    if not operator_id or not remote_id or not family_id:
        raise ValueError(
            "踢出成员须提供 --family-kick-operator-id、--family-kick-remote-id，"
            "以及已解析的 --family-id"
        )
    set_family_kick_member_params(
        payload,
        family_id=family_id,
        operator_id=operator_id,
        remote_id=remote_id,
    )


def _op_family_delete(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/external/user/family-api"
    payload["method"] = "deleteFamily"
    if not args.family_id:
        raise ValueError("解散家族时，必须提供 --family-id")
    owner_user_id = str(args.family_delete_owner_id or "").strip()
    if not owner_user_id:
        raise ValueError("解散家族时，必须提供 --family-delete-owner-id（族长 userId）")
    print(f"解散家族 familyId={args.family_id} ownerUserId={owner_user_id}", file=sys.stderr)
    set_family_delete_params(payload, args.family_id, owner_user_id)


def _op_user_follow(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    uid = str(args.follow_uid or "").strip()
    remote_uid = str(args.follow_remote_uid or "").strip()
    if not uid or not remote_uid:
        raise ValueError("关注好友须同时提供 --follow-uid 与 --follow-remote-uid")
    if uid == remote_uid:
        raise ValueError("uid 与 remoteUid 不能相同")
    if args.follow_mutual:
        raise ValueError("互关成为好友请直接执行 --follow-mutual（会连续调用两次 addUserRelation）")
    print(f"关注: {uid} -> {remote_uid}", file=sys.stderr)
    set_user_follow_params(payload, uid, remote_uid)


def _feed_comment_mode(args: argparse.Namespace) -> bool:
    return (
        args.feed_comment_user_id is not None
        or args.feed_comment_feed_id is not None
        or args.feed_comment_content is not None
    )


def _feed_like_feed_mode(args: argparse.Namespace) -> bool:
    return (
        args.feed_like_user_id is not None
        or args.feed_like_feed_id is not None
    )


def _feed_publish_mode(args: argparse.Namespace) -> bool:
    return any(
        getattr(args, name, None) is not None
        for name in (
            "feed_publish_user_id",
            "feed_publish_text",
            "feed_publish_original_feed_id",
        )
    )


def _room_channel_emote_mode(args: argparse.Namespace) -> bool:
    return getattr(args, "room_chat_emote_json", None) is not None or getattr(
        args, "room_chat_emote_name", None
    ) is not None


def _room_channel_message_mode(args: argparse.Namespace) -> bool:
    return getattr(args, "room_chat_text", None) is not None


def _room_apply_seat_mode(args: argparse.Namespace) -> bool:
    return (
        getattr(args, "room_apply_seat_user_id", None) is not None
        or getattr(args, "room_apply_seat_room_id", None) is not None
        or getattr(args, "room_apply_seat_id", None) is not None
    )


def _room_leave_seat_mode(args: argparse.Namespace) -> bool:
    return getattr(args, "room_leave_seat_user_id", None) is not None or getattr(
        args, "room_leave_seat_room_id", None
    ) is not None


def _room_red_packet_send_mode(args: argparse.Namespace) -> bool:
    return any(
        getattr(args, name, None) is not None
        for name in (
            "red_packet_send_user_id",
            "red_packet_send_room_id",
            "red_packet_send_diamond_amount",
            "red_packet_send_count",
        )
    )


def _op_room_red_packet_send(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(getattr(args, "red_packet_send_user_id", None) or "").strip()
    room_id = str(getattr(args, "red_packet_send_room_id", None) or "").strip()
    diamond = getattr(args, "red_packet_send_diamond_amount", None)
    count = getattr(args, "red_packet_send_count", None)
    if not user_id or not room_id:
        raise ValueError("发红包须提供 --red-packet-send-user-id、--red-packet-send-room-id")
    if diamond is None or count is None:
        raise ValueError("发红包须提供 --red-packet-send-diamond-amount、--red-packet-send-count")
    set_room_red_packet_send_params(
        payload,
        user_id,
        room_id,
        int(diamond),
        int(count),
        target_type=int(getattr(args, "red_packet_send_target_type", None) or 1),
        condition_type=int(getattr(args, "red_packet_send_condition_type", None) or 1),
        delay_second=int(getattr(args, "red_packet_send_delay_second", None) or 0),
        member_level=int(getattr(args, "red_packet_send_member_level", None) or 0),
        lang=str(getattr(args, "red_packet_send_lang", None) or "en"),
        area=str(getattr(args, "red_packet_send_area", None) or "MENA"),
        os_name=str(getattr(args, "red_packet_send_os", None) or "ios"),
    )


def _room_red_packet_claim_mode(args: argparse.Namespace) -> bool:
    return any(
        getattr(args, name, None) is not None
        for name in (
            "red_packet_claim_user_id",
            "red_packet_claim_room_id",
            "red_packet_claim_packet_id",
        )
    )


def _op_room_red_packet_claim(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(getattr(args, "red_packet_claim_user_id", None) or "").strip()
    room_id = str(getattr(args, "red_packet_claim_room_id", None) or "").strip()
    packet_id = str(getattr(args, "red_packet_claim_packet_id", None) or "").strip()
    if not user_id or not room_id or not packet_id:
        raise ValueError(
            "抢红包须提供 --red-packet-claim-user-id、--red-packet-claim-room-id、--red-packet-claim-packet-id"
        )
    set_room_red_packet_claim_params(
        payload,
        user_id,
        room_id,
        packet_id,
        lang=str(getattr(args, "red_packet_claim_lang", None) or "en"),
        area=str(getattr(args, "red_packet_claim_area", None) or "MENA"),
        os_name=str(getattr(args, "red_packet_claim_os", None) or "ios"),
    )


def _room_create_mode(args: argparse.Namespace) -> bool:
    return getattr(args, "room_create_user_id", None) is not None


def _op_room_create(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.room_create_user_id or "").strip()
    if not user_id:
        raise ValueError("创建房间须提供 --room-create-user-id")
    set_room_create_params(
        payload,
        user_id,
        lang=str(args.room_create_lang or "en"),
        area=str(args.room_create_area or "MENA"),
        os_name=str(args.room_create_os or "android"),
        country=str(args.room_create_country or "B1"),
    )


def _room_enter_room_mode(args: argparse.Namespace) -> bool:
    return getattr(args, "room_enter_room_user_id", None) is not None or getattr(
        args, "room_enter_room_room_id", None
    ) is not None


def _op_room_enter_room(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.room_enter_room_user_id or "").strip()
    room_id = str(args.room_enter_room_room_id or "").strip()
    if not user_id or not room_id:
        raise ValueError("进房须提供 --room-enter-room-user-id、--room-enter-room-room-id")
    set_room_enter_room_params(
        payload,
        user_id,
        room_id,
        lang=str(args.room_enter_room_lang or "en"),
        area=str(args.room_enter_room_area or "MENA"),
        os_name=str(args.room_enter_room_os or "android"),
        country=str(args.room_enter_room_country or "B1"),
    )


def _room_enter_basic_mode(args: argparse.Namespace) -> bool:
    return getattr(args, "room_enter_basic_user_id", None) is not None or getattr(
        args, "room_enter_basic_room_id", None
    ) is not None


def _op_room_enter_basic(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.room_enter_basic_user_id or "").strip()
    room_id = str(args.room_enter_basic_room_id or "").strip()
    if not user_id or not room_id:
        raise ValueError("进房基础信息须提供 --room-enter-basic-user-id、--room-enter-basic-room-id")
    set_room_enter_room_basic_info_params(
        payload,
        user_id,
        room_id,
        lang=str(args.room_enter_basic_lang or "en"),
        area=str(args.room_enter_basic_area or "MENA"),
        os_name=str(args.room_enter_basic_os or "android"),
        country=str(args.room_enter_basic_country or "B1"),
    )


def _room_leave_room_mode(args: argparse.Namespace) -> bool:
    return getattr(args, "room_leave_room_user_id", None) is not None or getattr(
        args, "room_leave_room_room_id", None
    ) is not None


def _op_room_leave_room(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.room_leave_room_user_id or "").strip()
    room_id = str(args.room_leave_room_room_id or "").strip()
    if not user_id or not room_id:
        raise ValueError("退房须提供 --room-leave-room-user-id、--room-leave-room-room-id")
    set_room_leave_room_params(
        payload,
        user_id,
        room_id,
        lang=str(args.room_leave_room_lang or "en"),
        area=str(args.room_leave_room_area or "MENA"),
        os_name=str(args.room_leave_room_os or "android"),
        country=str(args.room_leave_room_country or "B1"),
    )


def _room_close_status_mode(args: argparse.Namespace) -> bool:
    return (
        getattr(args, "room_close_status_user_id", None) is not None
        or getattr(args, "room_close_status_room_id", None) is not None
        or getattr(args, "room_close_status", None) is not None
    )


def _op_room_close_status(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    from .anniversary_egg import resolve_own_room_id

    user_id = str(args.room_close_status_user_id or "").strip()
    room_id = str(args.room_close_status_room_id or "").strip()
    status = getattr(args, "room_close_status", None)
    if status is None:
        raise ValueError("须提供 --room-close-status（0 开启 / 1 关闭）")
    if not user_id or not room_id:
        raise ValueError("须提供 --room-close-status-user-id、--room-close-status-room-id")
    owned_room_id = resolve_own_room_id(user_id)
    if owned_room_id != room_id:
        raise ValueError(
            f"操作人须为房主：operator={user_id} ownedRoomId={owned_room_id} roomId={room_id}"
        )
    set_room_close_status_params(
        payload,
        user_id,
        room_id,
        status,
        lang=str(args.room_close_status_lang or "en"),
        area=str(args.room_close_status_area or "MENA"),
        os_name=str(args.room_close_status_os or "android"),
        country=str(args.room_close_status_country or "B1"),
    )


def _room_kick_out_list_mode(args: argparse.Namespace) -> bool:
    return (
        getattr(args, "room_kick_out_list_user_id", None) is not None
        or getattr(args, "room_kick_out_list_room_id", None) is not None
    )


def _op_room_kick_out_list(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.room_kick_out_list_user_id or "").strip()
    room_id = str(args.room_kick_out_list_room_id or "").strip()
    if not user_id or not room_id:
        raise ValueError(
            "踢出名单列表须提供 --room-kick-out-list-user-id、--room-kick-out-list-room-id"
        )
    offset_raw = getattr(args, "room_kick_out_list_offset", None)
    offset = int(offset_raw) if offset_raw is not None else 0
    set_room_kick_out_list_params(
        payload,
        user_id,
        room_id,
        offset=offset,
        lang=str(args.room_kick_out_list_lang or "en"),
        area=str(args.room_kick_out_list_area or "MENA"),
        os_name=str(args.room_kick_out_list_os or "android"),
        country=str(args.room_kick_out_list_country or "B1"),
    )


def _room_kick_out_remove_mode(args: argparse.Namespace) -> bool:
    return (
        getattr(args, "room_kick_out_remove_user_id", None) is not None
        or getattr(args, "room_kick_out_remove_room_id", None) is not None
        or getattr(args, "room_kick_out_remove_remote_user_id", None) is not None
    )


def _op_room_kick_out_remove(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    from .anniversary_egg import resolve_own_room_id

    user_id = str(args.room_kick_out_remove_user_id or "").strip()
    room_id = str(args.room_kick_out_remove_room_id or "").strip()
    remote_id = str(args.room_kick_out_remove_remote_user_id or "").strip()
    if not user_id or not room_id or not remote_id:
        raise ValueError(
            "移除踢出名单须提供 --room-kick-out-remove-user-id、"
            "--room-kick-out-remove-room-id、--room-kick-out-remove-remote-user-id"
        )
    owned_room_id = resolve_own_room_id(user_id)
    if owned_room_id != room_id:
        raise ValueError(
            f"移除踢出名单操作人须为房主：operator={user_id} ownedRoomId={owned_room_id} roomId={room_id}"
        )
    set_room_kick_out_remove_params(
        payload,
        user_id,
        room_id,
        remote_id,
        lang=str(args.room_kick_out_remove_lang or "en"),
        area=str(args.room_kick_out_remove_area or "MENA"),
        os_name=str(args.room_kick_out_remove_os or "android"),
        country=str(args.room_kick_out_remove_country or "B1"),
    )


def _room_kick_user_mode(args: argparse.Namespace) -> bool:
    return (
        getattr(args, "room_kick_user_id", None) is not None
        or getattr(args, "room_kick_room_id", None) is not None
        or getattr(args, "room_kick_remote_user_id", None) is not None
    )


def _op_room_kick_user(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    from .anniversary_egg import resolve_own_room_id

    user_id = str(args.room_kick_user_id or "").strip()
    room_id = str(args.room_kick_room_id or "").strip()
    remote_id = str(args.room_kick_remote_user_id or "").strip()
    if not user_id or not room_id or not remote_id:
        raise ValueError(
            "踢人须提供 --room-kick-user-id、--room-kick-room-id、--room-kick-remote-user-id"
        )
    if user_id == remote_id:
        raise ValueError("房主不能踢出自己")
    owned_room_id = resolve_own_room_id(user_id)
    if owned_room_id != room_id:
        raise ValueError(
            f"踢人操作人须为房主：operator={user_id} ownedRoomId={owned_room_id} roomId={room_id}"
        )
    set_room_kick_user_params(
        payload,
        user_id,
        room_id,
        remote_id,
        kick_duration_hours=str(getattr(args, "room_kick_duration_hours", None) or "1"),
        source=str(getattr(args, "room_kick_source", None) or "popup"),
        req_source=str(getattr(args, "room_kick_req_source", None) or "mini_profile"),
        lang=str(args.room_kick_lang or "en"),
        area=str(args.room_kick_area or "MENA"),
        os_name=str(args.room_kick_os or "android"),
        country=str(args.room_kick_country or "B1"),
    )


def _room_blacklist_remove_mode(args: argparse.Namespace) -> bool:
    return (
        getattr(args, "room_blacklist_remove_user_id", None) is not None
        or getattr(args, "room_blacklist_remove_room_id", None) is not None
        or getattr(args, "room_blacklist_remove_remote_user_id", None) is not None
    )


def _op_room_blacklist_remove(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    from .anniversary_egg import resolve_own_room_id

    user_id = str(args.room_blacklist_remove_user_id or "").strip()
    room_id = str(args.room_blacklist_remove_room_id or "").strip()
    remote_id = str(args.room_blacklist_remove_remote_user_id or "").strip()
    if not user_id or not room_id or not remote_id:
        raise ValueError(
            "移除黑名单须提供 --room-blacklist-remove-user-id、"
            "--room-blacklist-remove-room-id、--room-blacklist-remove-remote-user-id"
        )
    owned_room_id = resolve_own_room_id(user_id)
    if owned_room_id != room_id:
        raise ValueError(
            f"移除黑名单操作人须为房主：operator={user_id} ownedRoomId={owned_room_id} roomId={room_id}"
        )
    set_room_blacklist_remove_params(
        payload,
        user_id,
        room_id,
        remote_id,
        lang=str(args.room_blacklist_remove_lang or "en"),
        area=str(args.room_blacklist_remove_area or "MENA"),
        os_name=str(args.room_blacklist_remove_os or "android"),
        country=str(args.room_blacklist_remove_country or "B1"),
    )


def _room_clear_room_msg_mode(args: argparse.Namespace) -> bool:
    return (
        getattr(args, "room_clear_user_id", None) is not None
        or getattr(args, "room_clear_room_id", None) is not None
    )


def _op_room_clear_room_msg(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.room_clear_user_id or "").strip()
    room_id = str(args.room_clear_room_id or "").strip()
    if not user_id or not room_id:
        raise ValueError("清屏须提供 --room-clear-user-id 与 --room-clear-room-id")
    set_room_clear_room_msg_params(
        payload,
        user_id,
        room_id,
        lang=str(args.room_clear_lang or "en"),
        area=str(args.room_clear_area or "MENA"),
        os_name=str(args.room_clear_os or "android"),
        country=str(args.room_clear_country or "B1"),
    )


def _op_room_leave_seat(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.room_leave_seat_user_id or "").strip()
    room_id = str(args.room_leave_seat_room_id or "").strip()
    if not user_id or not room_id:
        raise ValueError("下麦须提供 --room-leave-seat-user-id、--room-leave-seat-room-id")
    set_room_leave_seat_params(
        payload,
        user_id,
        room_id,
        lang=str(args.room_leave_seat_lang or "en"),
        area=str(args.room_leave_seat_area or "MENA"),
        os_name=str(args.room_leave_seat_os or "android"),
        country=str(args.room_leave_seat_country or "B1"),
    )


def _op_room_apply_seat(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.room_apply_seat_user_id or "").strip()
    room_id = str(args.room_apply_seat_room_id or "").strip()
    seat_id = args.room_apply_seat_id
    if not user_id or not room_id or seat_id is None:
        raise ValueError("上麦须提供 --room-apply-seat-user-id、--room-apply-seat-room-id、--room-apply-seat-id")
    set_room_apply_seat_params(
        payload,
        user_id,
        room_id,
        seat_id,
        lang=str(args.room_apply_seat_lang or "en"),
        area=str(args.room_apply_seat_area or "MENA"),
        os_name=str(args.room_apply_seat_os or "android"),
        country=str(args.room_apply_seat_country or "B1"),
    )


def _room_channel_image_mode(args: argparse.Namespace) -> bool:
    return getattr(args, "room_chat_image_url", None) is not None


def _p2p_message_mode(args: argparse.Namespace) -> bool:
    if getattr(args, "p2p_from_uid", None) is not None or getattr(args, "p2p_to_uid", None) is not None:
        return True
    if getattr(args, "p2p_greet", False):
        return True
    return any(
        getattr(args, name, None) is not None
        for name in (
            "p2p_text",
            "p2p_url",
            "p2p_thumb_url",
            "p2p_cover_url",
            "p2p_audio_time",
            "p2p_video_time",
            "p2p_wh_ratio",
            "p2p_custom_event_id",
            "p2p_custom_data_json",
            "p2p_custom_preset",
            "p2p_goto_text",
            "p2p_goto_click",
        )
    )


def _op_feed_publish(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.feed_publish_user_id or "").strip()
    text = str(args.feed_publish_text or "").strip()
    original_feed_id = str(args.feed_publish_original_feed_id or "").strip() or None
    if not user_id:
        raise ValueError("发动态须提供 --feed-publish-user-id")
    if not text and not original_feed_id:
        raise ValueError("发动态须提供 --feed-publish-text 或 --feed-publish-original-feed-id")
    topic_id = str(getattr(args, "feed_publish_topic_id", None) or "").strip() or None
    print(
        f"发动态: userId={user_id} text={text[:40] if text else '(repost)'} "
        f"scope={args.feed_publish_scope or 'public'} topicId={topic_id or '(none)'}",
        file=sys.stderr,
    )
    set_feed_publish_params(
        payload,
        user_id,
        text,
        scope=str(args.feed_publish_scope or ""),
        source=str(args.feed_publish_source or "discover"),
        area=str(args.feed_publish_area or "MENA"),
        lang=str(args.feed_publish_lang or "en"),
        os_name=str(args.feed_publish_os or "android"),
        original_feed_id=original_feed_id,
        topic_id=topic_id,
    )


def _op_feed_comment(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.feed_comment_user_id or "").strip()
    feed_id = str(args.feed_comment_feed_id or "").strip()
    content = str(args.feed_comment_content or "").strip()
    if not user_id or not feed_id or not content:
        raise ValueError(
            "帖子评论须同时提供 --feed-comment-user-id、--feed-comment-feed-id、--feed-comment-content"
        )
    print(f"帖子评论: userId={user_id} feedId={feed_id} content={content[:40]}", file=sys.stderr)
    set_feed_comment_params(
        payload,
        user_id,
        feed_id,
        content,
        source=str(args.feed_comment_source or "discover"),
        area=str(args.feed_comment_area or "MENA"),
        lang=str(args.feed_comment_lang or "en"),
        os_name=str(args.feed_comment_os or "android"),
    )


def _op_feed_like_feed(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.feed_like_user_id or "").strip()
    feed_id = str(args.feed_like_feed_id or "").strip()
    if not user_id or not feed_id:
        raise ValueError(
            "帖子点赞须同时提供 --feed-like-user-id、--feed-like-feed-id"
        )
    print(f"帖子点赞: userId={user_id} feedId={feed_id}", file=sys.stderr)
    set_feed_like_feed_params(
        payload,
        user_id,
        feed_id,
        area=str(args.feed_like_area or "MENA"),
        lang=str(args.feed_like_lang or "en"),
        os_name=str(args.feed_like_os or "android"),
    )


def _op_room_channel_emote(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.room_chat_user_id or "").strip()
    room_id = str(args.room_chat_room_id or "").strip()
    emote_json = str(args.room_chat_emote_json or "").strip()
    emote_name = str(args.room_chat_emote_name or "").strip()
    if not user_id or not room_id or (not emote_json and not emote_name):
        raise ValueError(
            "房间公屏表情须同时提供 --room-chat-user-id、--room-chat-room-id，"
            "以及 --room-chat-emote-name 或 --room-chat-emote-json"
        )
    print(
        f"房间公屏表情: userId={user_id} roomId={room_id} emote={emote_name or emote_json[:80]}",
        file=sys.stderr,
    )
    set_room_channel_emote_params(
        payload,
        user_id,
        room_id,
        emote_json or None,
        emote_name=emote_name or None,
        event_id=str(args.room_chat_event_id or "1831"),
        source=str(args.room_chat_source or "0"),
        lang=str(args.room_chat_lang or "en"),
        area=str(args.room_chat_area or "MENA"),
        os_name=str(args.room_chat_os or "android"),
    )


def _op_room_channel_message(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.room_chat_user_id or "").strip()
    room_id = str(args.room_chat_room_id or "").strip()
    text = str(args.room_chat_text or "").strip()
    if not user_id or not room_id or not text:
        raise ValueError("房间公屏消息须同时提供 --room-chat-user-id、--room-chat-room-id 与 --room-chat-text")
    print(f"房间公屏消息: userId={user_id} roomId={room_id} text={text}", file=sys.stderr)
    set_room_channel_message_params(
        payload,
        user_id,
        room_id,
        text,
        event_id=str(args.room_chat_event_id or "816"),
        source=str(args.room_chat_source or "0"),
        lang=str(args.room_chat_lang or "en"),
        area=str(args.room_chat_area or "MENA"),
        os_name=str(args.room_chat_os or "android"),
    )


def _op_room_channel_image(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.room_chat_user_id or "").strip()
    room_id = str(args.room_chat_room_id or "").strip()
    image_url = str(args.room_chat_image_url or "").strip()
    if not user_id or not room_id or not image_url:
        raise ValueError(
            "房间公屏图片须同时提供 --room-chat-user-id、--room-chat-room-id 与 --room-chat-image-url"
        )
    print(f"房间公屏图片: userId={user_id} roomId={room_id} imageUrl={image_url[:80]}", file=sys.stderr)
    set_room_channel_image_params(
        payload,
        user_id,
        room_id,
        image_url,
        event_id=str(args.room_chat_event_id or "891"),
        lang=str(args.room_chat_lang or "en"),
        area=str(args.room_chat_area or "MENA"),
        os_name=str(args.room_chat_os or "android"),
    )


def _room_dismiss_mode(args: argparse.Namespace) -> bool:
    return bool(getattr(args, "room_dismiss", False))


def _op_room_dismiss(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(args.room_dismiss_user_id or "").strip()
    room_id = str(args.room_dismiss_room_id or "").strip()
    if not user_id or not room_id:
        raise ValueError("解散房间须同时提供 --room-dismiss-user-id 与 --room-dismiss-room-id")
    print(f"解散房间: userId={user_id} roomId={room_id}", file=sys.stderr)
    set_room_dismiss_params(
        payload,
        user_id,
        room_id,
        lang=str(args.room_dismiss_lang or "en"),
        area=str(args.room_dismiss_area or "MENA"),
        os_name=str(args.room_dismiss_os or "android"),
    )


def _op_p2p_message(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    from_uid = str(args.p2p_from_uid or "").strip()
    to_uid = str(args.p2p_to_uid or "").strip()
    msg_type = str(args.p2p_type or "TEXT").strip().upper()
    if not from_uid or not to_uid:
        raise ValueError("私聊发消息须同时提供 --p2p-from-uid 与 --p2p-to-uid")
    custom_data: dict[str, Any] | None = None
    if args.p2p_custom_data_json:
        raw = str(args.p2p_custom_data_json).strip()
        parsed = json.loads(raw)
        if not isinstance(parsed, dict):
            raise ValueError("--p2p-custom-data-json 必须是 JSON object")
        custom_data = parsed
    is_greet = 1 if getattr(args, "p2p_greet", False) else 0
    action = "打招呼" if is_greet else "私聊发消息"
    print(f"{action}: {from_uid} -> {to_uid} type={msg_type}", file=sys.stderr)
    set_p2p_message_params(
        payload,
        from_uid,
        to_uid,
        msg_type,
        text=args.p2p_text,
        url=args.p2p_url,
        thumb_url=args.p2p_thumb_url,
        cover_url=args.p2p_cover_url,
        audio_time=args.p2p_audio_time,
        video_time=args.p2p_video_time,
        wh_ratio=args.p2p_wh_ratio,
        custom_event_id=args.p2p_custom_event_id,
        custom_data=custom_data,
        custom_preset=args.p2p_custom_preset,
        goto_text=args.p2p_goto_text,
        goto_click=args.p2p_goto_click,
        send_mode=args.p2p_send_mode,
        is_greet=is_greet,
    )


def _op_family_member_fund_contrib(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/internal/user/family-moa"
    payload["method"] = "batchIncrFundContribution"
    if not args.family_id:
        raise ValueError("给成员增加家族基金贡献值时，必须提供 --family-id")
    week_key = resolve_family_fund_week_key(args.family_fund_week)
    user_id = str(args.family_member_fund_user_id).strip()
    contrib = args.family_member_fund_contrib
    api_value = family_member_fund_api_value(contrib)
    print(
        f"成员 {user_id} 增加家族基金贡献值 {contrib}，周期: {week_key}（API 传值 {api_value}）",
        file=sys.stderr,
    )
    set_family_member_fund_contrib_params(
        payload,
        family_id=args.family_id,
        week_key=week_key,
        user_contributions={user_id: contrib},
    )


def _op_family_fund_clear(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/voga-mts-user-backdoor"
    payload["method"] = "execute"
    if not args.family_id:
        raise ValueError("清除家族基金贡献值时，必须提供 --family-id")
    week_offset = 0 if args.family_fund_week_offset is None else args.family_fund_week_offset
    week_label = "本周" if week_offset == 0 else ("上周" if week_offset == -1 else f"偏移 {week_offset} 周")
    expr = build_family_fund_clear_expr(args.family_id, week_offset)
    print(f"清除家族基金贡献值: {week_label}（week_offset={week_offset}）", file=sys.stderr)
    set_backdoor_execute_expr(payload, expr)


def _op_family_fund_contrib(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/voga-mts-user-backdoor"
    payload["method"] = "execute"
    if not args.family_id:
        raise ValueError("家族基金贡献值操作时，必须提供 --family-id")
    week_key = resolve_family_fund_week_key(args.family_fund_week)
    expr = build_family_fund_contrib_expr(args.family_id, args.family_fund_contrib, week_key)
    if args.family_fund_contrib == 0:
        print(f"查询家族基金贡献值，周期: {week_key}", file=sys.stderr)
    else:
        print(f"家族基金周期: {week_key}", file=sys.stderr)
    set_backdoor_execute_expr(payload, expr)


def _op_family_fund_tier(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/voga-mts-user-backdoor"
    payload["method"] = "execute"
    family_ids = args.family_fund_ids if args.family_fund_ids else args.family_id
    if not family_ids:
        raise ValueError("设置家族基金档位时，必须提供 --family-id 或 --family-fund-ids")
    if isinstance(family_ids, str):
        ids = [item.strip() for item in family_ids.split(",") if item.strip()]
    else:
        ids = [str(item).strip() for item in family_ids if str(item).strip()]
    flag = 0 if args.family_fund_tier_flag is None else args.family_fund_tier_flag
    expr = build_family_fund_tier_set_expr(ids, args.family_fund_tier, flag)
    print(f"设置家族基金档位: {args.family_fund_tier}，家族: {','.join(ids)}，flag={flag}", file=sys.stderr)
    set_backdoor_execute_expr(payload, expr)


def _op_family_decrease_exp(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/internal/user/family-moa"
    payload["method"] = "decreaseFamilyActiveValue"
    set_family_decrease_exp_params(payload, family_id=args.family_id, decrease_exp=args.family_decrease_exp)


def _op_family_exp(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/internal/user/family-moa"
    payload["method"] = "addFamilyActiveValueBySystem"

    if args.family_query_current:
        set_family_exp_params(payload, family_id=args.family_id, exp_delta=0)
        return
    if args.family_exp is not None:
        set_family_exp_params(payload, family_id=args.family_id, exp_delta=args.family_exp)
        return
    if args.family_level is not None:
        current = args.family_current_exp if args.family_current_exp is not None else 0
        delta, _, message = describe_level_upgrade_plan(
            level=args.family_level,
            current_exp=current,
            thresholds=family_level_thresholds(),
            label="家族",
            mode=args.level_exp_mode,
        )
        print(message, file=sys.stderr)
        set_family_exp_params(payload, family_id=args.family_id, exp_delta=delta)
        return
    raise ValueError("提供了 --family-id 时，必须同时提供 --family-exp、--family-level 或 --family-query-current")


def _op_noble(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload["url"] = "/service/voga-mts-user-wealth-charm-level-stage"
    payload["method"] = "incrNobelLevel"

    if args.noble_exp is not None:
        set_noble_params(payload, user_id=args.noble_user_id, noble_exp_delta=args.noble_exp)
        return
    if args.noble_level is not None:
        current = args.noble_current_exp if args.noble_current_exp is not None else 0
        delta, _, message = describe_level_upgrade_plan(
            level=args.noble_level,
            current_exp=current,
            thresholds=noble_level_thresholds(),
            label="贵族",
            mode=args.level_exp_mode,
        )
        print(message, file=sys.stderr)
        set_noble_params(payload, user_id=args.noble_user_id, noble_exp_delta=delta)
        return
    raise ValueError("提供了 --noble-user-id 时，必须同时提供 --noble-exp 或 --noble-level")


def _op_vip(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    payload.setdefault("url", "/service/voga-mts-user-vip-stage")
    payload.setdefault("method", "addVipValue")

    if args.vip_query_current:
        set_vip_info_query_params(payload, user_id=args.vip_user_id)
        return
    if args.vip_exp is not None:
        if args.vip_exp < 0:
            raise ValueError("vip_exp 不能为负数")
        set_vip_params(payload, user_id=args.vip_user_id, vip_exp_delta=args.vip_exp)
        return
    if args.vip_level is not None:
        current = args.vip_current_exp if args.vip_current_exp is not None else 0
        delta, _, message = describe_level_upgrade_plan(
            level=args.vip_level,
            current_exp=current,
            thresholds=vip_level_thresholds(),
            label="VIP",
            mode=args.level_exp_mode,
        )
        print(message, file=sys.stderr)
        set_vip_params(payload, user_id=args.vip_user_id, vip_exp_delta=delta)
        return
    raise ValueError("提供了 --vip-user-id 时，必须同时提供 --vip-exp 或 --vip-level 或 --vip-query-current")


def _resolve_intimate_id_from_args(args: argparse.Namespace, user_id: str | None) -> str:
    intimate_id = str(getattr(args, "intimate_id", None) or "").strip()
    if intimate_id:
        return intimate_id
    partner = str(getattr(args, "intimate_partner_user_id", None) or "").strip()
    uid = str(user_id or "").strip()
    if uid and partner:
        return intimate_id_for_users(uid, partner)
    raise ValueError("变更好友类型须提供 --intimate-id 或 --intimate-partner-user-id")


def _intimate_buddy_change_apply_mode(args: argparse.Namespace) -> bool:
    return getattr(args, "intimate_buddy_change_apply_user_id", None) is not None


def _intimate_buddy_change_accept_mode(args: argparse.Namespace) -> bool:
    return getattr(args, "intimate_buddy_change_accept_user_id", None) is not None


def _op_intimate_buddy_change_apply(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if not args.intimate_buddy_type:
        raise ValueError("发起变更好友类型须提供 --intimate-buddy-type")
    user_id = str(args.intimate_buddy_change_apply_user_id).strip()
    intimate_id = _resolve_intimate_id_from_args(args, user_id)
    rel = str(getattr(args, "intimate_relationship_type", None) or "2")
    set_intimate_buddy_change_params(
        payload,
        user_id=user_id,
        intimate_id=intimate_id,
        buddy_type=args.intimate_buddy_type,
        relationship_type=rel,
        accept=False,
    )


def _op_intimate_buddy_change_accept(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if not args.intimate_buddy_type:
        raise ValueError("接受变更好友类型须提供 --intimate-buddy-type")
    user_id = str(args.intimate_buddy_change_accept_user_id).strip()
    intimate_id = _resolve_intimate_id_from_args(args, user_id)
    rel = str(getattr(args, "intimate_relationship_type", None) or "2")
    set_intimate_buddy_change_params(
        payload,
        user_id=user_id,
        intimate_id=intimate_id,
        buddy_type=args.intimate_buddy_type,
        relationship_type=rel,
        accept=True,
    )


def _op_new_user_invite_test_add(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if not args.new_user_invite_invitee_user_id:
        raise ValueError("星光大使模拟拉新须同时提供 --new-user-invite-inviter-user-id 与 --new-user-invite-invitee-user-id")
    set_new_user_invite_test_add_user_params(
        payload,
        inviter_user_id=args.new_user_invite_inviter_user_id,
        invitee_user_id=args.new_user_invite_invitee_user_id,
    )
    print(
        f"星光大使模拟拉新：inviter={args.new_user_invite_inviter_user_id} "
        f"invitee={args.new_user_invite_invitee_user_id}",
        file=sys.stderr,
    )


def _parse_yaha_task_door_user_ids(raw: str | None) -> list[str]:
    text = str(raw or "").strip()
    if not text:
        return []
    parts = [p.strip() for p in text.replace(";", ",").split(",")]
    return [p for p in parts if p]


def _yaha_task_door_add_mode(args: argparse.Namespace) -> bool:
    return getattr(args, "yaha_task_door_task_id", None) is not None


def _yaha_appsflyer_set_user_tag_mode(args: argparse.Namespace) -> bool:
    return getattr(args, "yaha_appsflyer_user_id", None) is not None


def _op_yaha_appsflyer_set_user_tag(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    region = getattr(args, "yaha_appsflyer_region_tag", None)
    channel = getattr(args, "yaha_appsflyer_channel_tag", None)
    set_yaha_appsflyer_set_user_tag_params(
        payload,
        user_id=str(args.yaha_appsflyer_user_id),
        region_tag=str(region) if region else None,
        channel_tag=str(channel) if channel else None,
    )
    region_used = (str(region).strip() if region else "") or YAHA_APPSFLYER_DEFAULT_REGION_TAG
    channel_used = (str(channel).strip() if channel else "") or YAHA_APPSFLYER_DEFAULT_CHANNEL_TAG
    print(
        f"Yaha 买量归因：userId={args.yaha_appsflyer_user_id} "
        f"regionTag={region_used} channelTag={channel_used}",
        file=sys.stderr,
    )


def _op_yaha_task_door_add_companion_users(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_ids = _parse_yaha_task_door_user_ids(getattr(args, "yaha_task_door_user_ids", None))
    if not user_ids:
        raise ValueError("Yaha 任务用户列表须提供 --yaha-task-door-user-ids（逗号分隔）")
    set_yaha_task_door_add_companion_users_params(
        payload,
        task_id=str(args.yaha_task_door_task_id),
        user_ids=user_ids,
    )
    print(
        f"Yaha 任务用户列表：taskId={args.yaha_task_door_task_id} userIds={user_ids}",
        file=sys.stderr,
    )


def _op_medal_dispatch(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    """活动/游戏勋章下发（gift-wall-stage dispatchMedalToUser）。"""
    if args.medal_dispatch_medal_id is None:
        raise ValueError("徽章下发需提供 --medal-dispatch-medal-id")
    user_id = str(args.medal_dispatch_user_id).strip()
    medal_id = str(args.medal_dispatch_medal_id).strip()
    if not user_id or not medal_id:
        raise ValueError("徽章下发 userId / medalId 不能为空")
    days = 1 if args.medal_dispatch_days is None else int(args.medal_dispatch_days)
    if days != -1 and days <= 0:
        raise ValueError("徽章有效天数须为 -1（永久）或正整数")
    order_id = args.medal_dispatch_order_id
    if not order_id or not str(order_id).strip():
        import uuid

        order_id = f"system-medal-{uuid.uuid4().hex[:12]}"
    else:
        order_id = str(order_id).strip()
    params = payload.get("params")
    if not isinstance(params, list) or len(params) < 4:
        raise ValueError("徽章下发模板须含 4 个 params")
    payload["url"] = "/service/vas/internal/gift-wall-stage"
    payload["method"] = "dispatchMedalToUser"
    params[0]["value"] = params[0]["txt"] = user_id
    params[1]["value"] = params[1]["txt"] = medal_id
    params[2]["value"] = params[2]["txt"] = str(days)
    params[3]["value"] = params[3]["txt"] = order_id
    print(
        f"徽章下发 userId={user_id} medalId={medal_id} days={days} orderId={order_id}",
        file=sys.stderr,
    )


def _op_nameplate_dispatch(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    """铭牌下发（voga-mts-user-backdoor execute；dispatchConfigCenterNameplateById）。"""
    if args.nameplate_dispatch_id is None:
        raise ValueError("铭牌下发需提供 --nameplate-dispatch-id")
    user_id = str(args.nameplate_dispatch_user_id).strip()
    nameplate_id = str(args.nameplate_dispatch_id).strip()
    if not user_id or not nameplate_id:
        raise ValueError("铭牌下发 userId / nameplateId 不能为空")
    valid_days = 7 if args.nameplate_dispatch_valid_days is None else int(args.nameplate_dispatch_valid_days)
    if valid_days <= 0:
        raise ValueError("铭牌有效天数须 > 0")
    valid_seconds = valid_days * 86400
    payload["url"] = "/service/voga-mts-user-backdoor"
    payload["method"] = "execute"
    expr = (
        f'context.getBean("userNameplateService").dispatchConfigCenterNameplateById('
        f'"{user_id}", "{nameplate_id}", {valid_seconds})'
    )
    set_backdoor_execute_expr(payload, expr)
    print(
        f"铭牌下发 userId={user_id} nameplateId={nameplate_id} "
        f"validDays={valid_days} validSeconds={valid_seconds}",
        file=sys.stderr,
    )


def _op_activity_mock_gift(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if not args.activity_gift_to_user_id:
        raise ValueError("活动模拟送礼需提供 --activity-gift-to-user-id")
    method = args.activity_gift_method or args.moa_method
    set_activity_mock_gift_params(
        payload,
        args.activity_gift_from_user_id,
        args.activity_gift_to_user_id,
        flag=args.activity_gift_flag,
        method=method,
        product_id=args.activity_gift_product_id,
        product_num=args.activity_gift_product_num,
        price=args.activity_gift_price,
        real_fee=args.activity_gift_real_fee,
        total_fee=args.activity_gift_total_fee,
        room_id=args.activity_gift_room_id or "",
    )


def _op_sing_contest_signup_submit(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    if not args.sing_contest_signup_user_id:
        raise ValueError("歌唱大赛报名须提供 --sing-contest-signup-user-id")
    if args.sing_contest_signup_room_id is None or str(args.sing_contest_signup_room_id).strip() == "":
        raise ValueError("歌唱大赛报名须提供 --sing-contest-signup-room-id（用户房主房间）")
    from .sing_contest_risk import release_activity_risk_before_signup

    black_ok, account_ok = release_activity_risk_before_signup(args.sing_contest_signup_user_id)
    if not black_ok:
        raise RuntimeError(
            f"歌唱大赛报名前活动风控解除失败（black）userId={args.sing_contest_signup_user_id}"
        )
    if not account_ok:
        raise RuntimeError(
            f"歌唱大赛报名前账号活动风控加白失败（white）userId={args.sing_contest_signup_user_id}"
        )
    set_sing_contest_signup_submit_params(
        payload,
        user_id=args.sing_contest_signup_user_id,
        room_id=args.sing_contest_signup_room_id,
        whatsapp_number=getattr(args, "sing_contest_signup_whatsapp", None),
        audio_guid=getattr(args, "sing_contest_signup_audio_guid", None),
        mmuid=getattr(args, "sing_contest_signup_mmuid", None),
    )
    print(
        f"歌唱大赛报名 signupSubmit userId={args.sing_contest_signup_user_id} "
        f"roomId={args.sing_contest_signup_room_id}",
        file=sys.stderr,
    )


def _sing_contest_update_contestant_mode(args: argparse.Namespace) -> bool:
    return getattr(args, "sing_contest_update_user_id", None) is not None or getattr(
        args, "sing_contest_update_diff_vote_num", None
    ) is not None


def _op_sing_contest_draw_lottery(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(getattr(args, "sing_contest_draw_lottery_user_id", None) or "").strip()
    if not user_id:
        raise ValueError("歌唱大赛抽奖须提供 --sing-contest-draw-lottery-user-id")
    set_sing_contest_draw_lottery_params(payload, user_id=user_id)
    print(f"歌唱大赛 drawLottery userId={user_id}", file=sys.stderr)


def _op_sing_contest_update_contestant(args: argparse.Namespace, payload: dict[str, Any]) -> None:
    user_id = str(getattr(args, "sing_contest_update_user_id", None) or "").strip()
    room_id = str(getattr(args, "sing_contest_update_room_id", None) or "").strip()
    diff = getattr(args, "sing_contest_update_diff_vote_num", None)
    if not user_id:
        raise ValueError("调整选手赛段票数须提供 --sing-contest-update-user-id")
    if not room_id:
        raise ValueError("调整选手赛段票数须提供 --sing-contest-update-room-id")
    if diff is None:
        raise ValueError("调整选手赛段票数须提供 --sing-contest-update-diff-vote-num（正加负减）")
    set_sing_contest_update_contestant_params(
        payload,
        user_id=user_id,
        room_id=room_id,
        diff_stage_vote_num=int(diff),
        phone_country=str(getattr(args, "sing_contest_update_phone_country", None) or "65"),
        whatsapp=str(getattr(args, "sing_contest_update_whatsapp", None) or "5556558"),
    )
    print(
        f"歌唱大赛 updateContestant userId={user_id} diffStageVoteNum={diff}",
        file=sys.stderr,
    )


# (predicate, handler) — 按优先级匹配首个操作
OPERATIONS: list[tuple[Callable[[argparse.Namespace], bool], PayloadBuilder]] = [
    (lambda a: _intimate_buddy_change_apply_mode(a), _op_intimate_buddy_change_apply),
    (lambda a: _intimate_buddy_change_accept_mode(a), _op_intimate_buddy_change_accept),
    (lambda a: _yaha_appsflyer_set_user_tag_mode(a), _op_yaha_appsflyer_set_user_tag),
    (lambda a: _yaha_task_door_add_mode(a), _op_yaha_task_door_add_companion_users),
    (lambda a: a.new_user_invite_inviter_user_id is not None, _op_new_user_invite_test_add),
    (lambda a: a.medal_dispatch_user_id is not None, _op_medal_dispatch),
    (lambda a: a.nameplate_dispatch_user_id is not None, _op_nameplate_dispatch),
    (lambda a: a.activity_gift_from_user_id is not None, _op_activity_mock_gift),
    (lambda a: _cp_ferris_tier_mode(a), _op_cp_ferris_tier),
    (lambda a: _cp_ferris_area_mode(a), _op_cp_ferris_area),
    (lambda a: _cp_ferris_value_mode(a), _op_cp_ferris_wheel_value_add),
    (lambda a: _cp_love_value_mode(a), _op_cp_love_value_add),
    (lambda a: a.change_user_area_user_id is not None, _op_change_user_area),
    (lambda a: a.cancel_user_id is not None, _op_cancel_user),
    (lambda a: a.charm_decr_user_id is not None, _op_charm_decr),
    (lambda a: a.wealth_decr_user_id is not None, _op_wealth_decr),
    (lambda a: a.charm_incr_user_id is not None, _op_charm_incr),
    (lambda a: a.game_exp_user_id is not None, _op_game_exp_add),
    (lambda a: a.game_level_user_id is not None, _op_game_level_target),
    (lambda a: a.wealth_incr_user_id is not None, _op_wealth_incr),
    (lambda a: a.charm_query_user_id is not None, _op_charm_query),
    (lambda a: a.wealth_query_user_id is not None, _op_wealth_query),
    (lambda a: a.query_user_by_phone is not None, _op_query_user_by_phone),
    (lambda a: a.id_auth_user_id is not None, _op_id_auth_query),
    (lambda a: a.id_auth_reset_expire_user_id is not None, _op_id_auth_reset_expire),
    (lambda a: a.id_auth_del_relation_user_id is not None, _op_id_auth_del_relation_by_scene),
    (lambda a: a.id_auth_delete_user_id is not None, _op_id_auth_delete),
    (lambda a: a.vip_del_user_id is not None, _op_vip_del),
    (lambda a: _vip_try_mode(a), _op_vip_try_dispatch),
    (lambda a: a.custom_gift_reset_user_id is not None, _op_custom_gift_reset_expire),
    (lambda a: _custom_gift_rank_delete_mode(a), _op_custom_gift_rank_delete),
    (lambda a: _custom_gift_rank_add_mode(a), _op_custom_gift_rank_active),
    (lambda a: getattr(a, "user_app_language_user_id", None) is not None, _op_user_app_language_query),
    (lambda a: a.user_prop_wear_user_id is not None, _op_user_prop_wear),
    (lambda a: a.user_prop_query_user_id is not None, _op_user_prop_query),
    (lambda a: a.diamond_query_user_id is not None, _op_diamond_query),
    (lambda a: a.diamond_user_id is not None, _op_diamond),
    (lambda a: getattr(a, "guild_device_mmuidv3", None) is not None, _op_guild_device_mmuidv3_query),
    (lambda a: getattr(a, "guild_anchor_user_ids_json", None) is not None, _op_guild_batch_del_anchor_mmuidv3),
    (lambda a: _activity_reward_im_send_mode(a), _op_activity_reward_im_send),
    (lambda a: _bd_center_update_bigr_settle_date_mode(a), _op_bd_center_update_bigr_settle_date),
    (lambda a: _bd_center_trigger_trade_settle_mode(a), _op_bd_center_trigger_trade_settle),
    (
        lambda a: _guild_clear_super_trade_president_daily_invite_record_mode(a),
        _op_guild_clear_super_trade_president_daily_invite_record,
    ),
    (lambda a: _guild_force_update_trade_level_mode(a), _op_guild_force_update_trade_level),
    (lambda a: _room_set_level_mode(a), _op_room_set_level),
    (lambda a: a.user_rank_area is not None, _op_user_rank_dispatch),
    (lambda a: a.contrib_day_rank_area is not None, _op_contrib_day_rank_dispatch),
    (lambda a: a.charm_day_rank_area is not None, _op_charm_day_rank_dispatch),
    (lambda a: a.room_day_rank_area is not None, _op_room_day_rank_dispatch),
    (lambda a: a.find_ip is not None, _op_find_ip),
    (lambda a: a.user_home_country_user_id is not None, _op_user_home_country_update),
    (lambda a: a.user_set_reg_time_user_id is not None, _op_user_set_reg_time),
    (lambda a: a.user_reg_time_user_id is not None, _op_user_reg_time_query),
    (lambda a: a.recharge_rebate_blacklist_user_id is not None, _op_recharge_rebate_blacklist_add),
    (lambda a: a.recharge_rebate_blacklist_remove_user_id is not None, _op_recharge_rebate_blacklist_remove),
    (lambda a: a.recharge_rebate_flow_user_id is not None, _op_recharge_rebate_incr_flow),
    (lambda a: a.year_end_gala_event_user_id is not None, _op_year_end_gala_event_progress),
    (lambda a: a.recharge_rebate_user_id is not None, _op_recharge_rebate_simulate),
    (lambda a: a.pk_rank_settle_week_offset is not None, _op_pk_rank_settle),
    (lambda a: a.across_pk_week_rank_settle_offset is not None, _op_across_pk_week_rank_settle),
    (lambda a: a.family_fund_reward_dispatch_offset is not None, _op_family_fund_reward_dispatch),
    (lambda a: _family_fund_reward_dispatch_clear_mode(a), _op_family_fund_reward_dispatch_clear),
    (lambda a: _family_fund_tier_cache_clear_mode(a), _op_family_fund_tier_cache_clear),
    (lambda a: a.pk_rank_query_week is not None, _op_pk_rank_query),
    (lambda a: a.pk_rank_user_id is not None, _op_pk_rank_add),
    (lambda a: a.room_bot_room_id is not None, _op_room_add_bots),
    (lambda a: a.room_online_room_id is not None, _op_room_online),
    (lambda a: _member_lv_mode(a), _op_room_member_lv),
    (lambda a: _anniversary_egg_mode(a), _op_anniversary_egg_smash),
    (lambda a: a.package_gift_user_id is not None, _op_package_gift),
    (lambda a: _family_fund_tier_mode(a), _op_family_fund_tier),
    (lambda a: _family_fund_clear_mode(a), _op_family_fund_clear),
    (lambda a: _family_member_fund_contrib_mode(a), _op_family_member_fund_contrib),
    (lambda a: _family_fund_contrib_mode(a), _op_family_fund_contrib),
    (lambda a: _family_decrease_mode(a), _op_family_decrease_exp),
    (lambda a: _family_query_members_mode(a), _op_family_query_members),
    (lambda a: _family_monster_reset_mode(a), _op_family_monster_reset),
    (lambda a: _family_monster_detail_mode(a), _op_family_monster_detail),
    (lambda a: _family_monster_room_damage_mode(a), _op_family_monster_room_damage),
    (lambda a: _family_query_create_time_mode(a), _op_family_query_create_time),
    (lambda a: _family_query_joined_mode(a), _op_family_query_joined),
    (lambda a: _family_delete_mode(a), _op_family_delete),
    (lambda a: _family_kick_mode(a), _op_family_kick),
    (lambda a: _gift_panel_backpack_mode(a), _op_gift_panel_backpack),
    (lambda a: _treasure_hunter_prize_draw_mode(a), _op_treasure_hunter_prize_draw),
    (lambda a: _family_pk_page_mode(a), _op_family_pk_page),
    (lambda a: _pk_atm_match_reward_detail_mode(a), _op_pk_atm_match_reward_detail),
    (lambda a: _pk_atm_withdraw_rank_mode(a), _op_pk_atm_withdraw_rank),
    (lambda a: _family_pk_member_list_mode(a), _op_family_pk_member_list),
    (lambda a: _room_member_add_mode(a), _op_room_member_add),
    (lambda a: a.family_leave_user_id is not None, _op_family_leave),
    (lambda a: a.follow_uid is not None or a.follow_remote_uid is not None, _op_user_follow),
    (lambda a: _feed_publish_mode(a), _op_feed_publish),
    (lambda a: _feed_comment_mode(a), _op_feed_comment),
    (lambda a: _feed_like_feed_mode(a), _op_feed_like_feed),
    (lambda a: _room_channel_emote_mode(a), _op_room_channel_emote),
    (lambda a: _room_channel_image_mode(a), _op_room_channel_image),
    (lambda a: _room_channel_message_mode(a), _op_room_channel_message),
    (lambda a: _room_apply_seat_mode(a), _op_room_apply_seat),
    (lambda a: _room_red_packet_send_mode(a), _op_room_red_packet_send),
    (lambda a: _room_red_packet_claim_mode(a), _op_room_red_packet_claim),
    (lambda a: _room_create_mode(a), _op_room_create),
    (lambda a: _room_enter_room_mode(a), _op_room_enter_room),
    (lambda a: _room_enter_basic_mode(a), _op_room_enter_basic),
    (lambda a: _room_leave_room_mode(a), _op_room_leave_room),
    (lambda a: _room_close_status_mode(a), _op_room_close_status),
    (lambda a: _room_kick_out_list_mode(a), _op_room_kick_out_list),
    (lambda a: _room_kick_out_remove_mode(a), _op_room_kick_out_remove),
    (lambda a: _room_kick_user_mode(a), _op_room_kick_user),
    (lambda a: _room_blacklist_remove_mode(a), _op_room_blacklist_remove),
    (lambda a: _room_clear_room_msg_mode(a), _op_room_clear_room_msg),
    (lambda a: _room_leave_seat_mode(a), _op_room_leave_seat),
    (lambda a: _room_dismiss_mode(a), _op_room_dismiss),
    (lambda a: _p2p_message_mode(a), _op_p2p_message),
    (lambda a: _family_add_mode(a), _op_family_exp),
    (lambda a: a.noble_user_id is not None, _op_noble),
    (lambda a: a.vip_user_id is not None, _op_vip),
    (lambda a: a.sing_contest_signup_user_id is not None, _op_sing_contest_signup_submit),
    (lambda a: getattr(a, "sing_contest_draw_lottery_user_id", None) is not None, _op_sing_contest_draw_lottery),
    (lambda a: _sing_contest_update_contestant_mode(a), _op_sing_contest_update_contestant),
]


def _apply_online_service_url(payload: dict[str, Any]) -> None:
    if os.environ.get("ONLINE_ENV", "").strip().lower() not in ("1", "true", "yes"):
        return
    from .online_config import remap_online_service_url

    mapped = remap_online_service_url(str(payload.get("url") or ""))
    if mapped:
        payload["url"] = mapped


def load_payload(args: argparse.Namespace) -> dict[str, Any]:
    if args.payload_file:
        with open(args.payload_file, "r", encoding="utf-8") as f:
            payload = json.load(f)
    elif args.payload:
        payload = json.loads(args.payload)
    else:
        raise ValueError("必须提供 --payload-file 或 --payload")

    if not isinstance(payload, dict):
        raise ValueError("payload 必须是 JSON object")

    # 模板内 _registry 仅用于 sync_registry 入库，不发给 MOA
    payload.pop("_registry", None)

    apply_top_level_overrides(payload, args)

    for predicate, handler in OPERATIONS:
        if predicate(args):
            handler(args, payload)
            _apply_online_service_url(payload)
            return payload

    _apply_reward_risk_precheck(payload, args)
    _apply_room_expr(payload, args)
    _apply_online_service_url(payload)
    return payload
