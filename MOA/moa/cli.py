"""MOA CLI 入口。"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .client import (
    MoaClient,
    extract_ec_em_result,
    extract_inner_result,
    outer_success,
    parse_current_exp_from_inner,
)
from .config import level_by_exp, room_level_thresholds
from .diamond import parse_diamond_account_summary
from .family import (
    parse_family_exp_summary,
    parse_family_fund_summary,
    parse_family_fund_tier_set_count,
    parse_family_create_time_summary,
    parse_family_delete_summary,
    parse_family_members_summary,
    parse_user_joined_family_summary,
)
from .env import load_local_env, load_online_env
from .family_join_guard import assert_agent_family_join_not_backdoor
from .online_config import online_defaults, online_query_login_status
from .online_query import online_moa_query_requested
from .flows import (
    build_family_level_upgrade_payload,
    build_room_level_upgrade_payload,
    build_vip_level_upgrade_payload,
    needs_family_fund_reward_setup,
    needs_family_level_upgrade,
    needs_room_level_upgrade,
    needs_vip_level_upgrade,
    run_family_fund_reward_setup,
    run_id_auth_fix_failure,
)
from .family_detail import needs_family_detail, needs_family_detail_by_user, run_family_detail
from .family_kick import needs_family_kick, run_family_kick_member
from .family_pk_receive_rank import needs_family_pk_query_receive_rank, run_family_pk_query_receive_rank
from .family_pk_member_list import needs_family_pk_member_list, run_family_pk_member_list
from .room_member_add import needs_room_member_add, run_room_member_add
from .gift_room_combo import run_gift_room_combo
from .package_gift import run_package_gift_batch_add, run_package_gift_send
from .time_utils import resolve_family_fund_week_key
from .user_area import USER_AREA_CODES
from .user_login import normalize_mobile_login, parse_login_status_summary, resolve_phone_area_code
from .user_prop import parse_user_prop_summary
from .user_relation import run_mutual_follow
from .vip import parse_vip_info_summary
from .wealth_charm import parse_charm_info_summary, parse_wealth_info_summary
from .payload import load_payload


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="在本地复现 MOA httpproxy execute 调用")
    parser.add_argument("--entry-url", default=os.environ.get("MOA_ENTRY_URL"), help="httpproxy 入口完整 URL")
    parser.add_argument("--cookie", default=os.environ.get("MOA_COOKIE"), help="Cookie")
    parser.add_argument("--timeout-ms", type=int, default=5000, help="HTTP 超时（毫秒），默认 5000")
    parser.add_argument(
        "--线上环境",
        dest="online_env",
        action="store_true",
        help="使用线上 MOA（overseas + .env.online.local）；仅当用户提示词含「线上环境」时由 Agent 调用；仅开放 online/config/registry.json 登记的纯查询能力",
    )
    parser.add_argument("--host", help='覆盖 payload.settings.host')
    parser.add_argument("--moa-time", type=int, help='覆盖 payload.settings.time（毫秒）')
    parser.add_argument("--group", help='覆盖 payload.settings.group')
    parser.add_argument("--header-type", help='覆盖 payload.settings.headerType')
    parser.add_argument("--service-url", help='覆盖 payload.url')
    parser.add_argument("--moa-method", help='覆盖 payload.method')
    parser.add_argument("--region", help='覆盖 payload.region')
    parser.add_argument("--env", help='覆盖 payload.env')
    parser.add_argument("--cluster", help='覆盖 payload.cluster')
    parser.add_argument("--server", help='覆盖 payload.server')
    parser.add_argument("--momo-id", help="覆盖 payload.momoId")
    parser.add_argument("--momo-name", help="覆盖 payload.momoName")
    parser.add_argument("--header", help="覆盖 payload.header")
    parser.add_argument("--dump-payload", action="store_true", help="输出最终 payload 到 stderr")
    parser.add_argument(
        "--share-link",
        action="store_true",
        help="不执行 MOA，仅将当前 payload 保存到 MSE 并生成 src.cn 分享短链",
    )
    parser.add_argument(
        "--share-link-json",
        action="store_true",
        help="与 --share-link 同用，输出 JSON（share_id / page_url / short_url）",
    )
    parser.add_argument("--origin", default=os.environ.get("MOA_ORIGIN"))
    parser.add_argument("--referer", default=os.environ.get("MOA_REFERER"))
    parser.add_argument("--user-agent", default=os.environ.get("MOA_USER_AGENT"))
    parser.add_argument("--request-source", default=os.environ.get("MOA_REQUEST_SOURCE"))

    src = parser.add_mutually_exclusive_group(required=False)
    src.add_argument("--payload-file", help="包含完整 payload 的 JSON 文件路径")
    src.add_argument("--payload", help="完整 payload JSON 字符串")

    parser.add_argument("--expr", help="覆盖 params[0].value / txt 的表达式")
    parser.add_argument(
        "--reward-risk-rule-id",
        help="奖励下发-风控预检：rule_id（默认读模板 params[1]；各活动见 MSE rewardRiskRuleId）",
    )
    parser.add_argument(
        "--reward-risk-scene",
        help="奖励下发-风控预检：场景参数 pk_type/scene（默认读模板 params[2]）",
    )
    parser.add_argument("--room-id", help="房间 ID")
    parser.add_argument("--exp", type=int, help="增加的经验值")
    parser.add_argument("--level", type=int, help="目标房间等级")
    parser.add_argument("--current-exp", type=int, help="当前房间经验值")
    parser.add_argument("--query-current", action="store_true", help="查询当前房间经验值与等级")

    parser.add_argument("--vip-user-id", help="VIP 用户 ID")
    parser.add_argument("--vip-exp", type=int, help="增加的 VIP 经验值")
    parser.add_argument("--vip-level", type=int, help="目标 VIP 等级")
    parser.add_argument("--vip-current-exp", type=int, help="当前 VIP 经验值")
    parser.add_argument("--vip-query-current", action="store_true", help="查询当前 VIP 经验值与等级（getVipInfo）")
    parser.add_argument("--vip-del-user-id", help="清除 VIP 信息")
    parser.add_argument("--vip-try-user-id", help="VIP 体验卡：用户 ID（dispatchTryVip）")
    parser.add_argument("--vip-try-level", type=int, help="VIP 体验卡：体验等级 1-10")
    parser.add_argument(
        "--vip-try-duration-seconds",
        type=int,
        help="VIP 体验卡：体验时长（秒）；1 天=86400",
    )
    parser.add_argument(
        "--custom-gift-reset-user-id",
        help="定制礼物：重置上传次数 userId（resetExpireTime）",
    )
    parser.add_argument("--custom-gift-rank-gift-id", help="定制礼物榜单：礼物 ID")
    parser.add_argument(
        "--custom-gift-rank-delete",
        action="store_true",
        help="清除定制礼物榜单数据（delCustomGiftRankData；需配合 --custom-gift-rank-gift-id）",
    )
    parser.add_argument("--custom-gift-rank-active-value", type=int, help="定制礼物榜单：增加活跃值（mockCustomGiftRankData）")
    parser.add_argument(
        "--custom-gift-rank-period",
        choices=["NOW", "PRE", "PRE_PRE"],
        help="定制礼物榜单周期：NOW=本周 PRE=上周 PRE_PRE=上上周（默认 PRE）",
    )
    parser.add_argument(
        "--custom-gift-rank-area",
        choices=sorted(USER_AREA_CODES),
        help="定制礼物榜单大区（默认 MENA）",
    )
    parser.add_argument(
        "--custom-gift-rank-user-id",
        help="定制礼物榜单 header 中的 userId（默认 config.json custom_gift_rank.defaultUserId）",
    )

    parser.add_argument("--noble-user-id", help="贵族月消费值：用户 ID（incrNobelLevel）")
    parser.add_argument("--noble-exp", type=int, help="贵族月消费值：增加量")
    parser.add_argument("--noble-level", type=int, help="贵族等级：目标 lv1-lv6")
    parser.add_argument("--noble-current-exp", type=int, help="贵族月消费值：当前值（配合 --noble-level，默认 0）")

    parser.add_argument("--family-id", help="家族声望值：家族 ID（addFamilyActiveValueBySystem）")
    parser.add_argument("--family-exp", type=int, help="家族声望值：增加量")
    parser.add_argument("--family-decrease-exp", type=int, help="家族声望值：衰减量（decreaseFamilyActiveValue，传正值）")
    parser.add_argument("--family-level", type=int, help="家族等级：目标 lv1-lv10")
    parser.add_argument("--family-current-exp", type=int, help="家族声望值：当前值（配合 --family-level，默认 0）")
    parser.add_argument("--family-query-current", action="store_true", help="查询当前家族声望值与等级（增量 0）")
    parser.add_argument("--family-query-members", action="store_true", help="查询家族全部成员 userId（getFamilyMembers）")
    parser.add_argument(
        "--family-monster-reset",
        action="store_true",
        help="重置家族怪兽挑战进度（resetFamilyMonster；须配合 --family-id）",
    )
    parser.add_argument(
        "--family-monster-detail-family-id",
        help="查家族怪兽等级血量：familyId（getMonsterDetail → level/remainDamage/maxHp；当前血量直接读 remainDamage，勿用 maxHp-hp 推算）",
    )
    parser.add_argument(
        "--family-monster-detail-user-id",
        help="查家族怪兽等级血量：userId（须配合 --family-monster-detail-family-id）",
    )
    parser.add_argument(
        "--family-monster-room-damage-user-id",
        help="查房间怪兽伤害：userId（getGiftPanel → monsterBanner.damageValue）",
    )
    parser.add_argument(
        "--family-monster-room-damage-room-id",
        help="查房间怪兽伤害：roomId（不同房间伤害不同）",
    )
    parser.add_argument(
        "--family-monster-room-damage-area",
        default="MENA",
        help="查房间怪兽伤害：area（默认 MENA）",
    )
    parser.add_argument(
        "--family-query-create-time",
        action="store_true",
        help="查询家族创建时间（getFamilyCreateTime；无返回表示已解散或不存在）",
    )
    parser.add_argument(
        "--family-query-joined-user-id",
        help="按 userId 查询所属家族 ID（getUserJoinedFamily）",
    )
    parser.add_argument(
        "--family-leave-user-id",
        help="移除家族成员（leave；params={userId} json）",
    )
    parser.add_argument(
        "--family-kick-operator-id",
        help="踢出成员：操作人（须为家族长）userId（removeMember）",
    )
    parser.add_argument(
        "--family-kick-remote-id",
        help="踢出成员：被踢人 userId（须在本家族且非家族长）",
    )
    parser.add_argument(
        "--family-delete",
        action="store_true",
        help="解散家族（deleteFamily；须配合 --family-id 与 --family-delete-owner-id）",
    )
    parser.add_argument(
        "--family-delete-owner-id",
        help="解散家族：族长 userId（deleteFamily header/params 均须此 userId）",
    )
    parser.add_argument("--follow-uid", help="关注好友：发起关注的 userId（addUserRelation uid）")
    parser.add_argument("--follow-remote-uid", help="关注好友：被关注的 userId（addUserRelation remoteUid）")
    parser.add_argument(
        "--follow-mutual",
        action="store_true",
        help="双向互关成为好友（连续调用两次 addUserRelation；须配合 --follow-uid 与 --follow-remote-uid）",
    )
    parser.add_argument("--feed-comment-user-id", help="帖子评论：评论者 userId（publishComment）")
    parser.add_argument("--feed-comment-feed-id", help="帖子评论：帖子 feedId")
    parser.add_argument("--feed-comment-content", help="帖子评论：评论内容")
    parser.add_argument(
        "--feed-comment-source",
        default="discover",
        help="帖子评论：source（默认 discover）",
    )
    parser.add_argument("--feed-comment-area", default="MENA", help="帖子评论：area（默认 MENA）")
    parser.add_argument("--feed-comment-lang", default="en", help="帖子评论：lang（默认 en）")
    parser.add_argument("--feed-comment-os", default="android", help="帖子评论：os/osType（默认 android）")
    parser.add_argument("--feed-like-user-id", help="帖子点赞：点赞者 userId（likeContent LIKE_FEED）")
    parser.add_argument("--feed-like-feed-id", help="帖子点赞：帖子 feedId（作为 contentId）")
    parser.add_argument("--feed-like-area", default="MENA", help="帖子点赞：area（默认 MENA）")
    parser.add_argument("--feed-like-lang", default="en", help="帖子点赞：lang（默认 en）")
    parser.add_argument("--feed-like-os", default="android", help="帖子点赞：os/osType（默认 android）")
    parser.add_argument("--feed-publish-user-id", help="发动态：发帖 userId（publishFeed）")
    parser.add_argument("--feed-publish-text", help="发动态：正文")
    parser.add_argument(
        "--feed-publish-scope",
        default="",
        help="发动态：可见范围（空=公开，FRIEND=仅好友）",
    )
    parser.add_argument(
        "--feed-publish-original-feed-id",
        help="发动态：转发动态原帖 feedId（originalFeedId）",
    )
    parser.add_argument(
        "--feed-publish-source",
        default="discover",
        help="发动态：source（默认 discover）",
    )
    parser.add_argument("--feed-publish-area", default="MENA", help="发动态：area（默认 MENA）")
    parser.add_argument("--feed-publish-lang", default="en", help="发动态：lang（默认 en）")
    parser.add_argument("--feed-publish-os", default="android", help="发动态：os（默认 android）")
    parser.add_argument(
        "--feed-publish-topic-id",
        help="发动态：话题 topicId（publishFeed，如活动标签 86）",
    )
    parser.add_argument("--room-chat-user-id", help="房间公屏消息：发送方 userId（sendChannelMessage）")
    parser.add_argument("--room-chat-room-id", help="房间公屏消息：房间 roomId")
    parser.add_argument("--room-chat-text", help="房间公屏消息：文本内容")
    parser.add_argument("--room-chat-image-url", help="房间公屏图片：imageUrl（roomSendImage，eventId 默认 891）")
    parser.add_argument(
        "--room-chat-emote-json",
        help="房间公屏表情：emote JSON object（eventId 默认 1831）",
    )
    parser.add_argument(
        "--room-chat-emote-name",
        help="房间公屏表情 preset 名（如 chaoxiao；缺 url/thumbnail 时自动补全）",
    )
    parser.add_argument(
        "--room-chat-event-id",
        default=None,
        help="房间公屏 eventId（文本默认 816，表情默认 1831）",
    )
    parser.add_argument("--room-chat-source", default="0", help="房间公屏消息：source（默认 0）")
    parser.add_argument("--room-chat-area", default="MENA", help="房间公屏消息：area（默认 MENA）")
    parser.add_argument("--room-chat-lang", default="en", help="房间公屏消息：lang（默认 en）")
    parser.add_argument("--room-chat-os", default="android", help="房间公屏消息：os/osType（默认 android）")
    parser.add_argument(
        "--room-dismiss",
        action="store_true",
        help="解散房间（dismissRoom；须配合 --room-dismiss-user-id 与 --room-dismiss-room-id，userId 须为房主）",
    )
    parser.add_argument("--room-dismiss-user-id", help="解散房间：房主 userId")
    parser.add_argument("--room-dismiss-room-id", help="解散房间：roomId")
    parser.add_argument("--room-dismiss-lang", default="en", help="解散房间：lang（默认 en）")
    parser.add_argument("--room-dismiss-area", default="MENA", help="解散房间：area（默认 MENA）")
    parser.add_argument("--room-dismiss-os", default="android", help="解散房间：os/osType（默认 android）")
    parser.add_argument("--p2p-from-uid", help="私聊发消息：发送方 userId")
    parser.add_argument("--p2p-to-uid", help="私聊发消息：接收方 userId")
    parser.add_argument(
        "--p2p-type",
        default="TEXT",
        choices=["TEXT", "IMG", "AUDIO", "VIDEO", "CUSTOM"],
        help="私聊消息类型（默认 TEXT）",
    )
    parser.add_argument("--p2p-text", help="TEXT：文本内容")
    parser.add_argument("--p2p-url", help="IMG/AUDIO/VIDEO：资源 URL")
    parser.add_argument("--p2p-thumb-url", help="IMG：缩略图 URL（默认同 --p2p-url）")
    parser.add_argument("--p2p-cover-url", help="VIDEO：封面图 URL")
    parser.add_argument("--p2p-audio-time", type=int, help="AUDIO：时长（秒）")
    parser.add_argument("--p2p-video-time", type=int, help="VIDEO：时长（秒）")
    parser.add_argument("--p2p-wh-ratio", type=float, help="VIDEO：宽高比（默认 1.0）")
    parser.add_argument("--p2p-custom-event-id", type=int, help="CUSTOM：手动 eventId（覆盖 preset）")
    parser.add_argument("--p2p-custom-data-json", help="CUSTOM：手动 dataInfo JSON（覆盖 preset）")
    parser.add_argument(
        "--p2p-custom-preset",
        choices=["text_goto", "notice", "small_image_goto", "big_image_goto"],
        help="CUSTOM：客户端已支持 preset（默认 text_goto=1000090）",
    )
    parser.add_argument("--p2p-goto-text", help="CUSTOM preset：跳转按钮文案")
    parser.add_argument("--p2p-goto-click", help="CUSTOM preset：yaahlan:// 或 goto:// 链接")
    parser.add_argument(
        "--p2p-send-mode",
        default="SEND_SENDER_AND_RECEIVER",
        choices=["SEND_RECEIVER_ONLY", "SEND_SENDER_ONLY", "SEND_SENDER_AND_RECEIVER"],
        help="消息可见范围（默认 SEND_SENDER_AND_RECEIVER，双方可见）",
    )
    parser.add_argument(
        "--p2p-greet",
        action="store_true",
        help="发打招呼消息（sendP2PMessage，extra.is_greet=1；默认私聊为 sendP2PMessageWithNoGreet）",
    )
    parser.add_argument(
        "--family-detail",
        action="store_true",
        help="查询家族详情：Admin 家族信息 + MOA 成员 userId（需 --family-id）",
    )
    parser.add_argument(
        "--family-detail-by-user-id",
        help="按 userId 查家族详情：MOA 查家族 id → Admin 家族信息 + MOA 成员列表",
    )
    parser.add_argument(
        "--family-pk-query-receive-rank",
        action="store_true",
        help="查询家族收礼日榜（排除已解散家族并顺延名次）",
    )
    parser.add_argument("--family-pk-date", help="家族收礼日榜日期 yyyy-MM-dd（配合 --family-pk-query-receive-rank）")
    parser.add_argument(
        "--family-pk-limit",
        type=int,
        default=500,
        help="家族收礼日榜返回条数（默认 500，最大 500）",
    )
    parser.add_argument(
        "--family-pk-include-dissolved",
        action="store_true",
        help="收礼日榜查询时保留已解散家族（默认排除并顺延名次）",
    )
    parser.add_argument(
        "--gift-panel-backpack-user-id",
        help="礼物面板查看背包：userId（getGiftTabListV3 / propPackageList）",
    )
    parser.add_argument(
        "--gift-panel-backpack-room-id",
        help="礼物面板查看背包：roomId（房间内打开面板时必填）",
    )
    parser.add_argument(
        "--gift-panel-backpack-area",
        default="MENA",
        help="礼物面板查看背包：大区（默认 MENA）",
    )
    parser.add_argument(
        "--gift-panel-backpack-service-url",
        help="礼物面板查看背包：覆盖 MOA ServiceUrl（默认取模板 url）",
    )
    parser.add_argument(
        "--gift-panel-backpack-clear-hash",
        action="store_true",
        help="礼物面板查看背包：去掉 giftListHash 以拉完整 gift_list",
    )
    parser.add_argument(
        "--treasure-hunter-draw-user-id",
        help="宝藏猎人翻牌抽奖：userId（prizeDraw；对齐 /yaahlan/activity/treasureHunter/prizeDraw）",
    )
    parser.add_argument(
        "--treasure-hunter-draw-card-id",
        help="宝藏猎人翻牌抽奖：cardId，格式 {轮次}_{10xx}，如 14_1002=第14轮第2格、15_1033=第15轮第33格",
    )
    parser.add_argument(
        "--family-pk-page-user-id",
        help="家族PK请求页面：userId（getFamilyPkPage；对齐 /yaahlan/vas/familyPk/getFamilyPkPage）",
    )
    parser.add_argument(
        "--family-pk-page-date",
        help="家族PK请求页面：日期 tab yyyy-MM-dd（默认取模板 date）",
    )
    parser.add_argument(
        "--family-pk-page-area",
        default="MENA",
        help="家族PK请求页面：大区（默认 MENA）",
    )
    parser.add_argument(
        "--pk-atm-reward-detail-user-id",
        help="PK结束返钻弹窗：userId（getPkAtmMatchRewardDetail）",
    )
    parser.add_argument(
        "--pk-atm-reward-detail-room-id",
        help="PK结束返钻弹窗：roomId",
    )
    parser.add_argument(
        "--pk-atm-reward-detail-pk-id",
        help="PK结束返钻弹窗：pkId；省略或 latest/auto 则自动解析最近 pkId",
    )
    parser.add_argument(
        "--pk-atm-reward-detail-pk-id-auto",
        action="store_true",
        help="PK结束返钻弹窗：强制自动解析最近 pkId",
    )
    parser.add_argument(
        "--pk-atm-reward-detail-area",
        default="MENA",
        help="PK结束返钻弹窗：大区（默认 MENA）",
    )
    parser.add_argument(
        "--pk-atm-withdraw-rank-user-id",
        help="PK提款机提款排名：userId（getAcrossPkRewardRankV2；对齐 /yaahlan/room/pk/getAcrossPkRewardRankV2）",
    )
    parser.add_argument(
        "--pk-atm-withdraw-rank-cycle",
        default="1",
        help="PK提款机提款排名：周期 cycle（默认 1=本周）",
    )
    parser.add_argument(
        "--pk-atm-withdraw-rank-area",
        default="MENA",
        help="PK提款机提款排名：大区（默认 MENA）",
    )
    parser.add_argument(
        "--family-pk-member-list-user-id",
        help="家族PK成员贡献列表：userId（getFamilyPkUserList）",
    )
    parser.add_argument(
        "--family-pk-member-list-family-id",
        help="家族PK成员贡献列表：familyId",
    )
    parser.add_argument(
        "--family-pk-member-list-date",
        help="家族PK成员贡献列表：日期 yyyy-MM-dd",
    )
    parser.add_argument(
        "--family-pk-member-list-offset",
        type=int,
        default=0,
        help="家族PK成员贡献列表：分页 offset（默认 0）",
    )
    parser.add_argument(
        "--family-pk-member-list-limit",
        type=int,
        default=20,
        help="家族PK成员贡献列表：每页条数（默认 20）",
    )
    parser.add_argument(
        "--family-pk-member-list-area",
        default="MENA",
        help="家族PK成员贡献列表：大区（默认 MENA）",
    )
    parser.add_argument(
        "--family-pk-member-list-single-page",
        action="store_true",
        help="成员贡献列表仅拉取单页（默认自动翻页直至 hasNext=false）",
    )
    parser.add_argument("--family-fund-tier", choices=["A", "B", "C"], help="家族基金档位（FamilyFundService.batchSetFamilyFundTierForTest）")
    parser.add_argument("--family-fund-tier-flag", type=int, default=0, help="设置基金档位 flag（默认 0；result=0 表示未更新）")
    parser.add_argument("--family-fund-ids", help="家族基金档位：家族 ID 列表，逗号分隔（默认用 --family-id）")
    parser.add_argument("--family-fund-reward-diamonds", type=int, help="一键设置家族基金返奖钻石（自动匹配档位+贡献值）")
    parser.add_argument("--family-fund-contrib", type=int, help="家族基金贡献值：增量（incrFundFamilyTotal；0=查询）")
    parser.add_argument(
        "--family-fund-week",
        help="家族基金周期（该周周一 YYYYMMDD 或任意日期，默认本周；也可 YYYYMMDD-week）",
    )
    parser.add_argument("--family-fund-clear", action="store_true", help="清除家族基金贡献值（delFamilyFundRankTest）")
    parser.add_argument(
        "--family-fund-week-offset",
        type=int,
        default=0,
        help="清除基金贡献值时的周偏移：0=本周（默认），-1=上周",
    )
    parser.add_argument("--family-member-fund-user-id", help="成员家族基金贡献值：用户 ID（batchIncrFundContribution）")
    parser.add_argument(
        "--family-member-fund-contrib",
        type=int,
        help="成员家族基金贡献值：增加量（API 自动 ×2 传参）",
    )
    parser.add_argument(
        "--family-fund-reward-dispatch-offset",
        type=int,
        help="家族基金-奖励下发：周偏移（0=本周，-1=上周；dispatchFamilyFundRewardTask）",
    )
    parser.add_argument(
        "--family-fund-reward-dispatch-extra",
        default="",
        help="家族基金-奖励下发：参数2 string（默认空）",
    )
    parser.add_argument(
        "--family-fund-reward-dispatch-clear",
        action="store_true",
        help="清除家族基金奖励下发记录（userClusterDao del family:fund:lock:{weekKey}；下发前须先清）",
    )
    parser.add_argument(
        "--family-fund-tier-cache-clear",
        action="store_true",
        help="清除家族基金档位缓存（userClusterDao del family:fund:tier:{weekKey}:{familyId}；须在设档前执行，设档后勿清）",
    )

    parser.add_argument("--id-auth-user-id", help="查询实名认证记录")
    parser.add_argument(
        "--id-auth-output",
        choices=["latest-reason", "json"],
        default="latest-reason",
        help="实名认证查询输出格式",
    )
    parser.add_argument("--id-auth-reset-expire-user-id", help="设置认证过期时间 userId")
    parser.add_argument("--id-auth-expire-ms", type=int, help="认证过期毫秒时间戳")
    parser.add_argument(
        "--id-auth-expire-at",
        help="认证过期时间（自然语言/日期），如 tomorrow/明天、+1d、2026-05-30 23:59:59",
    )
    parser.add_argument("--id-auth-delete-user-id", help="清除用户认证信息")
    parser.add_argument("--id-auth-del-relation-user-id", help="按场景删除真人认证 userId")
    parser.add_argument(
        "--id-auth-relation-scene",
        choices=["DEALER", "ANCHOR"],
        help="真人认证场景：DEALER=币商，ANCHOR=普通/主播",
    )
    parser.add_argument("--id-auth-fix-failure-user-id", help="解决认证失败（清 reason 关联账号）")

    parser.add_argument("--user-app-language-user-id", help="查看用户 app 语言 userId（getUserVersionInfo）")
    parser.add_argument("--user-app-language-lang", default="en", help="getUserVersionInfo lang（默认 en）")
    parser.add_argument("--user-prop-wear-user-id", help="佩戴/卸下装扮 userId（updatePropWearState）")
    parser.add_argument("--user-prop-wear-prop-id", help="装扮实例 propId（用户背包/装扮中心条目 id）")
    parser.add_argument(
        "--user-prop-wear-state",
        type=int,
        choices=[0, 1],
        help="佩戴状态：1=佩戴（默认）0=卸下",
    )
    parser.add_argument("--user-prop-query-user-id", help="查询用户拥有装扮 userId（queryOwnPropList）")
    parser.add_argument("--user-prop-type-code", help="装扮 propTypeCode，如 10144=资料页背景")
    parser.add_argument("--user-prop-lang", default="en", help="queryOwnPropList lang（默认 en）")
    parser.add_argument("--user-prop-app-id", type=int, help="queryOwnPropList appId（默认 2005）")
    parser.add_argument(
        "--user-prop-output",
        choices=["summary", "json"],
        default="summary",
        help="装扮查询输出格式：summary=摘要（默认）；json=完整响应 JSON",
    )

    parser.add_argument("--diamond-user-id", help="发放钻石 userId")
    parser.add_argument("--diamond-num", type=int, help="发放钻石数量")
    parser.add_argument("--diamond-query-user-id", help="查询用户钻石余额 userId（queryUserAccount）")
    parser.add_argument(
        "--sing-contest-signup-user-id",
        help="歌唱大赛报名 signupSubmit userId（对齐 100079102 抓包字段）",
    )
    parser.add_argument(
        "--sing-contest-signup-room-id",
        help="歌唱大赛报名 roomId（须为 userId 房主房间）",
    )
    parser.add_argument("--sing-contest-signup-whatsapp", default="1111111", help="whatsappNumber（默认 1111111）")
    parser.add_argument(
        "--sing-contest-signup-audio-guid",
        help="报名音频 guid（默认 Tunnel 100079102 共用 opus guid）",
    )
    parser.add_argument("--sing-contest-signup-mmuid", help="可选覆盖 mmuid")
    parser.add_argument(
        "--sing-contest-draw-lottery-user-id",
        help="歌唱大赛 H5 抽奖 drawLottery userId",
    )
    parser.add_argument(
        "--sing-contest-update-user-id",
        help="歌唱大赛 CMS 调整选手赛段票数 userId（updateContestant）",
    )
    parser.add_argument(
        "--sing-contest-update-room-id",
        help="歌唱大赛 updateContestant roomId（房主房间）",
    )
    parser.add_argument(
        "--sing-contest-update-diff-vote-num",
        type=int,
        help="歌唱大赛 updateContestant diffStageVoteNum（正值加票、负值减票）",
    )
    parser.add_argument(
        "--sing-contest-update-phone-country",
        default="65",
        help="歌唱大赛 updateContestant phoneCountry（默认 65）",
    )
    parser.add_argument(
        "--sing-contest-update-whatsapp",
        default="5556558",
        help="歌唱大赛 updateContestant whatsapp（默认 5556558）",
    )
    parser.add_argument(
        "--guild-device-mmuidv3",
        help="设备 mmuid 或 mmuidv3（getAnchorByMmuidv3Record）",
    )
    parser.add_argument(
        "--guild-anchor-user-ids-json",
        help='曾加入公会 userId 列表 JSON 数组（batchDelAnchorMmuidv3Record），如 ["100138000"]',
    )
    parser.add_argument(
        "--activity-reward-im-user-id",
        help="活动中心消息聚合 IM：目标 userId（sendActivityRewardIm；imId 默认取自模板）",
    )
    parser.add_argument(
        "--activity-reward-im-id",
        help="活动中心消息聚合 IM：覆盖模板内默认 imId（可选）",
    )
    parser.add_argument(
        "--activity-reward-im-replace",
        default="",
        help="活动中心消息聚合 IM：replace 占位替换（默认空）",
    )
    parser.add_argument(
        "--guild-force-trade-level",
        type=int,
        help="强制修改公会等级：目标等级 int（testUpdateTradeLevel；须与 --guild-force-trade-id 同用）",
    )
    parser.add_argument(
        "--guild-force-trade-id",
        help="强制修改公会等级：公会 tradeUnionId（testUpdateTradeLevel）",
    )
    parser.add_argument(
        "--bd-bigr-settle-user-id",
        help="BD挖猎：挖猎大R用户 ID（updateBigrSettleDate）",
    )
    parser.add_argument(
        "--bd-bigr-settle-date",
        help="BD挖猎：大R结算日期 yyyyMMdd（updateBigrSettleDate；测试通常填当日）",
    )
    parser.add_argument(
        "--bd-guild-settle-period-start",
        help="BD挖猎：公会返利起算日 yyyyMMdd（triggerTradeSettleByPeriodStart）",
    )
    parser.add_argument(
        "--bd-guild-settle-trade-union-id",
        help="BD挖猎：公会 tradeUnionId（triggerTradeSettleByPeriodStart）",
    )
    parser.add_argument(
        "--guild-super-trade-invite-record-date",
        help="清除母公会长当日邀请记录：日期 yyyyMMdd（sub:trade:invite:record）",
    )
    parser.add_argument(
        "--guild-super-trade-invite-record-user-id",
        help="清除母公会长当日邀请记录：母公会长 userId",
    )
    parser.add_argument(
        "--change-user-area-user-id",
        help="修改用户大区 userId（changeAreaForTest；params=userId, 大区代码）",
    )
    parser.add_argument(
        "--user-area",
        choices=sorted(USER_AREA_CODES),
        default="MENA",
        help="目标大区代码：MENA/TR/RU/SEA/SA/CN（默认 MENA）",
    )
    parser.add_argument(
        "--query-user-by-phone",
        help="按手机号查询 userId（queryLoginStatusV2；data 为空表示未注册）",
    )
    parser.add_argument(
        "--cancel-user",
        dest="cancel_user_id",
        metavar="USER_ID",
        help="注销账号 userId（voga-mts-user-backdoor；userCancelService.cancelUserReal）",
    )
    parser.add_argument(
        "--charm-query-user-id",
        help="查询魅力等级 userId（getCharmInfoNoAvatar）",
    )
    parser.add_argument(
        "--wealth-query-user-id",
        help="查询财富等级 userId（getWealthInfoNoAvatar）",
    )
    parser.add_argument(
        "--game-exp-user-id",
        help="增加游戏经验 userId（backdoor gameLevelUpdate bettingAmount）",
    )
    parser.add_argument(
        "--game-exp-amount",
        type=int,
        help="游戏经验增量 bettingAmount（与 --game-exp-user-id 联用）",
    )
    parser.add_argument(
        "--game-level-user-id",
        help="升至目标游戏等级 userId（backdoor gameLevelUpdate 按门槛补经验）",
    )
    parser.add_argument(
        "--game-level-target",
        type=int,
        help="目标游戏等级 1-21（与 --game-level-user-id 联用）",
    )
    parser.add_argument(
        "--wealth-incr-user-id",
        help="增加财富值 userId（gift-statistics-stage incrUserSendGiftDiamondsNum）",
    )
    parser.add_argument(
        "--wealth-incr-num",
        type=int,
        help="增加财富值 num（与 --wealth-incr-user-id 联用）",
    )
    parser.add_argument(
        "--charm-incr-user-id",
        help="增加魅力值 userId（gift-statistics-stage incrUserReceiveGiftDiamondsNum）",
    )
    parser.add_argument(
        "--charm-incr-num",
        type=int,
        help="增加魅力值 num（与 --charm-incr-user-id 联用）",
    )
    parser.add_argument(
        "--wealth-decr-user-id",
        help="减少财富值 userId（gift-statistics-stage incrUserSendGiftDiamondsNum 传负 num）",
    )
    parser.add_argument(
        "--wealth-decr-num",
        type=int,
        help="减少财富值 num（与 --wealth-decr-user-id 联用，传正值）",
    )
    parser.add_argument(
        "--charm-decr-user-id",
        help="减少魅力值 userId（gift-statistics-stage incrUserReceiveGiftDiamondsNum 传负 num）",
    )
    parser.add_argument(
        "--charm-decr-num",
        type=int,
        help="减少魅力值 num（与 --charm-decr-user-id 联用，传正值）",
    )
    parser.add_argument(
        "--wealth-charm-output",
        choices=["summary", "json"],
        default="summary",
        help="财富/魅力查询输出格式：summary=摘要（默认）；json=完整响应 JSON",
    )
    parser.add_argument(
        "--phone-area-code",
        default=None,
        help="手机号区号（测试默认 86；--线上环境 默认 966；也可在号码中带 +区号）",
    )
    parser.add_argument("--phone-app-id", type=int, help="queryLoginStatusV2 的 appId（默认 config.json 中 2005）")
    parser.add_argument(
        "--phone-output",
        choices=["summary", "json"],
        default="summary",
        help="手机号查 userId 输出格式：summary=摘要（默认）；json=完整响应 JSON",
    )
    parser.add_argument(
        "--diamond-output",
        choices=["summary", "json"],
        default="summary",
        help="钻石查询输出格式：summary=摘要（默认）；json=完整响应 JSON",
    )
    parser.add_argument("--package-gift-user-id", help="背包礼物 userId（下发）或送礼方（--package-gift-send）")
    parser.add_argument("--package-gift-num", type=int, help="每种礼物 productNum（默认 1）")
    parser.add_argument("--package-gift-give-user-id", help="giveUserId（addPackageGift 可选）")
    parser.add_argument(
        "--package-gift-send",
        action="store_true",
        help="背包礼物流程：默认 addPackageGift + sendMiddlePackageGift，但 success 以真实到账为准（见 --package-gift-add-only）",
    )
    parser.add_argument(
        "--package-gift-add-only",
        action="store_true",
        help="仅 addPackageGift 下发到送礼方背包（MOA 可稳定完成的部分）",
    )
    parser.add_argument(
        "--package-gift-accept-moa-send",
        action="store_true",
        help="信任 sendMiddlePackageGift 的 result=true（不推荐；通常未触发 v2/gift/send）",
    )
    parser.add_argument("--package-gift-to-user-id", help="背包送礼收礼方 userId")
    parser.add_argument(
        "--package-gift-base-id",
        help="背包礼物 baseProductId（默认 config package_gift.sendDefaultBaseProductId=2005001494 Chocolate 99钻）",
    )
    parser.add_argument(
        "--package-gift-batch-base-ids",
        help="多种背包礼物 baseProductId，逗号分隔；须逐个 addPackageGift（每种单独一次 MOA 调用）",
    )
    parser.add_argument(
        "--gift-room-combo",
        action="store_true",
        help="房内礼物连击：按抓包 POST /v2/gift/send（comboId + comboIndex 1..N）",
    )
    parser.add_argument("--gift-combo-sender", help="连击送礼人 userId")
    parser.add_argument("--gift-combo-receiver", help="连击收礼人 userId")
    parser.add_argument("--gift-combo-room-id", help="房间 roomId")
    parser.add_argument("--gift-combo-gift-id", help="礼物 productId")
    parser.add_argument(
        "--gift-combo-total",
        type=int,
        help="连击总次数（含首送，默认读模板 _meta.comboTotalExample 或 3）",
    )
    parser.add_argument("--gift-combo-id", default="", help="可选固定 comboId（默认 UUID）")
    parser.add_argument(
        "--gift-combo-dry-run",
        action="store_true",
        help="仅组装连击 payload 不 POST（Stage 实例不可达时验收结构）",
    )
    parser.add_argument(
        "--package-gift-skip-add",
        action="store_true",
        help="背包送礼时跳过 addPackageGift（送礼方背包已有该礼物时使用）",
    )

    parser.add_argument(
        "--room-set-level-room-id",
        help="设置房间等级：房间 ID（downgradeRoomLevelForTest）",
    )
    parser.add_argument("--room-set-level", type=int, help="设置房间等级：目标等级（downgradeRoomLevelForTest）")

    parser.add_argument("--room-bot-room-id", help="增加房间机器人：房间 ID（addOnlineUsersToRoom）")
    parser.add_argument("--room-bot-total", type=int, help="增加房间机器人：在线机器人总数")
    parser.add_argument("--room-bot-on-mic", type=int, help="增加房间机器人：麦上机器人数量")

    parser.add_argument("--room-online-room-id", help="增加房间在线人数：房间 ID（room-test-stage addOnlineUsersToRoom）")
    parser.add_argument("--room-online-limit", type=int, default=0, help="增加房间在线人数：进房人数上限（0=不限制，默认 0）")
    parser.add_argument("--room-online-mic", type=int, default=0, help="增加房间在线人数：自动上麦人数（0=不自动上麦，默认 0）")

    parser.add_argument("--room-apply-seat-user-id", help="房间上麦：userId（applySeat）")
    parser.add_argument("--room-apply-seat-room-id", help="房间上麦：roomId")
    parser.add_argument("--room-apply-seat-id", help="房间上麦：麦位 seatId")
    parser.add_argument("--room-apply-seat-area", default="MENA", help="房间上麦：area（默认 MENA）")
    parser.add_argument("--room-apply-seat-lang", default="en", help="房间上麦：lang（默认 en）")
    parser.add_argument("--room-apply-seat-os", default="android", help="房间上麦：os/osType（默认 android）")
    parser.add_argument("--room-apply-seat-country", default="B1", help="房间上麦：country（默认 B1）")

    parser.add_argument("--room-leave-seat-user-id", help="房间下麦：userId（leaveSeat）")
    parser.add_argument("--room-leave-seat-room-id", help="房间下麦：roomId")
    parser.add_argument("--room-leave-seat-area", default="MENA", help="房间下麦：area（默认 MENA）")
    parser.add_argument("--room-leave-seat-lang", default="en", help="房间下麦：lang（默认 en）")
    parser.add_argument("--room-leave-seat-os", default="android", help="房间下麦：os/osType（默认 android）")
    parser.add_argument("--room-leave-seat-country", default="B1", help="房间下麦：country（默认 B1）")

    parser.add_argument("--red-packet-send-user-id", help="房间发红包：userId（sendRedPacket）")
    parser.add_argument("--red-packet-send-room-id", help="房间发红包：roomId")
    parser.add_argument("--red-packet-send-diamond-amount", type=int, help="房间发红包：diamondAmount（总钻石）")
    parser.add_argument("--red-packet-send-count", type=int, help="房间发红包：count（份数）")
    parser.add_argument("--red-packet-send-target-type", type=int, default=1, help="房间发红包：targetType（默认 1 房间内用户）")
    parser.add_argument("--red-packet-send-condition-type", type=int, default=1, help="房间发红包：conditionType（默认 1 无门槛）")
    parser.add_argument("--red-packet-send-delay-second", type=int, default=0, help="房间发红包：delaySecond（默认 0 立即）")
    parser.add_argument("--red-packet-send-member-level", type=int, default=0, help="房间发红包：memberLevel（默认 0）")
    parser.add_argument("--red-packet-send-area", default="MENA", help="房间发红包：area（默认 MENA）")
    parser.add_argument("--red-packet-send-lang", default="en", help="房间发红包：lang（默认 en）")
    parser.add_argument("--red-packet-send-os", default="ios", help="房间发红包：os/osType（默认 ios）")

    parser.add_argument("--red-packet-claim-user-id", help="房间抢红包：userId（claimRedPacket）")
    parser.add_argument("--red-packet-claim-room-id", help="房间抢红包：roomId")
    parser.add_argument("--red-packet-claim-packet-id", help="房间抢红包：packetId（getRoomLittleRedPacketList）")
    parser.add_argument("--red-packet-claim-area", default="MENA", help="房间抢红包：area（默认 MENA）")
    parser.add_argument("--red-packet-claim-lang", default="en", help="房间抢红包：lang（默认 en）")
    parser.add_argument("--red-packet-claim-os", default="ios", help="房间抢红包：os/osType（默认 ios）")

    parser.add_argument("--room-create-user-id", help="房间创建：userId（getUserCreateRoom）")
    parser.add_argument("--room-create-area", default="MENA", help="房间创建：area（默认 MENA）")
    parser.add_argument("--room-create-lang", default="en", help="房间创建：lang（默认 en）")
    parser.add_argument("--room-create-os", default="android", help="房间创建：os/osType（默认 android）")
    parser.add_argument("--room-create-country", default="B1", help="房间创建：country（默认 B1）")

    parser.add_argument("--room-enter-room-user-id", help="房间进房：userId（enterRoom）")
    parser.add_argument("--room-enter-room-room-id", help="房间进房：roomId")
    parser.add_argument("--room-enter-room-area", default="MENA", help="房间进房：area（默认 MENA）")
    parser.add_argument("--room-enter-room-lang", default="en", help="房间进房：lang（默认 en）")
    parser.add_argument("--room-enter-room-os", default="android", help="房间进房：os/osType（默认 android）")
    parser.add_argument("--room-enter-room-country", default="B1", help="房间进房：country（默认 B1）")

    parser.add_argument("--room-enter-basic-user-id", help="房间进房基础信息：userId（enterRoomBasicInfo）")
    parser.add_argument("--room-enter-basic-room-id", help="房间进房基础信息：roomId")
    parser.add_argument("--room-enter-basic-area", default="MENA", help="房间进房基础信息：area（默认 MENA）")
    parser.add_argument("--room-enter-basic-lang", default="en", help="房间进房基础信息：lang（默认 en）")
    parser.add_argument("--room-enter-basic-os", default="android", help="房间进房基础信息：os/osType（默认 android）")
    parser.add_argument("--room-enter-basic-country", default="B1", help="房间进房基础信息：country（默认 B1）")

    parser.add_argument("--room-leave-room-user-id", help="房间退房：userId（leaveRoom）")
    parser.add_argument("--room-leave-room-room-id", help="房间退房：roomId")
    parser.add_argument("--room-leave-room-area", default="MENA", help="房间退房：area（默认 MENA）")
    parser.add_argument("--room-leave-room-lang", default="en", help="房间退房：lang（默认 en）")
    parser.add_argument("--room-leave-room-os", default="android", help="房间退房：os/osType（默认 android）")
    parser.add_argument("--room-leave-room-country", default="B1", help="房间退房：country（默认 B1）")

    parser.add_argument("--room-close-status-user-id", help="房间关闭开关：房主 userId（setCloseStatus）")
    parser.add_argument("--room-close-status-room-id", help="房间关闭开关：roomId")
    parser.add_argument(
        "--room-close-status",
        choices=("0", "1"),
        help="房间关闭开关：0=开启 1=关闭",
    )
    parser.add_argument("--room-close-status-area", default="MENA", help="房间关闭开关：area（默认 MENA）")
    parser.add_argument("--room-close-status-lang", default="en", help="房间关闭开关：lang（默认 en）")
    parser.add_argument("--room-close-status-os", default="android", help="房间关闭开关：os（默认 android）")
    parser.add_argument("--room-close-status-country", default="B1", help="房间关闭开关：country（默认 B1）")

    parser.add_argument("--room-kick-user-id", help="房间踢人：房主 userId（kickOutOfRoom，须为该 roomId 房主）")
    parser.add_argument("--room-kick-room-id", help="房间踢人：roomId")
    parser.add_argument("--room-kick-remote-user-id", help="房间踢人：被踢用户 remoteUserId")
    parser.add_argument(
        "--room-kick-duration-hours", default="1", help="房间踢人：禁入时长小时数 kickDurationHours（默认 1）"
    )
    parser.add_argument("--room-kick-source", default="popup", help="房间踢人：source（默认 popup）")
    parser.add_argument("--room-kick-req-source", default="mini_profile", help="房间踢人：reqSource（默认 mini_profile）")
    parser.add_argument("--room-kick-area", default="MENA", help="房间踢人：area（默认 MENA）")
    parser.add_argument("--room-kick-lang", default="en", help="房间踢人：lang（默认 en）")
    parser.add_argument("--room-kick-os", default="android", help="房间踢人：os/osType（默认 android）")
    parser.add_argument("--room-kick-country", default="B1", help="房间踢人：country（默认 B1）")

    parser.add_argument(
        "--room-kick-out-list-user-id",
        help="房间踢出名单列表：操作者 userId（kickOutOfRoomUsers，须房主/房管）",
    )
    parser.add_argument("--room-kick-out-list-room-id", help="房间踢出名单列表：roomId")
    parser.add_argument(
        "--room-kick-out-list-offset",
        type=int,
        default=0,
        help="房间踢出名单列表：分页 offset（默认 0）",
    )
    parser.add_argument("--room-kick-out-list-area", default="MENA", help="房间踢出名单列表：area（默认 MENA）")
    parser.add_argument("--room-kick-out-list-lang", default="en", help="房间踢出名单列表：lang（默认 en）")
    parser.add_argument("--room-kick-out-list-os", default="android", help="房间踢出名单列表：os/osType（默认 android）")
    parser.add_argument("--room-kick-out-list-country", default="B1", help="房间踢出名单列表：country（默认 B1）")

    parser.add_argument(
        "--room-kick-out-remove-user-id",
        help="房间移除踢出名单：操作者 userId（removeKickOutOfRoomUser，须房主）",
    )
    parser.add_argument("--room-kick-out-remove-room-id", help="房间移除踢出名单：roomId")
    parser.add_argument(
        "--room-kick-out-remove-remote-user-id",
        help="房间移除踢出名单：被移除用户 remoteUserId",
    )
    parser.add_argument("--room-kick-out-remove-area", default="MENA", help="房间移除踢出名单：area（默认 MENA）")
    parser.add_argument("--room-kick-out-remove-lang", default="en", help="房间移除踢出名单：lang（默认 en）")
    parser.add_argument(
        "--room-kick-out-remove-os",
        default="android",
        help="房间移除踢出名单：os/osType（默认 android）",
    )
    parser.add_argument("--room-kick-out-remove-country", default="B1", help="房间移除踢出名单：country（默认 B1）")

    parser.add_argument(
        "--room-blacklist-remove-user-id",
        help="房间移除黑名单：操作者 userId（removeUserFromBlacklist，须房主；非踢出 kick out 名单）",
    )
    parser.add_argument("--room-blacklist-remove-room-id", help="房间移除黑名单：roomId")
    parser.add_argument(
        "--room-blacklist-remove-remote-user-id",
        help="房间移除黑名单：被移除用户 remoteUserId",
    )
    parser.add_argument("--room-blacklist-remove-area", default="MENA", help="房间移除黑名单：area（默认 MENA）")
    parser.add_argument("--room-blacklist-remove-lang", default="en", help="房间移除黑名单：lang（默认 en）")
    parser.add_argument(
        "--room-blacklist-remove-os", default="android", help="房间移除黑名单：os/osType（默认 android）"
    )
    parser.add_argument("--room-blacklist-remove-country", default="B1", help="房间移除黑名单：country（默认 B1）")

    parser.add_argument("--room-clear-user-id", help="房间清屏：操作者 userId（clearRoomMsg，须房主/管理员/超管）")
    parser.add_argument("--room-clear-room-id", help="房间清屏：roomId")
    parser.add_argument("--room-clear-area", default="MENA", help="房间清屏：area（默认 MENA）")
    parser.add_argument("--room-clear-lang", default="en", help="房间清屏：lang（默认 en）")
    parser.add_argument("--room-clear-os", default="android", help="房间清屏：os/osType（默认 android）")
    parser.add_argument("--room-clear-country", default="B1", help="房间清屏：country（默认 B1）")

    parser.add_argument("--pk-rank-user-id", help="PK榜-增加PK值：用户 ID（handlePkRank）")
    parser.add_argument("--pk-rank-value", type=int, help="PK榜-增加PK值：增加的 PK 值")
    parser.add_argument("--user-reg-time-user-id", help="用户-查询注册时间：用户 ID（userVipTaskDao.getUserRegTime）")
    parser.add_argument("--user-set-reg-time-user-id", help="用户-设置注册时间：用户 ID（userVipTaskDao.saveUserRegTime）")
    parser.add_argument(
        "--year-end-gala-event-user-id",
        help="年末盛典-查事件进度：userId（yearEndGalaService.getEventProgress）",
    )
    parser.add_argument(
        "--year-end-gala-event-room-id",
        help="年末盛典-查事件进度：roomId",
    )
    parser.add_argument(
        "--year-end-gala-event-area",
        default="MENA",
        help="年末盛典-查事件进度：AreaEnum（默认 MENA）",
    )
    parser.add_argument(
        "--recharge-rebate-user-id",
        help="Ultra Recharge 模拟充值：用户 ID（rechargeRebateService.handleRecharge）",
    )
    parser.add_argument(
        "--recharge-rebate-diamonds",
        type=int,
        help="Ultra Recharge 模拟充值：充值钻石数（实际入账钻，Long）",
    )
    parser.add_argument(
        "--recharge-rebate-flow-user-id",
        help="Ultra Recharge 增加流水：用户 ID（fundFlowService.incrRechargeFlow）",
    )
    parser.add_argument(
        "--recharge-rebate-flow-diamonds",
        type=int,
        help="Ultra Recharge 增加流水：充值钻石数（与模拟充值一致，Long）",
    )
    parser.add_argument(
        "--recharge-rebate-flow-date",
        help="Ultra Recharge 增加流水：日期 yyyyMMdd（默认当天，Asia/Shanghai）",
    )
    parser.add_argument(
        "--recharge-rebate-blacklist-user-id",
        help="Ultra Recharge 添加黑名单：用户 ID（fundFlowDao.setUserBlacklist）",
    )
    parser.add_argument(
        "--recharge-rebate-blacklist-remove-user-id",
        help="Ultra Recharge 删除黑名单：用户 ID（fundFlowDao.deleteUserBlacklist）",
    )
    parser.add_argument(
        "--user-set-reg-time-at",
        help="用户-设置注册时间：目标时间（毫秒时间戳 或 YYYY-MM-DD HH:MM:SS 或 yesterday/2天前 等）",
    )
    parser.add_argument("--user-home-country-user-id", help="用户-修改注册国家：用户 ID（mdp-user-service updateUser）")
    parser.add_argument("--user-home-country", help="用户-修改注册国家：国家代码（如 EG、SA、TR）")
    parser.add_argument("--find-ip", help="IP-查询归属地：IP 地址（pip-new-search-service findIp）")
    parser.add_argument(
        "--pk-rank-query-week",
        help="PK榜-查询数值：周榜周期（周一 YYYYMMDD 或 this/本周；默认本周）",
    )
    parser.add_argument(
        "--pk-rank-settle-week-offset",
        type=int,
        help="PK榜-周结算发奖：周偏移（0=本周，-1=上周；calculateAndDistributeWeekPrize）",
    )
    parser.add_argument(
        "--across-pk-week-rank-settle-offset",
        type=int,
        help="跨房PK-周榜结算：周偏移（0=本周，-1=上周；settleAcrossPkWeekRank）",
    )

    parser.add_argument(
        "--room-day-rank-area",
        choices=["MENA", "TR", "RU", "SEA", "SA", "CN"],
        help="房间日榜奖励下发：大区（dispatchTotalRoomDayRankListPrize；默认 MENA）",
    )
    parser.add_argument(
        "--charm-day-rank-area",
        choices=["MENA", "TR", "RU", "SEA", "SA", "CN"],
        help="魅力日榜奖励下发：大区（dispatchTotalCharmRankListPrizeV2；默认 MENA）",
    )
    parser.add_argument(
        "--contrib-day-rank-area",
        choices=["MENA", "TR", "RU", "SEA", "SA", "CN"],
        help="贡献日榜奖励下发：大区（dispatchTotalContributionRankListPrizeV2；默认 MENA）",
    )
    parser.add_argument(
        "--user-rank-area",
        choices=["MENA", "TR", "RU", "SEA", "SA", "CN"],
        help="用户榜单奖励下发：大区（dispatchTotalUserRankListPrize；默认 MENA）",
    )
    parser.add_argument(
        "--user-rank-time-type",
        choices=["WEEK", "DAY", "MONTH"],
        default="WEEK",
        help="用户榜单奖励下发：周期类型（WEEK=周榜，DAY=日榜，MONTH=月榜；默认 WEEK；MONTH 自动使用 V2 方法）",
    )
    parser.add_argument(
        "--user-rank-cycle",
        choices=["NOW", "PRE"],
        default="NOW",
        help="用户榜单奖励下发：榜单周期（NOW=当前，PRE=上期；默认 NOW）",
    )

    parser.add_argument("--member-lv-room-id", help="房间成员陪伴值：房间 ID（doorIncrMemberLv）")
    parser.add_argument("--member-lv-user-id", help="房间成员陪伴值：用户 ID")
    parser.add_argument("--member-lv-exp", type=int, help="房间成员陪伴值：增加量")
    parser.add_argument("--member-lv-level", type=int, help="房间成员陪伴值：目标成员等级 lv1-lv20")
    parser.add_argument("--member-lv-current-exp", type=int, help="房间成员陪伴值：当前陪伴值（配合 --member-lv-level，默认 0）")
    parser.add_argument(
        "--room-member-room-id",
        help="快速添加房间成员：房间 ID（RoomMemberService.joinMember）",
    )
    parser.add_argument(
        "--room-member-user-id",
        help="快速添加房间成员：用户 ID",
    )
    parser.add_argument(
        "--room-member-area",
        default="MENA",
        help="快速添加房间成员：大区枚举（默认 MENA；可选 MENA/TR/RU/SEA/SA/CN/SAM）",
    )
    parser.add_argument(
        "--level-exp-mode",
        choices=["min", "max"],
        default="min",
        help="按等级升级时的目标经验：min=该等级最低阈值（默认）；max=该等级最高经验（下一级阈值-1）",
    )

    parser.add_argument(
        "--cp-ferris-tier",
        type=int,
        choices=[1, 2, 3, 4, 5],
        help="CP摩天轮档位（batchSetCpFerrisWheelTierLevel；1=D、2=C、3=B、4=A、5=S）",
    )
    parser.add_argument(
        "--cp-pairs",
        help="CP 对列表，逗号分隔，格式小uid-大uid（配合 --cp-ferris-tier）",
    )
    parser.add_argument("--cp-pair-left", help="单对 CP 左位 userId（小 uid，配合 --cp-pair-right）")
    parser.add_argument("--cp-pair-right", help="单对 CP 右位 userId（大 uid，配合 --cp-pair-left）")
    parser.add_argument(
        "--cp-ferris-area",
        choices=sorted(USER_AREA_CODES),
        help="CP摩天轮大区（distributeCpFerrisWheelBonusDiamonds / calculateAndDistributeCpFerrisWheelWeekPrize；仅 params[0]）",
    )
    parser.add_argument(
        "--cp-love-user-id",
        help="增加 CP 总恩爱值 loveValue：一方 userId（cp-moa addCpLoveValue；不作用于宝箱 currentLoveValue）",
    )
    parser.add_argument(
        "--cp-love-remote-id",
        help="增加 CP 总恩爱值：另一方 userId（须已有 CP 关系）",
    )
    parser.add_argument(
        "--cp-love-value",
        type=int,
        help="CP 总恩爱值 loveValue 增量（可为负；MOA 返回最新 loveValue）",
    )
    parser.add_argument(
        "--cp-ferris-user-id",
        help="增加 CP 摩天轮周期爱意值：一方 userId（addCpFerrisWheelValue）",
    )
    parser.add_argument(
        "--cp-ferris-remote-id",
        help="增加 CP 摩天轮周期爱意值：另一方 userId",
    )
    parser.add_argument(
        "--cp-ferris-value",
        type=int,
        help="增加 CP 摩天轮周期爱意值（正整数；服务端内部 diamonds*10）",
    )
    parser.add_argument(
        "--intimate-buddy-change-apply-user-id",
        help="挚友空间变更好友类型：发起方 userId（applyChangeBuddyTypeInvitation）",
    )
    parser.add_argument(
        "--intimate-buddy-change-accept-user-id",
        help="挚友空间变更好友类型：接受方 userId（acceptChangeBuddyTypeInvitation）",
    )
    parser.add_argument(
        "--intimate-partner-user-id",
        help="挚友 intimateId 对方 userId（与 --intimate-id 二选一，用于自动生成小-大 intimateId）",
    )
    parser.add_argument(
        "--intimate-id",
        help="挚友 intimateId（如 100465989-100486375）",
    )
    parser.add_argument(
        "--intimate-buddy-type",
        help="好友类型 buddyType：friend/bestie/brother/sister/soulmate",
    )
    parser.add_argument(
        "--intimate-relationship-type",
        default="2",
        help="relationshipType（默认 2=挚友/Friends）",
    )

    parser.add_argument("--activity-gift-from-user-id", help="活动模拟送礼：送礼方 userId")
    parser.add_argument("--activity-gift-to-user-id", help="活动模拟送礼：收礼方 userId")
    parser.add_argument(
        "--activity-gift-method",
        help="活动模拟送礼：MOA 方法名（如 handleGiftRamadan2026）；也可用 --moa-method",
    )
    parser.add_argument("--activity-gift-flag", help="活动模拟送礼：params[0]，默认 test")
    parser.add_argument("--activity-gift-product-id", help="活动模拟送礼：product_id")
    parser.add_argument("--activity-gift-product-num", type=int, help="活动模拟送礼：product_num")
    parser.add_argument("--activity-gift-price", type=int, help="活动模拟送礼：price")
    parser.add_argument("--activity-gift-real-fee", type=int, help="活动模拟送礼：real_fee")
    parser.add_argument("--activity-gift-total-fee", type=int, help="活动模拟送礼：total_fee")
    parser.add_argument("--activity-gift-room-id", default="", help="活动模拟送礼：room_id（房内送礼时填写）")

    parser.add_argument(
        "--new-user-invite-inviter-user-id",
        help="星光大使模拟拉新 testAddUser：邀请人 userId（params[0]）",
    )
    parser.add_argument(
        "--new-user-invite-invitee-user-id",
        help="星光大使模拟拉新 testAddUser：被邀请人 userId（params[1]）",
    )
    parser.add_argument(
        "--new-user-invite-extra",
        default="",
        help="星光大使模拟拉新 testAddUser：第三参预留字符串（默认空）",
    )
    parser.add_argument(
        "--yaha-appsflyer-user-id",
        help="Yaha 买量归因 setUserTag：userId（params[0]）",
    )
    parser.add_argument(
        "--yaha-appsflyer-region-tag",
        help="Yaha 买量归因 setUserTag：地区标签（params[1]，默认 gcc）",
    )
    parser.add_argument(
        "--yaha-appsflyer-channel-tag",
        help="Yaha 买量归因 setUserTag：投放/渠道标签（params[2]，默认 social）",
    )
    parser.add_argument(
        "--yaha-task-door-task-id",
        help="Yaha 主播任务 doorAdCompanionTaskUserId：任务/活动配置 id（params[0]）",
    )
    parser.add_argument(
        "--yaha-task-door-user-ids",
        help="Yaha 主播任务 doorAdCompanionTaskUserId：待加入 userId，逗号分隔（params[1] JSON 数组）",
    )
    parser.add_argument(
        "--medal-dispatch-user-id",
        help="徽章/勋章下发：用户 userId（dispatchMedalToUser）",
    )
    parser.add_argument(
        "--medal-dispatch-medal-id",
        help="徽章/勋章下发：勋章配置 id（yaahlan_medal_config.id）",
    )
    parser.add_argument(
        "--medal-dispatch-days",
        type=int,
        help="徽章/勋章下发：有效天数（默认 1；-1 永久）",
    )
    parser.add_argument(
        "--medal-dispatch-order-id",
        help="徽章/勋章下发：幂等订单号（不传则自动生成 system-medal-随机）",
    )
    parser.add_argument(
        "--nameplate-dispatch-user-id",
        help="铭牌下发：用户 userId（dispatchConfigCenterNameplateById）",
    )
    parser.add_argument(
        "--nameplate-dispatch-id",
        help="铭牌下发：铭牌 id（配置中心 nameplateId）",
    )
    parser.add_argument(
        "--nameplate-dispatch-valid-days",
        type=int,
        help="铭牌下发：有效天数（默认 7；内部换算为秒传给 MOA）",
    )

    parser.add_argument("--anniversary-egg-user-id", help="3周年砸金蛋：userId")
    parser.add_argument(
        "--anniversary-egg-room-id",
        help="3周年砸金蛋：roomId（不传则默认 Admin 查自己的房间 ownedRoomInfo.roomId）",
    )
    parser.add_argument(
        "--anniversary-egg-smash-count",
        type=int,
        help="3周年砸金蛋：期望本批砸蛋数（仅日志；实际次数以 smashEgg 返回值 / 剩余次数差值为准）",
    )
    parser.add_argument(
        "--anniversary-egg-remaining",
        type=int,
        help="3周年砸金蛋：当前剩余次数（不传则自动 getRemainChance）",
    )
    parser.add_argument(
        "--anniversary-egg-lang",
        default="en",
        help="3周年砸金蛋：语言（默认 en，对应 smashEgg 第 3 参）",
    )
    parser.add_argument(
        "--no-auto-sync-registry",
        action="store_true",
        help="试跑成功后不自动入库/刷新工具工作台（默认：未登记模板跑通后自动 sync_registry + catalog）",
    )

    return parser


def _apply_optional_headers(args: argparse.Namespace) -> None:
    for attr, env_key in (
        ("origin", "MOA_ORIGIN"),
        ("referer", "MOA_REFERER"),
        ("user_agent", "MOA_USER_AGENT"),
        ("request_source", "MOA_REQUEST_SOURCE"),
    ):
        value = getattr(args, attr, None)
        if value:
            os.environ[env_key] = value


def _apply_online_moa_args(args: argparse.Namespace, base_dir: str) -> None:
    """线上 MOA：overseas 集群 + .env.online.local；仅开放纯查询白名单。"""
    query_id = online_moa_query_requested(args)
    if query_id is None:
        raise ValueError(
            "线上环境 MOA 当前仅支持纯查询能力（见 online/config/registry.json MOA 节；须用户提示词含「线上环境」）"
        )

    load_online_env(base_dir)
    os.environ["ONLINE_ENV"] = "1"
    defaults = online_defaults()

    args.entry_url = os.environ.get("MOA_ONLINE_ENTRY_URL") or defaults.get("entryUrl") or args.entry_url
    args.cookie = os.environ.get("MOA_ONLINE_COOKIE") or args.cookie

    origin = os.environ.get("MOA_ONLINE_ORIGIN") or defaults.get("origin") or ""
    referer = os.environ.get("MOA_ONLINE_REFERER") or defaults.get("referer") or ""
    user_agent = os.environ.get("MOA_ONLINE_USER_AGENT") or ""
    request_source = os.environ.get("MOA_ONLINE_REQUEST_SOURCE") or defaults.get("requestSource") or ""

    if origin:
        os.environ["MOA_ORIGIN"] = origin
        args.origin = origin
    if referer:
        os.environ["MOA_REFERER"] = referer
        args.referer = referer
    if user_agent:
        os.environ["MOA_USER_AGENT"] = user_agent
        args.user_agent = user_agent
    if request_source:
        os.environ["MOA_REQUEST_SOURCE"] = request_source
        args.request_source = request_source

    for field, cfg_key in (("region", "region"), ("env", "env"), ("cluster", "cluster"), ("server", "server")):
        if getattr(args, field, None) is None:
            value = defaults.get(cfg_key)
            if value is not None:
                setattr(args, field, value)

    if args.momo_id is None and defaults.get("momoId"):
        args.momo_id = defaults.get("momoId")
    if args.momo_name is None and defaults.get("momoName"):
        args.momo_name = defaults.get("momoName")

    if not args.payload_file and not args.payload:
        login_cfg = online_query_login_status()
        template_file = str(login_cfg.get("templateFile") or "").strip()
        if template_file:
            repo = os.path.dirname(base_dir)
            args.payload_file = os.path.join(repo, "online", template_file)


def _print_request_info(args: argparse.Namespace, payload: dict[str, object]) -> None:
    settings = payload.get("settings") if isinstance(payload.get("settings"), dict) else {}
    params0: object = None
    params = payload.get("params")
    if isinstance(params, list) and params and isinstance(params[0], dict):
        params0 = params[0].get("value")
    extra = ""
    if isinstance(params0, dict) and "outOrderId" in params0:
        extra = f', outOrderId="{params0.get("outOrderId")}"'
    print(
        "请求信息: "
        f'entry_url="{args.entry_url}", '
        f'service_url="{payload.get("url")}", '
        f'method="{payload.get("method")}", '
        f'host="{settings.get("host", "")}", '
        f'time="{settings.get("time", "")}", '
        f'expr="{params0 if isinstance(params0, str) else ""}"'
        f"{extra}",
        file=sys.stderr,
    )


def _print_level_summary(args: argparse.Namespace, resp: dict[str, object]) -> None:
    if args.query_current:
        inner_ec, inner_em, inner_result = extract_inner_result(resp)
        if inner_ec != 0:
            print(f"业务返回失败: ec={inner_ec}, em={inner_em}", file=sys.stderr)
            raise SystemExit(4)
        current_exp = parse_current_exp_from_inner(inner_result)
        thresholds = room_level_thresholds()
        lv = level_by_exp(current_exp, thresholds)
        next_lv = lv + 1 if (lv + 1) in thresholds else None
        next_threshold = thresholds.get(next_lv) if next_lv else None
        remaining = (next_threshold - current_exp) if next_threshold is not None else None
        print(
            json.dumps(
                {
                    "roomId": args.room_id,
                    "currentExp": current_exp,
                    "level": lv,
                    "nextLevelThreshold": next_threshold,
                    "remainingToNextLevel": remaining,
                },
                ensure_ascii=False,
                indent=2,
            )
        )


def _print_response(args: argparse.Namespace, resp: dict[str, object]) -> None:
    if args.query_user_by_phone is not None and args.phone_output == "summary":
        inner_ec, inner_em, inner_result = extract_inner_result(resp)
        if inner_ec != 0:
            print(f"业务返回失败: ec={inner_ec}, em={inner_em}", file=sys.stderr)
            raise SystemExit(4)
        area_code, mobile = normalize_mobile_login(args.query_user_by_phone, resolve_phone_area_code(args))
        summary = parse_login_status_summary(area_code, mobile, inner_result)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.vip_query_current:
        inner_ec, inner_em, inner_result = extract_inner_result(resp)
        if inner_ec != 0:
            print(f"业务返回失败: ec={inner_ec}, em={inner_em}", file=sys.stderr)
            raise SystemExit(4)
        summary = parse_vip_info_summary(args.vip_user_id, inner_result)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.id_auth_user_id is not None and args.id_auth_output == "latest-reason":
        _print_id_auth_latest_reason(resp)
        return

    if args.user_prop_query_user_id is not None and args.user_prop_output == "summary":
        inner_ec, inner_em, inner_result = extract_inner_result(resp)
        if inner_ec != 0:
            print(f"业务返回失败: ec={inner_ec}, em={inner_em}", file=sys.stderr)
            raise SystemExit(4)
        summary = parse_user_prop_summary(
            args.user_prop_query_user_id,
            args.user_prop_type_code or "",
            inner_result,
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.diamond_query_user_id is not None and args.diamond_output == "summary":
        inner_ec, inner_em, inner_result = extract_inner_result(resp)
        if inner_ec != 0:
            print(f"业务返回失败: ec={inner_ec}, em={inner_em}", file=sys.stderr)
            raise SystemExit(4)
        summary = parse_diamond_account_summary(args.diamond_query_user_id, inner_result)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.charm_query_user_id is not None and args.wealth_charm_output == "summary":
        inner_ec, inner_em, inner_result = extract_inner_result(resp)
        if inner_ec != 0:
            print(f"业务返回失败: ec={inner_ec}, em={inner_em}", file=sys.stderr)
            raise SystemExit(4)
        summary = parse_charm_info_summary(args.charm_query_user_id, inner_result)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.wealth_query_user_id is not None and args.wealth_charm_output == "summary":
        inner_ec, inner_em, inner_result = extract_inner_result(resp)
        if inner_ec != 0:
            print(f"业务返回失败: ec={inner_ec}, em={inner_em}", file=sys.stderr)
            raise SystemExit(4)
        summary = parse_wealth_info_summary(args.wealth_query_user_id, inner_result)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.family_query_joined_user_id is not None:
        inner_ec, inner_em, inner_result = extract_inner_result(resp)
        if inner_ec != 0:
            print(f"业务返回失败: ec={inner_ec}, em={inner_em}", file=sys.stderr)
            raise SystemExit(4)
        summary = parse_user_joined_family_summary(args.family_query_joined_user_id, inner_result)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.family_query_members:
        inner_ec, inner_em, inner_result = extract_inner_result(resp)
        if inner_ec != 0:
            print(f"业务返回失败: ec={inner_ec}, em={inner_em}", file=sys.stderr)
            raise SystemExit(4)
        summary = parse_family_members_summary(args.family_id, inner_result)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.family_query_create_time:
        inner_ec, inner_em, inner_result = extract_inner_result(resp)
        if inner_ec != 0:
            print(f"业务返回失败: ec={inner_ec}, em={inner_em}", file=sys.stderr)
            raise SystemExit(4)
        summary = parse_family_create_time_summary(args.family_id, inner_result)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.family_delete:
        inner_ec, inner_em, inner_result = extract_inner_result(resp)
        if inner_ec != 0:
            print(f"业务返回失败: ec={inner_ec}, em={inner_em}", file=sys.stderr)
            raise SystemExit(4)
        summary = parse_family_delete_summary(
            args.family_id,
            args.family_delete_owner_id,
            inner_result,
        )
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.family_query_current:
        inner_ec, inner_em, inner_result = extract_inner_result(resp)
        if inner_ec != 0:
            print(f"业务返回失败: ec={inner_ec}, em={inner_em}", file=sys.stderr)
            raise SystemExit(4)
        summary = parse_family_exp_summary(args.family_id, inner_result)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    if args.family_decrease_exp is not None and args.family_id is not None:
        inner_ec, inner_em, inner_result = extract_inner_result(resp)
        if inner_ec != 0:
            print(f"业务返回失败: ec={inner_ec}, em={inner_em}", file=sys.stderr)
            raise SystemExit(4)
        try:
            summary = parse_family_exp_summary(args.family_id, inner_result)
            print(json.dumps(summary, ensure_ascii=False, indent=2))
        except RuntimeError:
            print(json.dumps(resp, ensure_ascii=False, indent=2))
        return

    if args.family_fund_tier is not None:
        inner_ec, inner_em, inner_result = extract_inner_result(resp)
        if inner_ec != 0:
            print(f"业务返回失败: ec={inner_ec}, em={inner_em}", file=sys.stderr)
            raise SystemExit(4)
        updated = parse_family_fund_tier_set_count(inner_result)
        if updated <= 0:
            print(f"家族基金档位设置失败：未更新任何家族（updated={updated}）", file=sys.stderr)
            raise SystemExit(4)
        print(
            json.dumps(
                {
                    "updatedFamilyCount": updated,
                    "fundTier": args.family_fund_tier,
                    "familyIds": args.family_fund_ids or args.family_id,
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return

    if args.family_fund_contrib == 0 and args.family_id is not None:
        inner_ec, inner_em, inner_result = extract_inner_result(resp)
        if inner_ec != 0:
            print(f"业务返回失败: ec={inner_ec}, em={inner_em}", file=sys.stderr)
            raise SystemExit(4)
        week_key = resolve_family_fund_week_key(args.family_fund_week)
        summary = parse_family_fund_summary(args.family_id, week_key, inner_result)
        print(json.dumps(summary, ensure_ascii=False, indent=2))
        return

    print(json.dumps(resp, ensure_ascii=False, indent=2))


def _print_id_auth_latest_reason(resp: dict[str, object]) -> None:
    inner_ec, inner_em, inner_result = extract_inner_result(resp)
    if inner_ec != 0:
        print(f"业务返回失败: ec={inner_ec}, em={inner_em}", file=sys.stderr)
        raise SystemExit(4)
    if not isinstance(inner_result, dict):
        print("无法解析实名认证业务返回 result（不是 object）", file=sys.stderr)
        raise SystemExit(4)
    latest = (inner_result.get("data") or {}).get("list") if isinstance(inner_result.get("data"), dict) else None
    if not isinstance(latest, list) or not latest:
        print("")
    else:
        reason = latest[0].get("reason")
        if isinstance(reason, (dict, list)):
            print(json.dumps(reason, ensure_ascii=False))
        else:
            print("" if reason is None else str(reason))


def _exit_with_auto_sync(code: int, args: argparse.Namespace) -> int:
    if code != 0 or args.no_auto_sync_registry:
        return code
    try:
        from .registry_sync import auto_sync_registry_after_success

        auto_sync_registry_after_success(getattr(args, "payload_file", None))
    except (OSError, ValueError, RuntimeError, json.JSONDecodeError) as e:
        print(f"auto_sync_registry 失败: {e}", file=sys.stderr)
    return code


def _hydrate_web_agent_audit_env() -> None:
    try:
        repo = Path(__file__).resolve().parents[2]
        web_agent = repo / "platform" / "web_agent"
        path = str(web_agent)
        if path not in sys.path:
            sys.path.insert(0, path)
        from web_agent_audit_context import hydrate_audit_env_from_store

        hydrate_audit_env_from_store()
    except Exception:  # noqa: BLE001
        return


def main() -> int:
    base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    load_local_env(base_dir)
    _hydrate_web_agent_audit_env()

    args = build_parser().parse_args()

    try:
        if getattr(args, "online_env", False):
            _apply_online_moa_args(args, base_dir)
    except ValueError as e:
        print(f"参数错误: {e}", file=sys.stderr)
        return 2

    if not args.cookie:
        print("缺少 Cookie：请传 --cookie 或设置环境变量 MOA_COOKIE", file=sys.stderr)
        return 2

    if args.share_link:
        from .mse_share import create_moa_share_link

        try:
            payload = load_payload(args)
            result = create_moa_share_link(
                payload,
                args.cookie,
                timeout_s=max(int(args.timeout_ms), 1000) / 1000.0,
            )
        except (ValueError, RuntimeError, OSError) as e:
            print(f"分享链接生成失败: {e}", file=sys.stderr)
            return 1
        if args.share_link_json:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            print(result["short_url"])
            print(result["page_url"])
        return 0

    if not args.entry_url:
        print("缺少入口 URL：请传 --entry-url 或设置环境变量 MOA_ENTRY_URL", file=sys.stderr)
        return 2

    _apply_optional_headers(args)
    client = MoaClient(
        args.entry_url,
        args.cookie,
        args.timeout_ms,
        auto_refresh=True,
    )

    try:
        if args.package_gift_batch_base_ids:
            return _exit_with_auto_sync(run_package_gift_batch_add(args, client), args)

        if args.package_gift_send:
            return _exit_with_auto_sync(run_package_gift_send(args, client), args)

        if args.gift_room_combo:
            if not args.payload_file:
                args.payload_file = str(
                    Path(__file__).resolve().parents[1] / "templates" / "礼物-房内连击送礼.json"
                )
            return _exit_with_auto_sync(run_gift_room_combo(args), args)

        if args.follow_mutual:
            return _exit_with_auto_sync(run_mutual_follow(args, client), args)

        if args.id_auth_fix_failure_user_id is not None and args.expr is None:
            return _exit_with_auto_sync(run_id_auth_fix_failure(args, client), args)

        if needs_family_fund_reward_setup(args):
            return _exit_with_auto_sync(run_family_fund_reward_setup(args, client), args)

        if needs_family_detail(args) or needs_family_detail_by_user(args):
            return _exit_with_auto_sync(run_family_detail(args, client), args)

        if needs_family_kick(args):
            if not args.payload_file and not args.payload:
                args.payload_file = str(
                    Path(__file__).resolve().parents[1] / "templates" / "家族-踢出成员.json"
                )
            return _exit_with_auto_sync(run_family_kick_member(args, client), args)

        if needs_room_member_add(args):
            if not args.payload_file and not args.payload:
                args.payload_file = str(
                    Path(__file__).resolve().parents[1] / "templates" / "房间成员-快速添加.json"
                )
            return _exit_with_auto_sync(run_room_member_add(args, client), args)

        if needs_family_pk_query_receive_rank(args):
            return _exit_with_auto_sync(run_family_pk_query_receive_rank(args, client), args)

        if needs_family_pk_member_list(args):
            return _exit_with_auto_sync(run_family_pk_member_list(args, client), args)

        if needs_vip_level_upgrade(args):
            payload = build_vip_level_upgrade_payload(args, client)
        elif needs_family_level_upgrade(args):
            payload = build_family_level_upgrade_payload(args, client)
        elif needs_room_level_upgrade(args):
            payload = build_room_level_upgrade_payload(args, client)
        else:
            payload = load_payload(args)

        _print_request_info(args, payload)
        if args.dump_payload:
            print("最终 payload（不含 cookie）:", file=sys.stderr)
            print(json.dumps(payload, ensure_ascii=False, indent=2), file=sys.stderr)

        assert_agent_family_join_not_backdoor(payload)
        if getattr(args, "payload_file", None):
            os.environ["MOA_CALL_LOG_PAYLOAD_FILE"] = str(args.payload_file)
        resp = client.post(payload)
    except (ValueError, RuntimeError, OSError) as e:
        print(f"执行失败: {e}", file=sys.stderr)
        return 1

    _print_response(args, resp)

    ec, em, _ = extract_ec_em_result(resp)
    if not outer_success(ec):
        print(f"MOA 返回失败: ec={ec}, em={em or 'ec!=0'}", file=sys.stderr)
        return 3

    try:
        inner_ec, inner_em, _ = extract_inner_result(resp)
        if inner_ec not in (0, 200):
            print(f"业务返回失败: ec={inner_ec}, em={inner_em}", file=sys.stderr)
            return 4
    except RuntimeError:
        pass

    try:
        _print_level_summary(args, resp)
    except SystemExit as e:
        return int(e.code)

    return _exit_with_auto_sync(0, args)


if __name__ == "__main__":
    raise SystemExit(main())
