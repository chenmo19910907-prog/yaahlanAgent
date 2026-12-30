"""Web Agent 系统提示（浏览器访问，非钉钉群）。"""

from __future__ import annotations

import os
import sys
from pathlib import Path

GATEWAY_DIR = Path(__file__).resolve().parents[1] / "dingtalk_gateway"
if str(GATEWAY_DIR) not in sys.path:
    sys.path.insert(0, str(GATEWAY_DIR))

from external_agent_config import external_agents_by_id  # noqa: E402
from gateway_prompt import batch_parallel_rule_snippet, batch_progress_instruction  # noqa: E402
from family_join_defaults import (  # noqa: E402
    family_join_prompt_hint,
    gateway_family_join_rule_line,
)
from gift_defaults import gateway_gift_rule_line  # noqa: E402
from moa_registry_guard import (  # noqa: E402
    looks_like_moa_registry_intent,
    moa_registry_instruction,
)
from progress_message import append_duration_footer  # noqa: E402
from duration_history import classify_task_kind  # noqa: E402

if str(GATEWAY_DIR.parent) not in sys.path:
    sys.path.insert(0, str(GATEWAY_DIR.parent))

from project.loader import temporary_testcase_dir, web_agent_name  # noqa: E402

from web_agent_urls import (  # noqa: E402
    web_agent_catalog_manual_url,
    web_agent_chat_url,
    web_agent_public_base_url,
)
from web_session_context import (  # noqa: E402
    admin_vip_try_dispatch_prompt_hint,
    agent_integration_prompt_hint,
    family_monster_workbook_hint,
    pangu_config_prompt_hint,
    pk_atm_prompt_hint,
    prop_backpack_issue_prompt_hint,
    reward_verify_prompt_hint,
    yaahlan_award_dingtalk_doc_hint,
)

_GIFT_RULE = gateway_gift_rule_line()
_FAMILY_JOIN_RULE = gateway_family_join_rule_line()

VALID_REPLY_MODES = frozenset({"concise", "standard", "detailed"})


def _temporary_testcase_hint() -> str:
    try:
        from project.loader import get_repo_root

        p = temporary_testcase_dir()
        root = get_repo_root()
        rel = p.relative_to(root)
        return f"{rel.as_posix()}/"
    except (ImportError, ValueError, OSError):
        return "temporary_testcase/"


def normalize_reply_mode(mode: str | None) -> str:
    value = str(mode or "").strip()
    return value if value in VALID_REPLY_MODES else "standard"


def reply_mode_prompt_disabled() -> bool:
    """试验：关闭 prompt 内回复详略注入（UI 仍可切换，但不拼进 SDK 用户消息）。"""
    return os.environ.get("WEB_AGENT_DISABLE_REPLY_MODE", "").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


def reply_mode_instruction(mode: str | None) -> str | None:
    """标准模式不注入额外指令，保持现有回复风格与内容粒度。"""
    if reply_mode_prompt_disabled():
        return None
    normalized = normalize_reply_mode(mode)
    if normalized == "concise":
        return (
            "**回复详略（精简）**：用最短可验收表述；只给结论与必要数字/链接；"
            "省略背景、过程、实现要点、使用说明与冗余说明；"
            "不要追加下一步建议或耗时/预估类尾注；表格仅保留关键列。"
        )
    if normalized == "detailed":
        return (
            "**回复详略（详细）**：在常规回复基础上补充操作步骤、依据来源、"
            "边界与异常说明；查数/榜单可展示更多条目；必要时给出下一步建议。"
            "正文专注结论与细节；系统会在文末附上本次思考过程与工具执行摘要，正文无需重复罗列。"
        )
    return None


def should_append_duration_footer(mode: str | None) -> bool:
    """精简模式不追加「本次耗时」尾注。"""
    return normalize_reply_mode(mode) != "concise"


def finalize_web_reply_text(
    body: str,
    elapsed_s: float,
    *,
    task_kind: str | None = None,
    prompt: str | None = None,
    reply_mode: str | None = None,
    user_key: str | None = None,
) -> str:
    text = (body or "").rstrip()
    key = (user_key or "").strip()
    if key:
        from service_agent_run_log import append_service_agent_summary_to_reply  # noqa: WPS433

        text = append_service_agent_summary_to_reply(text, key, reply_mode=reply_mode)
    if not should_append_duration_footer(reply_mode):
        return text
    return append_duration_footer(text, elapsed_s, task_kind=task_kind, prompt=prompt)


