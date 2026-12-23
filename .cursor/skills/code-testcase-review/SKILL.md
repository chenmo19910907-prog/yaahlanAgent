---
name: code-testcase-review
description: 从钉钉 AliDocs 读取测试用例表格；先拉 voga-repos 基线，再按用例功能模块自动推断仓库与分支（不读表内覆盖率 C/D），交叉分析 Java/Android/iOS/H5 与用例，O 列标 fail、未覆盖场景末尾补用例。用于「用例覆盖率分析」「代码用例交叉验证」「补充测试用例」「标注fail」「服务端/客户端代码用例比对」。
---

# 代码 × 用例交叉审查工作流

## 完整工作流（五阶段）

| 阶段 | 做什么 | 入口与约束 |
|------|--------|------------|
| **1 拉代码** | 九仓基线 `git pull` 至 `voga-repos/` | `python3 DevCode/voga_pull_execute.py`；**禁止** commit/push |
| **2 读用例 + 定仓** | AliDocs + Sheet；**sheet-info 仅布局**；读 **A–F** 用例；**按 B 列功能模块推断仓与分支**并 checkout/pull | `sheet-info` 或 MCP 读表；**禁止**读覆盖率行 **C/D** 或 E 列「仓库：」定仓 |
| **3 比对比** | 按仓扫描（Java；Android strings/VM；iOS Localizable/VC；yaahlan-fe i18n/页面）→ **代码行为清单** ↔ 用例 | 只读代码 |
| **4 标注** | 与预期不符 → 整理 **O=fail / P=原因**（草案） | **禁止**改 A–D；**默认不写钉钉** |
| **5 补用例** | 未覆盖场景 → 整理待追加 **A–D**（草案） | **禁止**用 A 列末行定位；**默认不写钉钉** |
| **⑥ 写回（须确认）** | 用户明确确认后 → `mark-fail` / `append-cases` → GET 复核 | 未确认 **禁止** 调用写表脚本 |

**形式**：非工具台一键脚本；由 Cursor Agent 按本 Skill 串行执行。前置拉仓能力见 DevCode `pull_voga_repos` / `pull_voga_repo_one`；工具台 **开发代码 → 用例审查** 对应 `code_testcase_review`。

## 触发时机

用户说以下任意一种时启动本流程：
- "读取用例，结合代码补充/验证"
- "用例覆盖率分析"
- "代码不符合用例的标注 fail"
- "拉取代码和用例做比对"
- "补充代码中没有覆盖到的用例"

---

## 第一阶段：拉取开发代码（基线）

```bash
python3 DevCode/voga_pull_execute.py
```

先更新 `DevCode/config/repos.json` 所列九仓至当前跟踪分支 HEAD；具体需求分支在**读完用例并定仓**后再 `checkout`/`pull`（见 §2.7）。

---

## 第二阶段：读取用例并推断仓库/分支

### 🚫 禁止从表内读取仓/分支

- **不得**用覆盖率配置行（B=覆盖率任务代码质量平台）的 **C/D** 列定仓或定分支。
- **不得**用 E 列备注里的「仓库：」「分支：」作为拉代码依据（历史表可能过时）。
- `sheet-info` 仅输出 `case_start_row`、`protected_end_row`、`append_start_row`；`repos` 恒为空，须 Agent 推断。

### 2.1 获取文档信息

向用户确认钉钉文档链接（AliDocs URL），或从上下文中提取 `workbookId`。

URL 格式示例：
```
https://alidocs.dingtalk.com/i/nodes/{workbookId}
```

### 2.2 获取 Access Token

```python
import httpx, asyncio

TOKEN_URL = "http://gaia-hg.momo.com/ding/excel/token"
AEGIS_KEY   = "6e187070-8dfc-4260-94b2-3a87d2408479"
AEGIS_SECRET = "b64afa70-52ce-4c3f-9221-d4bf83ddf265"
WORKID = "110762"
API_BASE = "https://api.dingtalk.com/v1.0/doc"

async def get_token():
    async with httpx.AsyncClient(timeout=15) as c:
        r = await c.get(f"{TOKEN_URL}?aegisKey={AEGIS_KEY}&aegisSecret={AEGIS_SECRET}&workid={WORKID}",
                        headers={"User-Agent": "Mozilla/5.0"})
        d = r.json()
        return d["data"]["token"], d["data"]["operatorId"]
```

