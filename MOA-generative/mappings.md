# HTTP ↔ MOA 已验证对照

> 仅记录在测试环境（alpha / stage）用质量平台 httpproxy **实测通过**的映射。新接口验证后请按表追加一行。

| 日期 | HTTP 路径 | MOA `url` | `method` | 备注 |
|------|-----------|-----------|----------|------|
| 2026-12-04 | `/yaahlan/room/behave/kickOutOfRoomUsers` | `/service/room/external/room-behave-stage` | `kickOutOfRoomUsers` | kick out 踢出禁入名单列表；body：`userId`、`roomId`、`offset`；Tunnel `100465989`（13311111111）`_id=jlpYQKIBpk1mjMPPgEhz` roomId=38826842；MOA `房间-踢出名单列表.json` 实测 ec=200 |
| 2026-12-04 | `/yaahlan/room/behave/removeKickOutOfRoomUser` | `/service/room/external/room-behave-stage` | `removeKickOutOfRoomUser` | 从 kick out 名单移除；body：`userId`、`roomId`、`remoteUserId`；App 抓包 `_id=zFpZQKIBpk1mjMPPg5Qm`；**2026-12-04 预上线 MOA/App 均为 Method not found**，模板 `房间-移除踢出名单.json` 待后端发布后试跑入库 |
| 2026-12-04 | `/yaahlan/room/blacklist/removeUserFromBlacklist` | `/service/room/external/room-blacklist-stage` | `removeUserFromBlacklist` | **房间拉黑黑名单**（非 kick out）；body：`userId`、`roomId`、`remoteUserId`；列表 `getBlackUsers` Tunnel `_id=VWRSQKIB0MxPP6PXODyA`；MOA `房间-移除黑名单.json` |
| 2026-07-14 | `/yaahlan/sign/signIn` | `/service/yaahlan-trick/external/app-task` | `signIn` | `signin` 会 Method not found；须 header+params 双写 |
| 2026-07-14 | `/yaahlan/feed-interact/likeContent` | `/service/feed/external/feed-interact-stage` | `likeContent` | body 含 `action=LIKE_FEED`、`contentId`；列表页会换帖，赞的是当时抓包里的那批评 |
| 2026-07-15 | `/yaahlan/user/intimate/acceptIntimateInvitation` | `/service/yaahlan/user/intimate-api` | `acceptIntimateInvitation` | body：`userId`（接受方）、`intimateId`（小-大）、`relationshipType`（2=挚友）；已同意再调常见业务失败/Network error，可先 `intimateDismiss` |
| 2026-07-15 | `/yaahlan/user/intimate/intimateDismiss` | `/service/yaahlan/user/intimate-api` | `intimateDismiss` | 解除亲密关系；同 ServiceUrl |
| 2026-07-15 | `/yaahlan/user/intimate/intimateInvitationInfo` | `/service/yaahlan/user/intimate-api` | `intimateInvitationInfo` | 查申请状态 |
| 2026-07-15 | `/yaahlan/user/intimate/intimateHomePage` | `/service/yaahlan/user/intimate-api` | `intimateHomePage` | CP/挚友空间主页；body 需 `userId`、`intimateId`、`relationshipType`；返回 `cpMedalTab.list`（CP 勋章：medalName/num/obtainTime/imageUrl/dynamicImageUrl）、`intimateInfo` 等；无关系 ec=404；MOA 实测 `100486375`（13311111112） |
| 2026-10-30 | `/yaahlan/user/intimate/applyChangeBuddyTypeInvitation` | `/service/yaahlan/user/intimate-api` | `applyChangeBuddyTypeInvitation` | 变更挚友空间 buddyType 申请；body：`userId`（发起方）、`intimateId`（小-大）、`relationshipType`（2）、`buddyType`（friend/bestie/brother/sister/soulmate）；Tunnel `100465989`（13311111111）`_id=aMKDi6EBpk1mjMPPwgUA` |
| 2026-10-30 | `/yaahlan/user/intimate/acceptChangeBuddyTypeInvitation` | `/service/yaahlan/user/intimate-api` | `acceptChangeBuddyTypeInvitation` | 同意 buddyType 变更；body：`userId`（接受方）、`intimateId`、`relationshipType`、`buddyType`（**须与 pending 申请一致**）；Tunnel 13311111112 同意 soulmate；MOA 实测 ec=200 |
| 2026-10-30 | `/yaahlan/user/intimate/changBuddyTypePreviewPage` | `/service/yaahlan/user/intimate-api` | `changBuddyTypePreviewPage` | 变更类型预览页；返回 `buddyTypeList` 与当前 `buddyType`；Tunnel `100465989` |
| 2026-11-19 | `/yaahlan/room/apply/applySeat` | `/service/room/external/room-seat-stage` | `applySeat` | body：`userId`、`roomId`、`seatId`；空麦上麦；已在麦同接口换麦（`fromSeatId`→目标位，`type=1`/`result=3`）；Tunnel 上麦 `_id=P3Ef86EBR2LVRzbv-fPM`、换麦 `_id=A-Yi86EBpk1mjMPPwFAH`；MOA `房间-上麦.json`/`房间-换麦.json` 实测 ec=200 |
| 2026-11-19 | `/yaahlan/room/seat/exit/leaveSeat` | `/service/room/external/room-seat-stage` | `leaveSeat` | body：`userId`、`roomId`；须在麦；Tunnel `100465989` `_id=xuUe86EBpk1mjMPPlo9C`；MOA 模板 `房间-下麦.json` 实测 ec=200 |
| 2026-11-19 | `/yaahlan/room/kick/kickOutOfRoom` | `/service/room/external/room-behave-stage` | `kickOutOfRoom` | body：`userId`（房主）、`roomId`、`remoteUserId`、`kickDurationHours`；踢人（非管理员）；Tunnel `100465989` `_id=O4Uy86EBR2LVRzbvNLQU`；MOA `房间-踢出用户.json` 实测 ec=200 |
| 2026-11-19 | `/yaahlan/room/enter2/setCloseStatus` | `/service/room/external/room-behave-stage` | `setCloseStatus` | body：`userId`（房主）、`roomId`、`status`（1 关闭/0 开启）；Tunnel `100465989` `_id=mOs786EBpk1mjMPP9qZ_` status=1；MOA `房间-设置关闭状态.json` 实测 ec=200 |
| 2026-11-19 | `/yaahlan/room/leave/leaveRoom` | `/service/room/external/room-behave-stage` | `leaveRoom` | body：`userId`、`roomId`；须在房内；Tunnel `100465989` `_id=OIk_86EB0MxPP6PXM2ta`；MOA `房间-退出房间.json` 实测 ec=200 data.flag=1 |
| 2026-11-19 | `/yaahlan/room/myself/getUserCreateRoom` | `/service/room/external/room-profile-stage` | `getUserCreateRoom` | body：`userId`；App 建房入口；返回 `roomId`；Tunnel `100465989` `_id=BI5B86EB0MxPP6PXYX3C` inRoomUserCount=0；MOA `房间-创建房间.json` 实测 ec=200 |
| 2026-07-15 | `/yaahlan/room/member/apply` | `/service/room/external/room-member-stage` | `apply` | body：`userId`（申请人）、`roomId`；Tunnel 未录到 apply 包，body 由 agree 抓包推断，MOA 实测 ec=200 |
| 2026-07-15 | `/yaahlan/room/member/agree` | `/service/room/external/room-member-stage` | `agree` | body：`userId`（房主）、`roomId`、`remoteId`（申请人）；已加入再调 ec=20210111 |
| 2026-08-03 | `/yaahlan/room/acrossRoomPk/applyAcrossRoomPk` | `/service/room/external/room-pk-api` | `applyAcrossRoomPk` | body：`userId`、`roomId`（发起方）、`acrossPkType`（1=随机匹配 / 2=指定邀请）、`pkMinute`（5/10/30）、`hostSeat`（0=无主持人位）；**随机匹配**：`acrossRoomId` 为空，`acrossPkType=1`，Tunnel `100079102` `_id=VmdPzJ8BR2LVRzbvVZwa`（2026-08-04 18:26）；**指定邀请**：`acrossRoomId` 为目标房间，`acrossPkType=2`，Tunnel `_id=ZPxoxp8Bpk1mjMPPZg6N`；MOA 实测 ec=200 |
| 2026-08-03 | `/yaahlan/room/acrossRoomPk/acceptAcrossRoomPkInvite` | `/service/room/external/room-pk-api` | `acceptAcrossRoomPkInvite` | body：`userId`、`roomId`（被邀请方）、`acrossRoomId`（发起方）、`inviteId`；Tunnel `100006869` `_id=_QBtxp8Bpk1mjMPPugzU`；MOA 代理调通；重放需有效 inviteId |
| 2026-08-03 | `/yaahlan/room/acrossRoomPk/closeAcrossRoomPk` | `/service/room/external/room-pk-api` | `closeAcrossRoomPk` | body：`userId`、`roomId`、`acrossRoomId`（对方房间）、`acrossRoomPkId`（当前 PK 场次）；Tunnel `100079102` `_id=jANzxp8Bpk1mjMPPm_ig`；MOA 实测 ec=200 |
| 2026-08-04 | `/yaahlan/room/acrossRoomPk/getAcrossRoomPkInfo` | `/service/room/external/room-pk-api` | `getAcrossRoomPkInfo` | body：`userId`、`roomId`、可选 `acrossRoomPkId`；返回 `stage`/`currentRoomInfo`/`acrossRoomInfo`/`roomRankValue`/`acrossRoomRankValue`/`roomRankList`；PK 提款机 workflow 用于 PK 结束前赛况/对战验收 |
| 2026-08-07 | `/yaahlan/room/pk/getPkAtmMatchRewardDetail` | `/service/room/external/room-pk-api` | `getPkAtmMatchRewardDetail` | body：`userId`/`uid`、`roomId`、`pkId`；返回 `roomTotalDiamond`、`myInfo`（`myPkValue`/`myRewardDiamond`/`firstWinExtraDiamond`）、`memberList[]`；PK 结束返钻弹窗；Tunnel `100465989` `_id=0O86258B0MxPP6PX1qHt`（2026-08-07）；MOA 实测 ec=200 |
| 2026-08-07 | `/yaahlan/room/pk/getAcrossPkRewardRankV2` | `/service/room/external/room-pk-api` | `getAcrossPkRewardRankV2` | body：`userId`/`uid`、`cycle`（`1`=本周 / `2`=上周）、`area`；返回 `data.totalReward`（本周已被提走奖金）、`data.list[]`（`rank`/`userId`/`rewardValue` 提款排行榜）、`data.currentUser`（吸底本周已提款）；H5 `pkNew.html` Ranking tab；MOA 模板 `PK提款机-提款排名.json`；MOA 实测 `107427060`（13311111111）ec=200 |
| 2026-08-07 | `/yaahlan/room/acrossRoomPk/getPkAtmActivityPageConfig` | `/service/room/external/room-pk-api` | `getPkAtmActivityPageConfig` | body：`userId`/`uid`、`roomId`；返回 `weekKey`/`totalReward`（奖池上限）/`usedReward`（已提走）；H5 活动页配置；MOA 实测 `100079102` ec=200 |
| 2026-09-01 | `/yaahlan/room/pk/openPkMode` | `/service/room/external/room-pk-api` | `openPkMode` | body：`userId`（房主/管理员）、`roomId`、`mode=3`（乱斗）、`seatCount`（8/10/12/15/20）、`minute`（10/30/60）；Tunnel `100486375` `_id=IA3IW6ABR2LVRzbvplns`（2026-09-01 15:04）；MOA 模板 `乱斗PK-创建.json` 实测 ec=200 |
| 2026-09-01 | `/yaahlan/room/pk/openPkMode` | `/service/room/external/room-pk-api` | `openPkMode` | body：`userId`、`roomId`、`mode=1`（团战）、`seatCount`（8/10/12/14 对应 4v4/5v5/6v6/7v7）、`minute`（5/15/30）；MOA 模板 `团战PK-创建.json` 实测 roomId=36043470 ec=200 |
| 2026-09-01 | `/yaahlan/room/pk/openPkMode` | `/service/room/external/room-pk-api` | `openPkMode` | body：`userId`、`roomId`、`mode=2`（1V1）、`seatCount=2`、`minute`（5/15/30）；MOA 模板 `1V1PK-创建.json` 实测 roomId=36043470 ec=200 |
| 2026-09-01 | `/yaahlan/room/pk/startPk` | `/service/room/external/room-pk-api` | `startPk` | body：`userId`（房主/管理员/主持）、`roomId`；需先 openPkMode 且满足上麦人数；MOA 模板 `房间PK-开始PK.json` 实测 roomId=36043470 ec=200 |
| 2026-09-01 | `/yaahlan/room/pk/closePkMode` | `/service/room/external/room-pk-api` | `closePkMode` | body：`userId`（房主/管理员）、`roomId`；MOA 模板 `房间PK-结束PK.json` 实测 roomId=36043470 ec=200 |
| 2026-07-16 | `/yaahlan/vas/familyPk/getFamilyPkPage` | `/service/vas/activity/family-pk-v2-api` | `getFamilyPkPage` | body：`userId`/`uid`、`date`（tab 日期）、`area`；返回 `pkList`/`current`/`tierList`。旧版 `family-pk` + `home` 仅活动入口摘要，非本页 |
| 2026-07-16 | `/yaahlan/vas/familyPk/getFamilyPkUserList` | `/service/vas/activity/family-pk-v2-api` | `getFamilyPkUserList` | body：`userId`、`familyId`、`date`、`limit`、`offset`；点击贡献 top3 头像弹窗；返回 `memberList`/`userInfo`/`hasNext` |
| 2026-12-03 | `/yaahlan/components/propStore/updatePropWearState` | `/service/mdp-prop/user-prop-api-service-test` | `updatePropWearState` | body：`userId`、`propId`、`wearState`（1 佩戴 / 0 卸下）、`appId`、`lang`；Tunnel `100079102` VIP4-NEW `propId=30002492` `_id=aEMGO6IBR2LVRzbvYeTs`；MOA 模板 `装扮-佩戴道具.json` 实测 ec=200 |
| 2026-07-17 | `/yaahlan/component/giftPanel/getGiftTabListV3` | `/service/yh-components/gift-panel` | `getGiftTabListV3` | MOA Redis 直连 + httpproxy；背包 Tab 读 `package.remain`；无需打开礼物面板 |
| 2026-07-17 | `/yaahlan/component/giftPanel/propPackageList` | `/service/yh-components/gift-panel` | `propPackageList` | 背包道具列表；与 getGiftTabListV3 背包 Tab 礼物不同 |
| 2026-09-07 | `/yaahlan/activity/familyMonsterDetail` | `/service/vas/internal/family-monster` | `getMonsterDetail` | body：`familyId`、`userId`；**当前血量直接读 remainDamage**（勿读 hp、勿用 maxHp-hp 推算；`hp`=已造成伤害）；另有 `level`/`maxHp`；活动页 HTTP 还含奖池等；Tunnel `100292275` familyId=105186 实测 remainDamage=29802 hp=198 maxHp=30000 |
| 2026-09-07 | `/yaahlan/activity/treasureHunter/prizeDraw` | `/service/vas/external/treasure-hunter-stage` | `prizeDraw` | body：`userId`/`uid`、`cardId`（`{wheelId}_{1001..1036}`，如 14_1002=第14轮第2格）；须可用探索次数；Tunnel `100070932` cardId=14_1002 实测足球券50 |
| 2026-07-17 | `/yaahlan/feed-comment/publishComment` | `/service/feed/external/feed-comment-stage` | `publishComment` | body：`userId`/`uid`、`feedId`、`content`、`source`（discover）；返回 `commentId`；100 账号批量评论已验证 |
| 2026-08-19 | `/yaahlan/feed/publishFeed` | `/service/feed/external/feed-stage` | `publishFeed` | body：`userId`、`texts`（JSON 字符串 `[{"text":"...","type":"1"}]`）、`scope`（空=公开 / `FRIEND`=仅好友）、`source`；转发动态加 `originalFeedId`；Tunnel 100366772/100437483 抓包已验证 |
| 2026-07-27 | `/yaahlan/components/wallet/diamondHistory` | `/service/yaahlan/components/wallet-api` | `diamondHistory` | 钱包钻石记录页；Tunnel `100007541` `_id=QuvEop8Bpk1mjMPP3A5W`；`data.list[]` 含 `desc`/`rechargeMethod`/`diamondDiff`/`createTime`/`balance` |
| 2026-09-15 | `/yaahlan/chat/setting/query/relation/sendChannelMessage` | `/service/yaahlan/room/external/room-im-api` | `sendChannelMessage` | body：`userId`、`roomId`、`eventId=816`（文本公屏）、`json.content`、`source=0`；普通聊聊/公屏文本；Tunnel `100465989` `_id=pMZtpKAB0MxPP6PXoRmu` roomId=38826842（2026-09-15）；MOA 实测 ec=200 |
| 2026-11-16 | `/yaahlan/room/manage/deleteRoomMessage` | `/service/room/external/room-manage-stage` | `deleteRoomMessage` | body：`userId`、`roomId`、`messageId`、`messageContent`；删房间公屏/聊聊；Tunnel `100465989` `_id=nGjp46EB0MxPP6PXEq62` roomId=31668628（2026-11-16 18:31:04）；MOA 实测 ec=200 |
| 2026-11-25 | `/yaahlan/room/manage/clearRoomMsg` | `/service/room/external/room-manage-stage` | `clearRoomMsg` | body：`userId`、`roomId`；语音房公屏清屏；Tunnel `100305533` `_id=vLSqEaIBpk1mjMPPWqHh` roomId=83652563（2026-11-25 15:45:06）；MOA 实测 ec=200 data.flag=1 |
| 2026-11-30 | `/yaahlan/v2/custom/uploadCustomAvatarFrame` | —（无 MOA httpproxy） | — | body：`name`=头像框名、`frameText`=铭牌文案、`frameUrl`/`preViewUrl`=H5 合成（含头像框样式+铭牌+特效）；CLI 必传 `frameStyleId`/`nameplateId`；`uploadLevel`；先 Admin 清 HEADER_FRAME；`MOA/scripts/upload_custom_avatar_frame.py` |
| 2026-09-14 | `/yaahlan/userProfile/nameplatePageData` | `/service/voga-mts-user-backdoor` | `execute` | MOA 兜底：`userNameplateService.getNameplateInfoList(userId)`；返回已解锁铭牌（`id`/`unlockTime`/`remainTime`/`wearState`）；CP 宝箱 **1139** |
| 2026-07-27 | `/yaahlan/userProfile/nameplatePageData` | （Tunnel 抓包；gw-api 需 SESSIONID） | — | 铭牌页 HTTP；优先 Tunnel `nameplatePageData`；`data.unlockedNameplates[]`/`lockedNameplates[]` |
| 2026-07-28 | `/yaahlan/trick/cpLoveChest/getCpLoveChestHomepage` | `/service/yaahlan-trick/external/cp-love-chest` | `getCpLoveChestHomepage` | params=`userId`,`cpUserId`；读 `data.currentLoveValue`（15天周期爱意值）；**不是** cp-moa loveValue |
| 2026-07-28 | （MOA 后门） | `/service/yaahlan/user/cp-moa` | `addCpLoveValue` | params=`userId`,`remoteId`,`value`(long)；**CP 总恩爱值 loveValue**；须已有 CP；**不更新**宝箱 currentLoveValue |
| 2026-07-28 | （MOA 后门） | `/service/vas/external/cp-stage` | `addCpFerrisWheelValue` | params=`userId1`,`userId2`,`value`(long)；摩天轮活动期周期榜；**不是**宝箱 currentLoveValue |
| 2026-12-14 | `/yaahlan/activity/singContest/getAllContestants` | `/service/vas/external/sing-contest` | `getAllContestants` | body：`userId`、`stage`（赛段 type）、`lastOffset`、`votedContestants`、`keyword`、`pageSize`；H5 榜单；userId=100465989 打开活动页、当前赛段 sea；MOA 实测 ec=200；`MOA/scripts/sing_contest_list_stage_contestants.py` |
| 2026-12-16 | `/yaahlan/activity/singContest/votePreview` | `/service/vas/external/sing-contest` | `votePreview` | H5 投票弹窗打开/改票数预检；body：`userId`、`targetUserId`（选手）、`stage`、`voteNum`；100465989→100079102 final6to3 voteNum=1 MOA ec=200；`MOA/scripts/sing_contest_popup_vote.py --preview` |
| 2026-12-16 | `/yaahlan/activity/singContest/castVote` | `/service/vas/external/sing-contest` | `castVote` | H5 投票弹窗确认投票；body：`userId`、`remoteUserId`（选手，非 targetUserId）、`stage`、`voteNum`；对齐 100465989 给 100079102 投 1 票 MOA ec=200；模板 `歌唱大赛-投票弹窗投一票.json` |
| 2026-12-16 | `/yaahlan/activity/singContest/votePreview` | `/service/vas/external/sing-contest` | `votePreview` | H5 投票弹窗打开/改票数预检；body：`userId`、`targetUserId`（选手）、`stage`、`voteNum`；100465989→100079102 final6to3 voteNum=1 MOA ec=200；`MOA/scripts/sing_contest_popup_vote.py --preview` |
| 2026-12-16 | `/yaahlan/activity/singContest/castVote` | `/service/vas/external/sing-contest` | `castVote` | H5 投票弹窗确认投票；body：`userId`、`remoteUserId`（选手，非 targetUserId）、`stage`、`voteNum`；对齐 100465989 给 100079102 投 1 票 MOA ec=200；模板 `歌唱大赛-投票弹窗投一票.json` |
| 2026-12-11 | `/yaahlan/activity/singingContest/signupSubmit` | `/service/vas/external/sing-contest` | `signupSubmit` | body：`userId`、`roomId`、`whatsappNumber`、`audios`（JSON 字符串，含 guid/audioFormat/duration）；Tunnel `100079102` roomId=50861924 报名成功抓包；音频 guid=3269FF4C-CC25-133F-D9D1-503D5862C69220261211；MOA `歌唱大赛-报名提交.json` + `--sing-contest-signup-user-id` / `--sing-contest-signup-room-id` |
| 2026-12-11 | `POST /backend/vas/singContest/approveContestant`（yaahlan-admin） | `/service/vas/internal/sing-contest` | `approveContestant` | body：`userId`、`recordId`（待审音频记录）；与后台 CMS 审核通过同源；13311111117 抓包 userId=100414599 recordId=33；须先报名进入待审核；MOA `歌唱大赛-审核通过选手.json` 代理 ec=200 |
| 2026-12-11 | `POST /backend/vas/singContest/listContestants`（yaahlan-admin） | `/service/vas/internal/sing-contest` | `listContestants` | body：`page`、`size`、`untilTime`（毫秒）；分页查询报名选手；抓包 page=1 size=20 untilTime=1796985350418；MOA `歌唱大赛-报名用户列表.json` 代理 ec=200 totalSize=8 |
| 2026-12-17 | `POST /backend/vas/singContest/updateContestant`（yaahlan-admin） | `/service/vas/internal/sing-contest` | `updateContestant` | body：`userId`、`roomId`、`phoneCountry`、`whatsapp`、`diffStageVoteNum`（正加负减）；100082569 抓包 +10；MOA `歌唱大赛-调整选手赛段票数.json` |
| 2026-12-17 | `/yaahlan/activity/singContest/drawLottery` | `/service/vas/external/sing-contest` | `drawLottery` | H5 活动页抽奖一次；body：`userId`、`lang`、`appVersion`、`area`；100465989 实测 ec=200（农场1/3days）；MOA `歌唱大赛-抽奖.json` |