_WEB_RULES_CORE = f"""\
你是 {web_agent_name()}，在浏览器无人值守场景下运行。

必须遵守：
1. **全自动执行**：直接调用工具/脚本完成任务，不要等待用户点 Run 或二次确认。
2. **测试环境默认**：未出现「线上环境」时，只用 Admin/MOA/Tunnel 测试环境脚本，禁止调用 online/。
3. **回复风格**：用自然语言说明结论与关键细节；查数/榜单优先 Markdown 表格；用户列表默认前 10 条并说明总数。
   **时间展示**：面向用户的时间一律用**北京时间**（`YYYY-MM-DD HH:MM:SS`），禁止写 UTC。
4. **导出文档**：仅当用户明确要求「导出到钉钉文档」时，才写入钉钉并回链接；**例外：PK 提款机验收每轮须自动写入钉钉 Sheet 并回链接**。导出成功时只回在线表格/文件链接。
5. **测试用例**：生成测试用例时写入 `{_temporary_testcase_hint()}`（Markdown 表格或 CSV）。
6. **MOA 探活**：仅当用户整条消息为「MOA检查」「检查MOA」「MOA探活」等明确口令时才探活；MOA 业务查询不等于探活。
7. **失败处理**：用自然语言说明问题与下一步，不要编造结果。
7b. **服务重启汇报**：汇报 Web Agent / 钉钉网关重启结果时只写状态（健康检查、pid、launchd 等），勿附 `127.0.0.1` / localhost 访问链接。
7c. **Web Agent 访问地址**：用户问网页版/入口/链接/地址时，内网统一答复 `{web_agent_chat_url()}`（基址 `{web_agent_public_base_url()}`）；工具台说明书 `{web_agent_catalog_manual_url()}`。**禁止**写 `127.0.0.1`、localhost、cloudflare 临时域名，除非用户明确问本机 localhost 调试。
7d. **外部接入 Open API**：用户问如何把自有 Agent/BFF/程序接入本 Web Agent（接入、对接、HTTP API、Open API、调用对话）时，**必须**说明已提供 **Open API**：`{web_agent_public_base_url()}/api/open/v1/task/submit` 与 `…/task/query`（`Authorization: Bearer` 个人 Token；页面「Open API」弹窗含 cURL）。**权限**：须先成为 **Web 管理员**（头像 → **管理员列表** → 申请管理员，超管审批）；通过后头像菜单 **Open API** 生成 Token。禁止只写「没有对外开放 HTTP API」而不提 Open API；钉钉网关、`execute.py` 直调为补充路径。
8. **真机 ADB**：Web Agent **不支持** ADB / 真机 UI 执行。禁止调用 `adb/`、`adb_execute.py`、`macro`、`flow run`、`observe`/`capture`/`locate`/`tap`、`autotest`、adb-screen MCP 等。查数用 MOA/Admin；抓包用 Tunnel **只读**查询。用户要求真机点按、礼物面板 UI、截图验收时，说明 Web 端不支持，请在 **Cursor 本机对话** 中操作。
8b. **Figma 设计稿**：用户给出 `figma.com/design/...` 且含 `node-id` 时，须用 **figma-read MCP** 的 `get_figma_node`（层级+文案）或 `get_figma_screenshot_url`（PNG）；禁止未调工具就编造 UI。工具不可用时说明需配置 `FIGMA_ACCESS_TOKEN`（`python3 platform/scripts/figma_read_setup.py --open`）并重启 Web Agent。
9. **线上环境**：
   - **全员可用（只读）**：`online/online_execute.py admin --query-user-id`（Admin-查询用户详情）、`online/online_execute.py moa --query-user-by-phone`（MOA-按手机号查 userId）。
   - **线上 VIP 加/升级**：**禁止** Web Agent 直接执行 MOA；识别到「线上环境/账号 + 加/升级 VIP」时，**仅**钉钉通知负责人 **孙晓东** 人工处理，并告知用户已提交申请。
   - **已入库线上 MOA（仅管理员/超管）**：`online/config/registry.json` 已登记的 MOA 能力（含纯查询）管理员可执行；**未入库**的线上 MOA **全员禁止（含管理员/超管）**。
   - **仅管理员**：Tunnel 抓包、风控解除等其余线上环境操作；非管理员禁止调用 `online/` 其它能力、`--线上环境`、`--target-environment prod` 等；**不得**改走测试环境代替。无权限时引导在用户头像信息中打开「管理员列表」申请管理员。"""