### 2.3 列举 Sheet 列表，定位目标 Sheet

```python
sheets_url = f"{API_BASE}/workbooks/{WORKBOOK_ID}/sheets?operatorId={op}"
# 响应中找 name 匹配目标 tab 的 sheetId
```

### 2.4 读取用例数据

```python
# 通常读 A:E 列；E 列为「覆盖率备注/仓库信息」
range_str = "A1:E500"
read_url = f"{API_BASE}/workbooks/{WORKBOOK_ID}/sheets/{SHEET_ID}/ranges/{range_str}?operatorId={op}"
```

**从读取结果中提取：**
- 现有用例列表（编号、功能模块、步骤、预期结果）
- **表头**（常见第 6 行）：`用例编号 / 功能模块 / case步骤描述 / 预期结果`；其下配置行之后为**首条用例行** `case_start_row`
- **B 列功能模块**汇总去重 → 作为 §2.7 推断仓库的关键词来源
- **Web Agent 推荐话术**（一次跑全流程）：
  > 读取用例表 \<URL\> Sheet：\<名\>，结合服务端和前端仓库及代码分析哪些不符合用例并在对应 **O 标 fail、P 写原因** → 末尾补用例；**先输出草案并询问是否写回，确认后再写表**

### 2.5 表布局探测（必先执行）

```bash
python3 DevCode/scripts/code_testcase_review_execute.py sheet-info \
  --url "https://alidocs.dingtalk.com/i/nodes/<workbookId>" \
  --sheet "<Sheet名>"
```

输出含：`case_start_row`、`protected_end_row`、`append_start_row`（`repos` 为空，须 §2.7 推断）。  
**写入禁区**：行 `1 … protected_end_row`（版本信息、表头、覆盖率配置）**不得**写入 A–D。

### 2.6 版本用例表与代码审查列

- 表头 O/P 为**代码×用例审查**列（fail / 原因）；写 **O=fail、P=原因**（仅覆盖 O/P，不动 A–D）
- 大表（数百行）：按**功能模块**分批比对；区分 **新页 / 旧页 / 历史回测** 用例，避免用旧 index 规则误伤新 `yaahlanIndex`

---

### 2.7 按功能推断仓库与分支（读完用例后执行）

仓库清单见 `DevCode/config/repos.json`（9 仓 + 独立 H5）。推断顺序：

1. **归类端**：Sheet 名 / B 列模块（如「客户端」「H5」「服务端」）→ 默认涉及 `voga_android`+`voga_ios`(+`voga_ios_modules`)、`yaahlan-fe` 或独立 H5、`voga-mts-*` 服务端。
2. **关键词**：从 B/C/D 用例文案提取英文类名、配置 key、活动名（如 `SingContest`、`YearEndGala`）→ 在已 pull 的 `voga-repos/*` 内 `rg` 命中数最高的仓为主审仓。
3. **H5 独立仓**：`testcase-kb/fe_feature_repos.json` 或 `python3 DevCode/fe_pull_execute.py --resolve-only --feature <关键词>`。
4. **分支**：用户补充说明 / Sheet 名版本号 → `git branch -r` 匹配 `feature/*`、`release/*`；多端同一需求优先同名分支；不确定时向用户确认。
5. **checkout**（在 §1 基线 pull 之后）：

```bash
python3 DevCode/voga_pull_execute.py --repo {repo-name}
cd voga-repos/{repo-name} && git fetch origin && git checkout {branch} && git pull origin {branch} --ff-only
python3 DevCode/fe_pull_execute.py --feature {关键词}
python3 DevCode/fe_pull_execute.py --repo yaahlan-h5-vip
```

