# 框架约定（所有部件必须遵守）

本文件是框架内部的"宪法"。角色说明、模板、检查清单、脚本都以本文件 + `workflows/contracts.toml` + `workflows/states.toml` 为准。三者冲突时以两个 TOML 为准。

## 1. 标识符

### 1.1 角色 ID（同时也是 `roles/<id>/` 目录名、提交 `Role:` trailer 取值）

| ID | 名称 |
|---|---|
| `cto` | CTO / 总指挥 |
| `pm` | 产品经理 |
| `architect` | 系统架构师 |
| `ui` | UI 设计工程师 |
| `dev` | 全栈开发工程师 |
| `reviewer` | 独立代码审查官 |
| `qa` | QA 测试工程师 |
| `security` | 安全工程师 |
| `devops` | DevOps 工程师 |
| `human` | 人类（仅用于提交 trailer 与审批记录） |

### 1.2 工作项 ID

`REQ-0001`（需求）、`BUG-0001`（缺陷）、`DEBT-0001`（技术债）、`INC-0001`（线上事故）。四位数字、按类型独立递增。目录名：`docs/work/<ID>-<slug>/`，slug 为小写英文与连字符。

### 1.3 制品 ID（`contracts.toml` 中 `[artifacts.<id>]`）

`status` `prd` `design` `adr` `ui-spec` `impl-notes` `review` `test-report` `security` `release` `ledger` `bug` `debt` `incident`，以及 `handoff`（接手记录）与 `gate`（闸门记录）。

### 1.4 发现项 ID

| 前缀 | 所在制品 |
|---|---|
| `R-n` | review |
| `D-n` | test-report |
| `S-n` | security |
| `H-n` | handoff |

编号在同一制品内递增，跨轮次不复用（第 2 轮新问题从上一轮最大编号继续）。

## 2. 工作项目录布局

```
docs/work/REQ-0001-login/
├── status.md                 # CTO 维护（只能经 transition 脚本改 state）
├── ledger.md                 # CTO
├── prd.md                    # pm
├── design.md                 # architect
├── ui-spec.md                # ui
├── design/                   # ui：Penpot 导出图
├── impl-notes.md             # dev
├── review.md                 # reviewer
├── test-report.md            # qa
├── security.md               # security
├── release.md                # devops
├── bug.md / debt.md / incident.md   # 对应类型的主制品
├── handoff/<artifact>--<role>.md    # 接手记录，由接手方写，如 prd--qa.md
├── gates/<gate>.md                  # 闸门请求与审批记录，CTO 写
└── evidence/<role>/...              # 证据，按角色分目录
```

ADR 不在工作项目录里，而在 `docs/memory/adr/NNNN-<slug>.md`。

## 3. 制品头部（TOML front matter）

所有制品以 `+++` 包围的 TOML 头部开始（与 Hugo 相同）。脚本用 Python 内置 `tomllib` 解析，**不要使用 YAML `---` 头部**。

### 3.1 通用字段（除 status / ledger 外的所有制品必填）

```toml
+++
work_item = "REQ-0001"
artifact = "review"            # 制品 ID
author_role = "reviewer"       # 角色 ID
status = "changes_requested"   # draft | in_review | approved | changes_requested
round = 2                      # 第几轮，从 1 开始
inputs = ["prd.md@a1b2c3d", "design.md@d4e5f6a"]   # 引用的上游制品及其最后提交的短 hash

[[evidence]]
cmd = "pnpm test --filter auth"
exit_code = 0
log = "evidence/reviewer/test-auth.log"   # 相对工作项目录
+++
```

- `status` 语义：`draft` 起草中；`in_review` 产出方认为完成、等待下游/验证；`approved` 已被认可（谁有权设为 approved 见 contracts.toml 的 `approver`）；`changes_requested` 被打回。
- `inputs` 的 hash 用 `git log -1 --format=%h -- <path>` 取得；未提交的文件不能作为输入。
- 证据 `exit_code` 必须是整数。`log` 指向的文件必须存在。

### 3.2 发现项（review / test-report / security / handoff）

```toml
[[findings]]
id = "R-1"
severity = "blocker"     # blocker | major | minor | question
status = "open"          # open | fixed | verified | deferred | rejected
location = "src/auth/login.ts:42"
summary = "未处理 findById 返回 null"
expected = "返回 404"
link = ""                # status = deferred 时必填：BUG-xxxx 或 DEBT-xxxx
dor = ""                 # 仅 handoff：对应的 DoR 条目编号，如 "R2"
cwe = ""                 # 仅 security：如 "CWE-639"
```

- "已关闭" = `verified` | `deferred`（且 link 非空）| `rejected`。
- 只有发现者角色可修改其制品中的发现项状态（`dev` 无权编辑 `review.md` / `test-report.md` / `security.md`）。被打回方在 `impl-notes.md` 与提交 `Refs:` 中声明已修复；下一轮复核时由发现者核验后直接改为 `verified`（若仍未修好保持 `open`）。

### 3.2.1 缺陷制品 `bug.md` 扩展字段

`bug.md` 除通用字段外，头部包含：

```toml
severity = "S2"              # S1..S4
priority = "P1"              # P0..P3
regression_test = ""         # 回归测试文件路径
regression_before_exit = 0   # 修复前运行回归测试的退出码（fixing -> verifying 要求非 0）
regression_after_exit = 1    # 修复后运行回归测试的退出码（fixing -> verifying 要求为 0）
escaped_from = ""            # 关闭时必填：漏在哪个环节（角色 ID 或 "none"）
verified_by = ""             # 复测并关闭的 QA
```