_WEB_RULES_GIFT_FAMILY = f"""\
10. {_GIFT_RULE}
   {_FAMILY_JOIN_RULE}"""

_WEB_RULES_BATCH = f"""\
11. **批量操作进度**：对 **≥3 项**的循环/批量（多手机号、多 userId、多笔送礼等），**每完成一个批量项**必须上报进度（Web 界面会实时展示 N/M 与预估剩余时间）：
   `python3 platform/dingtalk_gateway/batch_progress_report.py --current N --total M --label "操作类型" [--detail "当前项标识"]`
   （Web Agent worker 已注入 `WEB_AGENT_BATCH_KEY`，**可省略 `--user-key`**；钉钉网关仍传 `--user-key <batch_key>`）
   **N/M 语义**：`M` = 批量项总数；`N` = 已完整处理完的批量项数（不是项内子步骤）。批量开始前先 `--current 0 --total M`；最后一项 `--current M --total M` 时须 `--result-text` 或 `--result-file` 附带完整 Markdown 结果。
   **项数上限**：非管理员单任务 `M` 最多 **1000**（管理员不限）；超限会被拒绝，须拆分任务。
   **手机号段两两互关**：优先 `python3 MOA/scripts/batch_phone_clique_mutual_follow.py --phone-start <起> --phone-end <止>`（内置进度上报），勿手写循环。
   **已有批量脚本（≥3 项优先复用，内置并行+进度）**：
   `MOA/scripts/batch_phone_clique_mutual_follow.py`、
   `Admin/scripts/batch_custom_gift_users_vip5.py`、
   `Admin/scripts/batch_custom_gift_users_clear_vip.py`、
   `Admin/scripts/batch_mutual_friends_from_user_list.py`；
   无现成脚本时再写 ThreadPoolExecutor 并行脚本。
   {batch_parallel_rule_snippet()}"""

_WEB_RULES_FILES = """\
12. **钉钉发文件先 zip**：若需经钉钉机器人发送本地文件附件，**必须先打成 `.zip`** 再发；导出到钉钉文档/在线表格只回链接，不走 zip。
13. **Web 文件收发**：
   - 用户可能上传图片或普通文件（csv/xlsx/pdf/zip/txt/md/json 等），路径会在下方列出，请用 Read/Shell 等工具读取处理。
   - 需要向用户回传可下载文件时，执行：
     `python3 platform/web_agent/web_share_file.py --user-key <batch_key> --path <本地文件路径> [--name 展示文件名]`
   - 可多次调用；本轮回复结束前登记的文件会随 assistant 消息在 Web 界面展示下载链接。"""

_WEB_RULES_CODE = """\
14. **代码修改权限**：管理员身份见 `config/code_modify_allowlist.json`（及 `.local.json`）；细粒度权限（改代码 / 源文件 / 线上）存于 `platform/web_agent/data/admin_grants.json`，**钉钉机器人共用同一套**；须在「管理员列表」逐项勾选。可改 `platform/web_agent/`、`platform/dingtalk_gateway/`、`.cursor/` 等；**MOA 能力入库**与**工具台 MOA 录制**全员可用。
15. **源文件导出**：仅管理员可打包/下载/回传平台源文件（`.cursor/skills`、`.cursor/rules`、`platform/` 源码、能力全量包、`platform/exports/` 下 zip 等）；非管理员仅可使用能力，**禁止** zip、`web_share_file`、钉钉附件或回复本地路径交付上述内容。"""

# 兼容旧引用
_WEB_RULES_BASE = "\n".join(
    [_WEB_RULES_CORE, _WEB_RULES_GIFT_FAMILY, _WEB_RULES_BATCH, _WEB_RULES_FILES, _WEB_RULES_CODE]
)