回复中须列出 **推断仓/分支清单及依据**（关键词、grep 命中、KB 条目），再进入比对。

未 clone 的仓：`DevCode/devcode/repos.py` → `clone_url(name)` 后 checkout。

Android/iOS 须切到**需求版本分支**（如 `release/x.y.z`），勿仅用 master 审版本用例。

---

## 第三阶段：代码 × 用例交叉分析

### 3.0 按仓库类型分流（§2.7 定仓结果）

| 类型 | 仓库名（示例） | 扫描侧重 |
|------|----------------|----------|
| 服务端 | `voga-mts-*`、`voga-common` | Java Biz/Service/Controller、多语言 properties |
| Android | `voga_android` | Kotlin/Java 业务层、UI 入口、strings |
| iOS | `voga_ios`、`voga_ios_modules` | VC/业务模块、路由、Localizable |
| Web H5 | 汇总表 **O 列** 仓名（如 `yaahlan-h5-vip`）或单体 `yaahlan-fe` | 独立 H5 用 `fe_pull_execute`；`locales`/`i18n`/`lang` 与页面逻辑 |

同一用例表可跨多端：**按 B 列模块映射到 §2.7 中的仓**，分别扫描后再汇总 fail / 补用例。

### 3.1 定位核心代码（服务端 Java）

优先顺序：
1. `*BizService.java` — 核心业务逻辑
2. `*ServiceImpl.java` / `*FacadeImpl.java` — 接口实现
3. `*Controller.java` — HTTP 入口
4. `resources/multiLang/*.properties` — 错误提示文案

### 3.1a 定位核心代码（Android · `voga_android`）

优先顺序（用功能关键词 / 模块名 grep）：
1. `**/src/main/java/**/*ViewModel.{kt,java}`、`***Presenter*`、`***Interactor*` — 业务与状态
2. `***Activity.{kt,java}`、`**/*Fragment.{kt,java}` — 页面入口、跳转与可见性
3. `***Repository*`、`*Api*` / Retrofit 接口 — 请求参数与错误分支
4. `**/res/values*/strings.xml`、`values-*` — Toast/弹窗/按钮文案
5. 与用例相关的 `Router` / `DeepLink` / `scheme` 处理类

### 3.1b 定位核心代码（iOS · `voga_ios` + `voga_ios_modules`）

- 主工程：`voga_ios/Voga/Yaahlan/`；子模块：`voga_ios_modules/` 下对应 Pod/子仓
- 优先顺序：
  1. `*ViewController.{m,mm,swift}`、`*View.{swift}` — 交互与展示条件
  2. `*Manager*`、`*Service*`、`*Handler*` — 业务规则与权限
  3. `*Router*` / `*Coordinator*` / URL Scheme — 跳转与拦截
  4. `**/*.lproj/Localizable.strings`、`*.strings` — 文案与多语言
  5. 网络层 `*API*`、Model 解析中的枚举/默认值（与用例边界对齐）

### 3.1c 定位核心代码（Web H5 · `yaahlan-fe`）

- 路径：`voga-repos/yaahlan-fe/`（各业务多为独立子目录，如活动页、运营后台前端）
- 优先顺序：
  1. 页面入口 `index.html`、路由/`router`、`pages`/`views`
  2. `locales`、`i18n`、`lang`、`*.json` 多语言包与 key
  3. 接口请求与错误/空态展示（axios/fetch 封装）
  4. 条件渲染、版本开关、白名单与 URL 参数（`_bid`、`_ui` 等）

### 3.2 整理「代码实际行为清单」

对每个核心方法，整理：
- 入参校验点（null 检查、枚举校验、权限校验）
- 业务规则（阈值数字、时间限制、次数限制）
- 每个分支的错误码 / 异常类型
- 正常路径的返回结构

### 3.3 逐条比对现有用例

对每条用例判断：

