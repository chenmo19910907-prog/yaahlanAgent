# 主包性能自动化 · UI 帧对照（PDPM00 / 1080×2400）

> 来源：用户真机截图 2026-11-13；对齐钉钉 `case优化` 场景 01–30 与 `perf_automation_full.sh`。

## 五底栏（场景 29）

| 底栏 | 界面特征 | 自动化 |
|------|----------|--------|
| **Game** | Casual games 横滑 + **Online players** 竖列表 | 02 在 **Online 区**竖滑；勿滑顶部游戏卡片 |
| **Room** | Partyroom，Explore/Mine，Hot/PK/Family/Game 筛 | 06～11；07/08 切 Tab |
| **Message** | Everyone/Friends/Special + 四大入口 + 会话 | 16～18；16 滑会话区 |
| **Moment** | Discover/Follow + 动态流 | 19～24 |
| **Me** | Profile、签到、Visitors、Wallet 等菜单 | 25～28；26 好友/关注/粉丝 |

底栏 macro：`切换游戏/房间/消息/动态/我的底栏` — **须设备 `device calibrate` 或补档案**（PDPM00 2400 高）。

## Game 帧（你说的「首页」）

- 滑动手势建议：`PERF_SWIPE_Y1≈2000` → `Y2≈900`（避开底栏 ~2280、顶栏游戏区 ~400–650）
- 进出子页：04 用 `游戏帧进入个人资料`、`游戏帧进入活动中心`

## 房间帧（列表，未进房）

- 主列表：房间卡片区竖滑（06）
- Tab：Explore 下 Hot/PK/Family/Game（08）；顶 Explore / Mine（07，Egypt 等效国家 Tab 以现网为准）

## 房间内 + 列表（你补充）

| 截图 | 内容 | 场景 |
|------|------|------|
| 语音房主界面 | 麦位、公屏、礼物条 | 11 浸泡；非列表滑场景 |
| **Current Room** 半屏 | **Online(3) / Nobility / Members** | **12 Online 滑**；**13 Nobility**；**14 Members** |

macro：`房内打开在线用户列表` → `房内在线列表切换NobilityTab` / `切换MembersTab` → `do_swipe_v` → BACK

## 消息 / 动态 / Me

- **Message**：列表项少时滑动不明显，仍执行 16；静置 17
- **Moment**：Discover 流竖滑 19；Following 20
- **Me**：签到卡、Visitors；26 进好友/关注/粉丝列表滑；27 个人资料进出

## 设备 999f1753（PDPM00）

- 已加换算档案 `设备适配/档案/pdpm00.json`（1080×2400，Y×0.975）
- `perf_frame_verify.py --ensure`：**先 BACK/退房回 MainActivity** → macro/tap 五底栏 → 五 Tab 帧须 **MainActivity** 才判 OK（Profile/WebView 不算）
- 试跑脚本会 `unset PERF_ONLY`，避免只跑零散场景时底栏上下文丢失
- 细调仍可用：`python3 adb/adb_execute.py --serial 999f1753 device calibrate`