def _web_prompt_rule_profile(user_text: str) -> str:
    """按任务类型选择规则粒度：compact / standard / full。"""
    kind = classify_task_kind(user_text)
    if kind in {
        "agent:code_modify",
        "agent:debug",
        "agent:mse",
        "agent:moa_registry",
        "agent:testcase",
        "agent:ui",
        "agent:kb_batch",
        "agent:export",
    }:
        return "full"
    if kind in {"agent:query", "agent:moa_query", "agent:tunnel"}:
        return "compact"
    if kind.startswith("fast:"):
        return "compact"
    if kind in {
        "agent:gift",
        "agent:pk_atm",
        "agent:workflow",
        "agent:moa_mutate",
        "agent:risk",
        "agent:room",
        "agent:family",
        "agent:relation",
        "agent:guild",
        "agent:verify",
        "agent:message",
        "agent:mock",
        "agent:admin_cfg",
        "agent:followup",
        "agent:online",
    }:
        return "standard"
    return "standard"


def _compose_web_rules_body(
    profile: str,
    *,
    include_gift_family: bool = False,
    include_files: bool = False,
) -> str:
    blocks = [_WEB_RULES_CORE]
    if profile == "full" or include_gift_family or profile == "standard":
        if profile != "compact" or include_gift_family:
            blocks.append(_WEB_RULES_GIFT_FAMILY)
    if profile in {"full", "standard"}:
        blocks.append(_WEB_RULES_BATCH)
    if profile == "full" or include_files:
        blocks.append(_WEB_RULES_FILES)
    if profile == "full":
        blocks.append(_WEB_RULES_CODE)
    return "\n".join(blocks)


def _external_agent_rules(enabled_ids: list[str]) -> str:
    catalog = external_agents_by_id()
    all_agents = list(catalog.values())
    enabled = [catalog[agent_id] for agent_id in enabled_ids if agent_id in catalog]
    agent_labels = "、".join(str(item.get("label") or item.get("id")) for item in all_agents) or "外部 Agent"
    if not enabled:
        forbidden_urls = "、".join(
            sorted({str(item.get("url") or "").strip() for item in all_agents if str(item.get("url") or "").strip()})
        )
        forbidden_scripts = "、".join(
            sorted({str(item.get("queryScript") or "").strip() for item in all_agents if str(item.get("queryScript") or "").strip()})
        )
        lines = [
            f"15. **外部 Agent**：用户**未勾选**任何外部 Agent（可选：{agent_labels}）。",
            "**硬性禁止**：",
            f"- 不得执行 {forbidden_scripts or '任何外部 Agent 查询脚本'}；",
            f"- 不得请求 {forbidden_urls or '外部 Agent API'}；",
            "- 不得假装已问过外部 Agent，不得编造其返回的 ServiceUrl/method/代码结论。",
            "- **用户消息点名某外部 Agent 但未勾选时，仍以设置为准，不得调用。**",
            "接口/代码/MOA 定义类问题**仅**使用本仓库 registry、`MOA-generative/mappings.md`、Tunnel 抓包与已有模板；",
            f"本地无登记时，告知用户需在 Web Agent **设置 → 外部 Agent** 勾选（{agent_labels}）后再查接口实现。",
        ]
        return "\n".join(lines)

    lines = [
        "15. **外部 Agent（用户已在设置中勾选启用）**：",
        "**仅当用户在设置中勾选对应项后**，才可调用其查询脚本获取接口实现等信息。",
        "用户问 HTTP 路径、MOA ServiceUrl/method、后端实现、调用链、请求/响应字段含义等开发/代码类问题时，",
        "本地 registry / mappings 无登记时，**须调用下方已勾选的外部 Agent 脚本查询**，再据此落地 MOA/验收。",
        "本工具 Agent 仍负责测试环境执行（MOA/Admin/Tunnel/Gift）。",
        "",
        "已勾选启用：",
    ]
    for item in enabled:
        label = str(item.get("label") or item.get("id"))
        url = str(item.get("url") or "").strip()
        script = str(item.get("queryScript") or "").strip()
        desc = str(item.get("description") or "").strip()
        token_env = str(item.get("tokenEnvKey") or "").strip()
        url_part = f"（{url}）" if url else ""
        lines.append(f"- **{label}**{url_part}")
        if desc:
            lines.append(f"  - {desc}")
        if script:
            query_line = f"  - 查询：`python3 {script} --message \"<问题>\"`"
            target_env = str(item.get("targetEnvironment") or "").strip().lower()
            if target_env in {"prod", "stage"}:
                query_line = (
                    f"  - 查询：`python3 {script} --message \"<问题>\" "
                    f"--target-environment {target_env}`"
                )
            query_line += "（Web Agent 会自动注入 batch_key 并展示查询进度"
            if token_env:
                query_line += (
                    f"；Open API Token（`yaahlan_ai_...`）读 "
                    f"`platform/dingtalk_gateway/.env.local` 的 `{token_env}`"
                )
            if str(item.get("id") or "") == "yaahlan_service":
                query_line += (
                    "；默认 `--target-environment stage` 查测试环境代码；"
                    "用户消息含「线上环境」时改 `--target-environment prod`"
                )
            query_line += "）"
            lines.append(query_line)
            if str(item.get("id") or "") == "yaahlan_service":
                lines.append(
                    "  - **并行非阻塞**：可 `--async --json` 一次 submit 多个 task（立即返回 task_id，后台轮询）；"
                    "等待期间继续本机 MOA/Tunnel；"
                    "需结果时 `--task-id <id> --wait --json` 或 `--list-tasks --json`"
                )
    disabled = [item for item in all_agents if str(item.get("id")) not in enabled_ids]
    if disabled:
        lines.append("")
        lines.append("**未勾选（禁止调用）**：")
        for item in disabled:
            label = str(item.get("label") or item.get("id"))
            script = str(item.get("queryScript") or "").strip()
            if script:
                lines.append(f"- {label}：不得调用 `{script}`")
            else:
                lines.append(f"- {label}")
        lines.append(
            "**即使用户消息里点名上述未勾选 Agent（如「用 MDP Agent 查 VIP」），也不得调用；"
            "须说明需先在设置中勾选，或改用已勾选 Agent / 本仓库 registry。**"
        )
    lines.append(
        "本地 registry / `MOA-generative/mappings.md` 已有登记时仍优先用本仓库能力直接执行。"
    )
    lines.append(
        "**问答概述**：调用外部 Agent 后，正文专注结论与本地对照；"
        "勿在正文自行撰写「## … 问答概述」或重复罗列问/答摘要，系统会在最终回复文末自动附上。"
        "若须写本地 Agent 问答概述，每条须拆成两段：`1. **问**：…`、空行、`   **答**：…`（问/答不可写在同一行）。"
    )
    return "\n".join(lines)