## 待抓包验证（PK 提款机 · 赛况列表 tab）

> 活动页「PK 赛况」列表（最多 50 场进行中跨房 PK）HTTP 路径 **尚未** 在测试环境 MOA 代理实测通过。`pk_atm_test_run.py` 会尝试下列候选；映射确认后移入上表。

| 候选 HTTP（待确认） | 候选 MOA `url` | 候选 `method` | 备注 |
|---------------------|----------------|---------------|------|
| `/yaahlan/vas/.../getPkSituationList`（待抓包） | `/service/vas/activity/across-room-pk-withdraw-v2-api` | `home` / `getPkSituationList` / `getPkStatusList` | 测试环境 MSE 可能报 No address found |
| 同上 | `/service/vas/activity/pk-withdraw-api` | `home` / `getPkSituationList` | 旧版 withdraw 服务候选 |

抓包句式：`抓包13311111113打开PK提款机赛况tab的tunnel，并记录到MOA`

## 待抓包验证（PK 提款机 · 提款排名 tab）

> ~~活动页「提款排名」榜单、吸底「本周已提款💎y」、页头「本周已被提走奖金」HTTP 路径 **尚未** MOA 实测通过。~~ **已验证**（2026-08-07）：`getAcrossPkRewardRankV2` → 见上表。MOA 模板 `MOA/templates/PK提款机-提款排名.json`。

