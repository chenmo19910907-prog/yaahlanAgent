root
一、项目定位
spanspan面向海外 spanYaahlanspan 业务的 span自然语言驱动测试与运营 Agentspan：将开发者后台、MOA、Tunnel、MSE、日志、需求文档、用例文档、代码仓库等能力统一登记，由 Agent 理解意图后自动调度脚本完成造数、查数、验收与质量工程任务。

spanspanspanspan

spanspan访问入口span：http://172.18.124.228:18766

spanspan规模（2026-11-30）span：工具台 span432span 条能力 · span35span 个功能模块 · 工作流 span80+span 登记 · 专项 Skill span25span 项。

spanspan使用人数span：span46 人span，涵盖测试、研发、产品、运营等；span月使用量约 1,400+ 次span（2026 年 11 月）。

二、核心功能
1. 批量造数
spanspan通过 MOA / Admin 等后台能力与测试账号池、知识库联动，用自然语言描述目标状态即可完成造数，无需在多平台间手工逐步点选。

spanspan账号资产span：对钱包、背包、VIP/经验及各类等级做一键数值调整；结合 testcase-kb 与工具台登记能力自动选对操作与合理数值。

spanspan内容与关系span：维护房间/家族成员与消息、帖子与评论、私信、群聊等内容数据；构造或清理好友、关注、公会等关系链。

spanspan限制解除span：在权限与规则允许范围内解除风控、VIP 上传、真人认证等限制，便于专项与边界测试。

spanspan信息查询span：快速拉取用户详情、背包礼物、个人装扮、钱包、家族公会、好友关系、房间在房人员等，为造数前后核对与验收提供输入。

2. 操作模拟
spanspanStage spanHTTP 送礼span（房间内 / 私信 / 群组等）

spanspanCP / 挚友span 关系流程

spanspan房间红包、PK 模式、span跨房 PKspan 邀请与匹配

spanspan批量进房、上下麦、送礼（压测场景）

3. 质量工程
spanspanPRD → 测试点 → 用例（落本地或同步钉钉表格）

spanspan用例补点、漏洞排查

spanspan代码 × 用例span 四端交叉审查、多语言词条校验

4. 抓包与扩展
spanspanTunnel span只读span抓包验收；关键场景 spanMockspan 造数

spanspan抓包 → 生成式 MOA → 模板入库span，能力可复制扩散

5. 自动化验收（对标「算薪自动化」的多步链路）
spanspan将「配置 → 造数 → 推算 → 对照 → 落表」固化为可重复脚本与工作流，输出结构化 pass/fail 与钉钉在线表格，减少人工对账。

spanspanpytest 矩阵span：span算薪全量回归span（5 套件，MySQL 断言 + HTML/JSON 报告），覆盖半月结、豁免、进步奖等核心资金链路。

spanspan钉钉数据测试span：span家族 PKspan 六步验收、span3 周年砸金蛋span、spanPK 提款机span 等场景每轮自动新建「测试结果-*」Sheet 落数，便于汇报与复跑。

spanspan快照 diffspan：span发奖前后验收span（钻石/背包/装扮/铭牌等基线对比）、CP 爱意宝箱逐级复测、弹珠礼物多档验钻；支持概况展示与全量导出钉钉表。

spanspan可录制工作流span：基于参数化 inlineCodespanspanworkflow_execute.pyspanspan 录制 MOA/脚本组合，团队可按活动继续扩展，无需从零拼命令。

6. 多维协作
spanspanWeb Agent + 钉钉机器人span 同会话、同历史

spanspan工具台span：搜索、填参、一键填入对话；能力 registry 更新后目录自动同步

spanspanMOA 调用记录、快捷提示语复用，减少重复探索

7. 开放集成
spanspan头像菜单 spanOpen APIspan（inlineCodespanspantask/submitspanspan + inlineCodespanspantask/queryspanspan，Bearer Token）

spanspan可选挂载span外部 Agentspan（如服务端代码问答）

三、效果与收益
效率
spanspan「查用户 / 改配置 / 造 PK·礼物·榜单」收敛为 span一句话 + 自动脚本span；复杂场景 span工作流一次跑通

spanspan全业务线测试支持集中在一套目录，新人按工具台即可上手

质量
spanspan奖励与数值：span基线快照 + diff + 钉钉表导出span，PK/家族/活动有结构化验收产物

spanspan算薪等核心资金链路具备 span可重复 pytest 回归

协作
spanspanWeb 与钉钉 span同一 Agent、同一提示语规范span，降低测试交接与口头传帮带成本

可复用
spanspan单仓 spanskills + workflow + testcase-kb / prd-kbspan，可迁移到其他出海业务团队

安全
spanspan测试 / 线上环境硬隔离span；线上能力 registry span白名单span；钉钉实名登录 + 管理员审批；禁止越权代申后台权限

四、一句话亮点
spanspan将 span400+span 测试运维原子能力产品化为 span可对话、可编排、可对外开放span 的 Yaahlan 专有测试 Agent，显著缩短造数与验收路径，并沉淀为团队共建、持续生长的智能化测试基础设施。

---

## 六、平台用量分类统计（自动汇总）

> 数据来源：`platform/web_agent/data/analytics/events.jsonl`、`moa_call_log.json` · 统计至 **2026-12-01**（北京时间）

### 6.1 对话用量（2026 年 11 月）

| 指标 | 数值 |
|------|------|
| 有效提问（chat_send） | **1475** 次 |
| 去重活跃用户（staffId） | **28** 人 |
| 有会话资产的用户（owner） | **50** 人 |

**按通道（11 月提问）**

| 通道 | 次数 |
|------|------|
| Web | 1200 |
| 钉钉 | 256 |
| Open API | 19 |

### 6.2 近 30 日行为分类

| 行为事件 | 次数 |
|----------|------|
| page_view | 11768 |
| chat_send | 1510 |
| chat_complete | 1144 |
| panel_open | 707 |
| session_scope_change | 337 |
| chat_cancel | 89 |
| catalog_prompt_run | 63 |
| session_create | 51 |

近 30 日埋点合计 **15731** 条（含页面浏览、提问、完成等）。

### 6.3 能力调用分类（MOA 调用日志累计）

| 类型 | 调用次数（含批量 callCount） |
|------|------------------------------|
| MOA 调用 | 47875 |
| Admin 后台 | 30328 |
| 其他脚本 | 163 |
| 送礼/Stage HTTP | 7 |

### 6.4 本月提问 Top 用户（截至统计时刻）

| 用户 | 提问次数 |
|------|----------|
| 陈墨 | 14 |
| 丁亮 | 5 |
| 刘哲 | 3 |
| 胡豫晋 | 3 |
| 曲博 | 3 |
| 杨子恬 | 2 |
| 孙晓东 | 1 |
| 李斌 | 1 |