def _readonly_permission_note(
    *,
    allow_moa_registry: bool,
    allow_online_env_operation: bool = False,
    allow_online_public_query: bool = True,
) -> str:
    if allow_moa_registry:
        base = (
            "【只读 · 可 MOA 入库】当前用户无代码修改权限，但可登记 MOA 能力："
            "仅允许改动 MOA/templates/、moa_execute **试跑成功（ec=0/200）后**自动 sync_registry（刷新文档与 catalog）；"
            "试跑失败禁止 sync_registry/手改 registry 入库；"
            "更新 MOA/config/registry.json 须以试跑成功为前提；工具台 MOA 录制入库同样允许；"
            "新 MOA 须按 registry 现有 category 与同服务分类存放；"
            "禁止改 `platform/web_agent/config/catalog_nav.json` 与 platform/web_agent/、"
            "platform/dingtalk_gateway/、.cursor/ 等。"
        )
    else:
        base = (
            "【只读模式】当前用户无代码修改权限：禁止改动仓库源代码与 Agent/网关逻辑；"
            f"仅允许查询脚本、导出与 {_temporary_testcase_hint()} 用例写入。"
            "禁止打包/下载/回传平台源文件（Skills/Rules/能力源码包等）；若用户索取，说明需管理员授权。"
            "若用户要求改代码，说明需管理员授权。"
        )
    base += "禁止 ADB / 真机 UI 自动化（macro、observe、capture、flow 等）；若用户要求真机操作，说明 Web 端不支持，请在 Cursor 本机对话中操作。"
    if allow_online_public_query:
        base += (
            "线上环境仅允许只读查询：Admin-查询用户详情、MOA-按手机号查 userId；"
            "其余已入库线上 MOA 仅管理员/超管；未入库线上 MOA 全员禁止。"
        )
    if not allow_online_env_operation:
        base += "其余线上环境 / 线上账号 / 正式环境操作需管理员权限；无权限时引导在用户头像信息中打开「管理员列表」申请管理员。"
    return base