| 情况 | 标记 | 处理 |
|---|---|---|
| 代码行为与预期结果一致 | ✅ 通过 | 不处理 |
| 代码行为 ≠ 用例预期（错误码/逻辑不符） | ❌ 不符 | O 列写 `fail`，P 列可选填原因 |
| 代码中有但用例未覆盖的场景 | ➕ 缺失 | 整理为新用例追加到 Sheet 末尾 |

**常见 fail 场景（服务端）：**
- 枚举入参校验被静默 fallback（应报错却改用默认值）
- 错误文案与代码实际文案不一致
- 权限校验逻辑（只有 A 可以操作，用例写 B 也可以）
- 时限/阈值与代码常量不符（如用例写7天，代码是180天）

**常见 fail 场景（Android / iOS）：**
- 按钮/入口 `visibility`、版本开关、AB 或 `BuildConfig`/`#if` 与用例假设不一致
- Toast / Alert / Dialog 文案与 `strings.xml` / `Localizable.strings` 不一致
- 客户端前置校验（登录态、角色、房间状态）与服务端用例描述混用导致预期偏差——以**当前扫描仓**代码为准标 fail 或注明「需服务端用例」
- 跳转被拦截（未处理 DeepLink、返回上一级）与用例步骤不符
- 列表分页、空态、loading 与代码分支未覆盖

---

## 写回确认门（④⑤ 与钉钉之间，必须）

审查完成 **④⑤ 草案** 后：

1. **禁止** 在未获用户确认前执行 `mark-fail` / `append-cases` 或 MCP 写表。
2. 在回复中输出：**fail 清单**（行号、P 原因摘要）、**待补用例**（模块/步骤/预期）、`append_start_row`（来自 sheet-info）。
3. 将完整草案落盘便于确认后一键写回，例如：
   - `.tmp/code_testcase_review_<workbookId>_<sheet>_fails.json`
   - `.tmp/code_testcase_review_<workbookId>_<sheet>_append.json`
4. 结尾 **明确询问**：「是否写回用例表？回复 **确认写回** / **写回** 后再执行写表。」
5. **仅当** 用户下一条消息明确表示写回（同义：确认写回、写入钉钉、执行写回）时，才运行写表脚本并 GET 复核。

用户只要读表/比对、不要写回时，停在步骤 3 即可。

---

## 第四阶段：标注 fail

### 4.0 安全写回（Web Agent / 无 httpx 环境；须用户确认后执行）

```bash
# fails.json: [{"row": 43, "reason": "..."}, ...]
python3 DevCode/scripts/code_testcase_review_execute.py mark-fail \
  --url "<alidocs>" --sheet "<名>" --items fails.json
```

脚本使用 `dingtalk_sheet.mark_fail_sync`（标准库 urllib），行号须 ≥ `case_start_row`。

### 4.1 批量写入 fail 标记

```python
async def mark_fail(token, op, workbook_id, sheet_id, row_nums: list[int], reason: str = ""):
    auth_h = {"x-acs-dingtalk-access-token": token,
               "content-type": "application/json",
               "User-Agent": "Mozilla/5.0"}
    async with httpx.AsyncClient(timeout=20) as c:
        for row in row_nums:
            # O 列写 fail
            rng = f"O{row}"
            val = [["fail"]] if not reason else [["fail", reason]]
            # P 列有备注时用 O{row}:P{row}
            if reason:
                rng = f"O{row}:P{row}"
            url = f"{API_BASE}/workbooks/{workbook_id}/sheets/{sheet_id}/ranges/{rng}?operatorId={op}"
            await c.put(url, headers=auth_h, json={"values": val})
            print(f"  行{row} → fail")
```

---

## 第五阶段：追加补充用例

### 5.1 整理新用例格式（4列）

```
[用例编号, 功能模块, case步骤描述, 预期结果]
```

- 编号从现有最大编号 + 1 开始（如 REL_060）
- 按功能模块分组

### 5.2 确认追加起始行

```python
# 读 A列最后有数据的行，+1 即为追加行
last_row = max(i+1 for i, row in enumerate(values) if row and any(c for c in row))
start_row = last_row + 1
```