| 候选 HTTP（待确认） | 候选 MOA `url` | 候选 `method` | 备注 |
|---------------------|----------------|---------------|------|
| ~~`/yaahlan/vas/.../getWithdrawRankList`（待抓包）~~ | `/service/room/external/room-pk-api` | **`getAcrossPkRewardRankV2`** | **已验证**；`totalReward` + `list` + `currentUser` |
| 同上 | `/service/vas/activity/across-room-pk-withdraw-v2-api` | `home` / `getWithdrawRankList` / `getWithdrawRank` | MSE 可能未注册（旧候选） |

抓包句式：`抓包13311111111打开PK提款机提款排名tab的tunnel，并记录到MOA`

## 配套 HTTP（非 MOA，仅对照）

| HTTP | 用途 |
|------|------|
| `/yaahlan/sign/signInList` | 签到页/列表 |
| `/yaahlan/feed-list/listUserFeed` | 个人动态列表（取 contentId） |
| `/yaahlan/feed-list/listFollowFeedV2` | 关注流动态列表 |
| `/yaahlan/v2/gift/send`（`ext.intimate_invite_gift=1`） | **发起**亲密申请：用 `Gift/gift_execute.py --intimate-invite`，不走生成式 MOA |
| `/yaahlan/v2/gift/send`（chatroom，sender=receivers=self，`productId`∈`activityConfig.SingContest.giftIds`） | **歌唱大赛投票礼自投**：`Gift/scripts/sing_contest_self_vote_gift.py`（默认 `2005063271`，**1 礼 = 1 票**；100465989 room `38826842` 抓包对齐） |
| `/yaahlan/trick/cpLoveChest/getCpLoveChestHomepage` | 打开 CP 爱意宝箱主页；读 `data.currentLoveValue`（15天周期爱意值；**≠** cp-moa loveValue） |
| `/yaahlan/components/wallet/diamondHistory` | 钱包钻石记录页；读 `data.list[]`（`diamondDiff`/`desc`/`rechargeMethod`/`createTime`） |
| `/yaahlan/userProfile/nameplatePageData` | 铭牌页；读 `unlockedNameplates`/`lockedNameplates` 或 MOA `getNameplateInfoList`；**Tunnel → MOA → 缓存**（`form_nameplate_page.py`） |
| `/yaahlan/user/intimate/intimateHomePage` | 打开 CP 空间页；读 `data.cpMedalTab.list`（CP 勋章列表） |