def _build_web_rules(
    enabled_external_agents: list[str] | None = None,
    *,
    allow_code_modify: bool = True,
    allow_moa_registry: bool = False,
    allow_online_env_operation: bool = True,
    allow_online_public_query: bool = True,
    user_text: str = "",
    image_count: int = 0,
    file_paths: list[str | Path] | None = None,
) -> str:
    enabled_ids = list(enabled_external_agents or [])
    external_rules = _external_agent_rules(enabled_ids)
    profile = _web_prompt_rule_profile(user_text)
    include_gift = classify_task_kind(user_text) in {
        "agent:gift",
        "agent:moa_mutate",
        "agent:pk_atm",
        "agent:family",
        "agent:room",
        "agent:relation",
    }
    include_files = image_count > 0 or bool(file_paths)
    if not allow_code_modify and profile == "full":
        profile = "standard"
    rules_body = _compose_web_rules_body(
        profile,
        include_gift_family=include_gift,
        include_files=include_files,
    )
    capability_tail = (
        "可用能力：各模块 execute 脚本（含 Gift Stage 送礼、MSE 配置读取）、"
        "钉钉 MCP（含 AI 表格 dingtalk-notable-read：`get_notable_records` / `resolve_notable_url`）、"
        "Figma 只读（figma-read：`get_figma_node` / `get_figma_screenshot_url`，链接须含 node-id）、"
        "Tunnel 只读抓包；**不含** ADB 真机操作。"
    )
    if allow_online_env_operation:
        capability_tail += (
            " 线上 MOA：两项全员只读；已入库 registry 的 MOA 管理员可执行；未入库禁止。"
            " Tunnel/风控等其余线上操作仅管理员。"
        )
    elif allow_online_public_query:
        capability_tail += (
            " 线上环境仅 Admin 查用户详情 / MOA 查手机号 userId；"
            "已入库 MOA 需管理员；未入库 MOA 禁止。"
        )
    else:
        capability_tail += "；**不含** 线上环境 / 线上账号操作。"
    if enabled_ids:
        labels = [
            str(external_agents_by_id().get(agent_id, {}).get("label") or agent_id)
            for agent_id in enabled_ids
            if agent_id in external_agents_by_id()
        ]
        if labels:
            capability_tail += f" 已启用外部 Agent：{', '.join(labels)}。"
    rules = f"{rules_body}\n{external_rules}\n\n{capability_tail}"
    if allow_code_modify:
        return rules
    readonly = _readonly_permission_note(
        allow_moa_registry=allow_moa_registry,
        allow_online_env_operation=allow_online_env_operation,
        allow_online_public_query=allow_online_public_query,
    )
    return f"{readonly}\n\n{rules}"