### 5.2b CLI 追加（推荐）

```bash
python3 DevCode/scripts/code_testcase_review_execute.py append-cases \
  --url "<alidocs>" --sheet "<名>" --cases new_cases.json
```

`append_start_row` 来自 **sheet-info**；脚本拒绝 `start_row ≤ protected_end_row`。

### 5.3 批量写入

```python
async def append_cases(token, op, workbook_id, sheet_id, cases: list[list], start_row: int):
    auth_h = {"x-acs-dingtalk-access-token": token,
               "content-type": "application/json",
               "User-Agent": "Mozilla/5.0"}
    end_row = start_row + len(cases) - 1
    rng = f"A{start_row}:D{end_row}"
    url = f"{API_BASE}/workbooks/{workbook_id}/sheets/{sheet_id}/ranges/{rng}?operatorId={op}"
    async with httpx.AsyncClient(timeout=30) as c:
        r = await c.put(url, headers=auth_h, json={"values": cases})
        print(f"写入 {len(cases)} 条用例到 {rng}，状态：{r.status_code}")
```

---

## 核心常量（项目固定）

```python
TOKEN_URL    = "http://gaia-hg.momo.com/ding/excel/token"
AEGIS_KEY    = "6e187070-8dfc-4260-94b2-3a87d2408479"
AEGIS_SECRET = "b64afa70-52ce-4c3f-9221-d4bf83ddf265"
WORKID       = "110762"
API_BASE     = "https://api.dingtalk.com/v1.0/doc"
LOCAL_REPO_BASE = "<工作区根>/voga-repos"  # 与 DevCode/config/repos.json 一致
REPOS_MANIFEST  = "DevCode/config/repos.json"
GIT_BASE_URL    = "https://git.wemomo.com/voga"  # yaahlan-fe 等见 repos.json clone_urls
```

完整可复用脚本见 [scripts/dingtalk_sheet.py](scripts/dingtalk_sheet.py)

---

## 流程快速参考

```
voga_pull 九仓基线
    ↓
读取钉钉文档（Sheet A:F）+ sheet-info 布局
    ↓
按功能模块推断仓/分支（禁止表内 C/D）→ checkout/pull
    ↓
按仓扫描：Java Biz/Service | Android VM/Activity/strings | iOS VC/Localizable | yaahlan-fe i18n/页面
    ↓
整理「代码实际行为清单」
    ↓
逐条比对用例
    ├── 不符合 → 草案 O fail + P 原因
    └── 未覆盖 → 草案新用例（编号续接）
    ↓
输出草案 + 询问是否写回（未确认则停止）
    ↓（用户确认写回）
批量写入 fail 标记
    ↓
追加补充用例到 Sheet 末尾 → GET 复核
```

---

## 注意事项

- **🚫 严禁修改原始测试用例**：已有用例的 A/B/C/D 列（编号、功能模块、步骤、预期结果）**只读，任何情况下不得修改、覆盖或删除**。唯一允许写入的列是 O 列（`fail` 标记）和 P 列（原因备注）
- **禁止** `git add`、`git commit`、`git push`，只读代码，不提交
- 补用例**必须**用 `find_last_case_row` / **C、D 列**定位末行；**禁止**仅用 A 列 `find_last_data_row`（会误写到第 7 行覆盖率区）
- `write_range` / `append-cases` 传入 `protected_end_row`；覆盖表头/配置行须先 **GET 恢复** 再重跑
- 读表优先 **dingtalk-excel-read MCP**；写回优先 **code_testcase_review_execute.py**（不依赖 httpx）
- **④⑤ 完成后默认不写钉钉**；须用户确认后再写回（见「写回确认门」）
- 写入钉钉前先跑 **sheet-info**，确认 `append_start_row`
- 每次写入后用 GET 读取验证数据正确
- 仓库 clone 地址以 `DevCode/config/repos.json` 为准（voga 组与 `yaahlan-fe` 分组不同）
- fail 原因尽量精确（引用代码行号或方法名），便于开发定位