`bug.md` 上半部分（现象、复现、期望、实际、环境、证据）与最终关闭由 `qa` 填写；下半部分（根因、修复方案、回归测试及退出码）由 `dev` 填写。`dev` 不得将 `bug.md` 的 `status` 改为 `approved` 或填写 `verified_by`。

### 3.3 接手记录 `handoff/<artifact>--<role>.md`

```toml
+++
work_item = "REQ-0001"
artifact = "handoff"
author_role = "qa"
target = "prd"                 # 被验收的制品 ID
target_version = "prd.md@a1b2c3d"
verdict = "not_ready"          # ready | not_ready
status = "in_review"
round = 1
inputs = ["prd.md@a1b2c3d"]
+++
```

正文必须包含章节：`## 试做产物`、`## 未通过条目`、`## 不阻塞的建议`。`verdict = "ready"` 时不得有未关闭的 `H-n` 发现项。

### 3.4 闸门记录 `gates/<gate>.md`

```toml
+++
work_item = "REQ-0001"
artifact = "gate"
author_role = "cto"
gate = "prd"                   # prd | adr | ui | merge | prod | onboarding | bootstrap
decision = "pending"           # pending | approved | rejected
approver = ""                  # 人的名字；merge/prod 闸门写 "platform:<名字>"
quote = ""                     # 人在对话中的原话（批准/驳回 + 理由）
decided_at = ""                # ISO 8601
artifacts = ["prd.md@a1b2c3d"] # 被审批的制品版本
status = "in_review"
round = 1
inputs = ["prd.md@a1b2c3d"]
+++
```

正文章节：`## 结论摘要`、`## 关键决策`、`## 风险`、`## 证据`、`## 审批记录`。

### 3.5 状态文件 `status.md`

```toml
+++
id = "REQ-0001"
type = "req"                   # req | bug | debt | inc
title = "邮箱密码登录"
slug = "login"
tier = "M"                     # S | M | L（bug/inc 也要定级，决定流程）
priority = "P1"                # P0 | P1 | P2 | P3
state = "triaged"
holder = "cto"                 # 当前持球角色
branch = "wi/REQ-0001-login"
has_ui = true                  # 是否涉及界面（决定 ui-spec / UI 闸门是否适用）
sensitive = false              # 是否命中敏感路径（决定安全是否强制介入）
created = "2026-11-30T10:00:00+08:00"
updated = "2026-11-30T10:00:00+08:00"
severity = ""                  # 仅 bug：S1..S4
escaped_from = ""              # 仅 bug：关闭时必填，漏在哪个环节（角色 ID 或 "none"）

[verifying]                    # 验证阶段各方进度：pending | in_progress | approved | changes_requested | na
review = "pending"
qa = "pending"
security = "na"

[rounds]                       # 计数器
rework = 0
handoff = 0
reopen = 0

[blocked]
reason = ""
unblock_by = ""                # 角色 ID 或 "human"
since = ""
resume_to = ""                 # 解除后回到的状态（脚本自动写）

[links]
bugs = []
debts = []
adrs = []
parent = ""

[budget]
tokens_used = 0
tokens_limit = 2000000
+++

## 状态历史

| 时间 | 从 | 到 | 操作者 | 依据 |
|---|---|---|---|---|
```

状态历史表只能由 `agentteam transition` 追加。

## 4. 章节规则

- 每个制品的必需章节列在 `contracts.toml` 的 `required_sections`，以二级标题 `## <章节名>` 出现，名称**逐字一致**。
- 模板中可以有额外章节，但必需章节不得改名。
- 正文禁止出现未解决的占位符：`TBD`、`TODO`、`待定`（"待定问题"章节标题本身除外）、`<填写>`。脚本会检查 `status != draft` 的制品。
- PRD 的验收标准用 `AC-n` 编号，每条包含 `Given` / `When` / `Then`（或"假设 / 当 / 那么"）。

## 5. 路径 glob 规则（role-scopes.toml）

- `*` 匹配单个路径段内的任意字符（不含 `/`）
- `**` 匹配任意层级（含零层）
- `{role}` 在加载时替换为当前角色 ID（用于 `docs/work/*/handoff/*--{role}.md`、`docs/work/*/evidence/{role}/**`）
- 路径相对仓库根目录

## 6. 提交信息

```
<type>(<scope>): <summary ≤72 字符>

<可选正文：为什么>

Work-Item: REQ-0001
Role: dev
Stage: implement
Round: 2
Refs: AC-2, review.md#R-1
Evidence: docs/work/REQ-0001-login/evidence/dev/test-r2.log
```

- type：`feat` `fix` `refactor` `perf` `test` `docs` `design` `ci` `build` `chore` `revert`
- 必填 trailer：`Work-Item`、`Role`（由 `team.toml` 的 `git.require_trailers` 控制）。框架级或无工作项的维护提交用 `Work-Item: none`。
- `Role` 必须是角色 ID；暂存文件必须全部落在该角色的写范围内。

## 7. 回传（子 Agent → CTO）

见 `templates/handoff/return.md`，总长度 ≤15 行。

## 8. 语言

框架文档、模板、角色说明用中文；ID、字段名、命令、文件名用英文。