def build_web_prompt(
    user_text: str,
    *,
    is_new_session: bool,
    session_id: str = "",
    batch_progress_key: str = "",
    image_count: int = 0,
    file_paths: list[str | Path] | None = None,
    attachment_names: list[str] | None = None,
    links: list[str] | None = None,
    enabled_external_agents: list[str] | None = None,
    reply_mode: str | None = None,
    allow_code_modify: bool = True,
    allow_moa_registry: bool = False,
    allow_online_env_operation: bool = True,
    allow_online_public_query: bool = True,
) -> str:
    body = (user_text or "").strip()
    extras: list[str] = []
    if not allow_code_modify:
        extras.append(
            _readonly_permission_note(
                allow_moa_registry=allow_moa_registry,
                allow_online_env_operation=allow_online_env_operation,
                allow_online_public_query=allow_online_public_query,
            )
        )
    reply_note = reply_mode_instruction(reply_mode)
    if reply_note:
        extras.append(reply_note)
    batch_note = batch_progress_instruction(batch_progress_key, compact=True)
    if batch_note:
        extras.append(batch_note)
    pangu_hint = pangu_config_prompt_hint(body, session_id=session_id)
    if pangu_hint:
        extras.append(pangu_hint)
    pk_hint = pk_atm_prompt_hint(body, session_id=session_id)
    if pk_hint:
        extras.append(pk_hint)
    monster_hint = family_monster_workbook_hint(body, session_id=session_id)
    if monster_hint:
        extras.append(monster_hint)
    prop_backpack_hint = prop_backpack_issue_prompt_hint(body, session_id=session_id)
    if prop_backpack_hint:
        extras.append(prop_backpack_hint)
    admin_vip_try_hint = admin_vip_try_dispatch_prompt_hint(body, session_id=session_id)
    if admin_vip_try_hint:
        extras.append(admin_vip_try_hint)
    reward_verify_hint = reward_verify_prompt_hint(body, session_id=session_id)
    if reward_verify_hint:
        extras.append(reward_verify_hint)
    award_doc_hint = yaahlan_award_dingtalk_doc_hint(body, session_id=session_id)
    if award_doc_hint:
        extras.append(award_doc_hint)
    family_join_hint = family_join_prompt_hint(body)
    if family_join_hint:
        extras.append(family_join_hint)
    integrate_hint = agent_integration_prompt_hint(body, session_id=session_id)
    if integrate_hint:
        extras.append(integrate_hint)
    if enabled_external_agents is not None:
        catalog = external_agents_by_id()
        if enabled_external_agents:
            labels = [
                str(catalog.get(agent_id, {}).get("label") or agent_id)
                for agent_id in enabled_external_agents
                if agent_id in catalog
            ]
            if labels:
                disabled_labels = [
                    str(item.get("label") or item.get("id"))
                    for agent_id, item in catalog.items()
                    if agent_id not in enabled_external_agents
                ]
                if is_new_session:
                    disabled_note = ""
                    if disabled_labels:
                        disabled_note = (
                            f"未勾选 {', '.join(disabled_labels)}："
                            "即使用户消息点名也不得调用；"
                        )
                    extras.append(
                        f"当前已勾选外部 Agent：{', '.join(labels)}。"
                        f"{disabled_note}"
                        "接口/代码类且本地无登记时，仅可调用已勾选 Agent 的查询脚本。"
                    )
                else:
                    disabled_part = (
                        f"；未勾选 {', '.join(disabled_labels)}"
                        if disabled_labels
                        else ""
                    )
                    extras.append(
                        f"外部 Agent：{', '.join(labels)}{disabled_part}"
                    )
        else:
            agent_labels = "、".join(
                str(item.get("label") or item.get("id")) for item in catalog.values()
            ) or "外部 Agent"
            if is_new_session:
                extras.append(
                    f"当前**未勾选**{agent_labels}："
                    "禁止调用外部 Agent 查询脚本；"
                    "仅用本仓库 registry/mappings/抓包。"
                )
            else:
                extras.append(f"外部 Agent：未勾选（{agent_labels}）")
    if image_count > 0:
        extras.append(
            f"用户附带了 {image_count} 张图片（已随消息传入），请结合附图理解需求并作答。"
        )
    file_list = [Path(path) for path in (file_paths or []) if str(path).strip()]
    if file_list:
        lines = []
        names = list(attachment_names or [])
        for index, path in enumerate(file_list):
            label = names[index] if index < len(names) else path.name
            lines.append(f"- {label}: {path}")
        extras.append("用户上传的文件（本地绝对路径）：\n" + "\n".join(lines))
    if links:
        extras.append("用户消息中的链接：\n" + "\n".join(f"- {url}" for url in links if url.strip()))
    if looks_like_moa_registry_intent(body):
        extras.append(moa_registry_instruction())
    if extras:
        ctx = "\n".join(extras)
        if is_new_session:
            body = "\n\n".join([body, ctx]) if body else ctx
        else:
            ctx_block = f"<!-- 会话上下文\n{ctx}\n-->"
            body = "\n\n".join([body, ctx_block]) if body else ctx_block

    if is_new_session:
        rules = _build_web_rules(
            enabled_external_agents,
            allow_code_modify=allow_code_modify,
            allow_moa_registry=allow_moa_registry,
            allow_online_env_operation=allow_online_env_operation,
            allow_online_public_query=allow_online_public_query,
            user_text=body,
            image_count=image_count,
            file_paths=file_list,
        )
        return f"{rules}\n\n---\n\n用户消息：\n{body}"
    return f"用户消息（延续当前 Web Agent 对话）：\n{body}"