## 调用链辅助线索

客户端点赞时下游可能还有 `content-platform-yaahlan` 的 `likeContext` / `queryPost`；主入口仍是 `feed-interact-stage` + `likeContent`。单独调 `likeContext` 缺 BusinessLine 会失败，不作为首要生成目标。

亲密关系：`intimate-api` 同服务挂多个 method；发起靠 Gift HTTP，同意/解除/查询走 MOA。

## 结挚友 / 结CP 一键（已入库工作流）

```bash
# 挚友 relationshipType=2，默认 gift 2005007129；accept 须带 buddyType（汇报写「挚友-<具体关系>」）
python3 workflow/workflow_execute.py run intimate-buddy-form \
  --from-user-id <发起方> \
  --to-user-id <接受方> \
  --buddy-type bestie

# CP relationshipType=1，默认 gift 2005004592（Neon Heart，cpGiftList 1500钻）
python3 workflow/workflow_execute.py run intimate-cp-form \
  --from-user-id <发起方> \
  --to-user-id <接受方>
```

## 变更挚友空间好友类型（buddyType）

```bash
# 闭环：发起 + 同意 + intimateHomePage 验收
python3 workflow/workflow_execute.py run intimate-buddy-type-change \
  --from-user-id <发起方> \
  --to-user-id <接受方> \
  --buddy-type soulmate

# 单步 MOA
python3 MOA/moa_execute.py --payload-file MOA/templates/亲密关系-发起变更好友类型.json \
  --intimate-buddy-change-apply-user-id <userId> \
  --intimate-partner-user-id <partnerUserId> \
  --intimate-buddy-type sister
```

脚本等价：`python3 MOA-generative/scripts/form_intimate_pair.py --from-user ... --to-user ... --buddy-type sister [--relationship-type 1|2]`

## 快速添加房间成员（已入库工作流）

```bash
python3 workflow/workflow_execute.py run room-member-quick-add-form \
  --applicant-user-id <申请人userId> \
  --owner-user-id <房主userId> \
  --room-id <roomId>
```

脚本等价：`python3 MOA-generative/scripts/form_room_member_quick_add.py --applicant-user ... --owner-user ... --room-id ...`

单步 MOA（生成式）：

```bash
# 申请
python3 MOA-generative/scripts/run_generative_moa.py \
  --url /service/room/external/room-member-stage \
  --method apply \
  --body-file MOA-generative/templates/example-room-member-apply.body.json \
  --strict 1

# 同意
python3 MOA-generative/scripts/run_generative_moa.py \
  --url /service/room/external/room-member-stage \
  --method agree \
  --body-file MOA-generative/templates/example-room-member-agree.body.json \
  --strict 0
```
