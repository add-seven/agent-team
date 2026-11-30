# 好样例：一次完整的派单与 PRD 闸门请求（REQ-0001）

> 场景：`REQ-0001 邮箱密码登录`（M 级，`has_ui = true`，`sensitive = true`）。展示 CTO 在完成分诊建单后，如何发出符合隔离要求的派单、在收到回传后核对证据并组织并行接手验收，以及如何生成合规的 `gates/prd.md` 与面向人的一页闸门摘要。

---

## 一、派单单（CTO → PM，第 1 轮）

```markdown
# Dispatch

- work_item: REQ-0001
- role: pm
- mode: new
- round: 1
- inputs:
  - 需求原文：用户需要通过邮箱和密码登录系统；连续输入错误密码超过阈值后应锁定账号，防止暴力破解；界面需支持登录表单与错误/锁定提示。
  - docs/memory/glossary.md@3f8c2a1
- outputs:
  - docs/work/REQ-0001-login/prd.md
- write_scope:
  - docs/work/REQ-0001-login/prd.md
  - docs/work/REQ-0001-login/evidence/pm/**
  - docs/memory/glossary.md
- done_when:
  - 使用 `agentteam scaffold REQ-0001 prd` 创建制品并填满全部 12 个必需章节，无占位符
  - 每条 AC 使用 `AC-n` 编号并包含 Given/When/Then
  - 通过 `checklists/done/prd.md` 自检与 `agentteam validate REQ-0001`
  - 仅提交写范围内文件，提交信息带 `Work-Item: REQ-0001` 与 `Role: pm`
- budget:
  - max_tokens: 150000
- forbidden:
  - 禁止阅读 src/** 或讨论代码实现方案、数据库表结构与框架选型
  - 禁止执行 git push、git add -A 或 --no-verify
```

---

## 二、收到 PM 回传后的核验与并行接手派单

CTO 执行校验命令（不轻信 PM 回传中的"已完成"）：

```bash
agentteam validate REQ-0001
agentteam hash docs/work/REQ-0001-login/prd.md
# 输出：prd.md@7a2e91c
```

校验退出码为 `0`。按 `workflows/contracts.toml` 中 `[artifacts.prd]` 的 `consumers`（M 级、`has_ui = true`），适用接手方为 `qa`、`ui`、`dev`（`architect` 仅适用 L 级，本次跳过）。CTO **并行**派出三名上下文隔离的子 Agent，各自只读取 `prd.md@7a2e91c` 与 `checklists/ready/prd.md`，完成对应试做并写入：

- `docs/work/REQ-0001-login/handoff/prd--qa.md`（试做：为每条 AC 写正常/边界/异常用例标题）→ `verdict = "ready"`
- `docs/work/REQ-0001-login/handoff/prd--ui.md`（试做：列出页面与每页状态清单）→ `verdict = "ready"`
- `docs/work/REQ-0001-login/handoff/prd--dev.md`（试做：列出实现任务清单与对应 AC）→ `verdict = "ready"`

三方全部 `ready` 后，CTO 执行：

```bash
agentteam validate REQ-0001
agentteam gate request REQ-0001 prd
```

---

## 三、生成的闸门记录文件：`docs/work/REQ-0001-login/gates/prd.md`

```markdown
+++
work_item = "REQ-0001"
artifact = "gate"
author_role = "cto"
gate = "prd"
decision = "pending"
approver = ""
quote = ""
decided_at = ""
artifacts = ["prd.md@7a2e91c"]
status = "in_review"
round = 1
inputs = ["prd.md@7a2e91c", "handoff/prd--qa.md@8b1f04d", "handoff/prd--ui.md@9c3a12e", "handoff/prd--dev.md@a4d220f"]
+++

## 结论摘要

`REQ-0001`（邮箱密码登录，M 级，`has_ui = true`，`sensitive = true`）的 `prd.md@7a2e91c` 已完成起草、脚本校验与 QA / UI / 开发三方试做接手，全部 `ready`，无未关闭 `H-n` 发现项。提请批准 PRD 闸门，批准后进入 UI 设计阶段。

## 关键决策

1. **锁定策略**：同一邮箱连续 5 次密码错误锁定 15 分钟，期间返回统一锁定提示并告知剩余分钟数（`AC-4`、`AC-5`）。
2. **防账号枚举**：邮箱不存在与密码错误返回相同文案"邮箱或密码错误"，不区分提示（`AC-2`）。
3. **非目标明确**：本期不含注册、找回密码、记住登录设备管理、第三方 OAuth 与图形验证码。
4. **安全介入**：因登录逻辑命中 `**/auth/**`，已标记 `sensitive = true`，验证阶段将强制由 `security` 角色审查。

## 风险

- **无验证码下的分布式撞库风险**：仅按账号锁定可能被恶意触发导致正常用户被锁 15 分钟；已在非功能需求中约定按 IP 做基础限流，具体阈值由开发在实现阶段对齐安全基线，验证阶段由 `security` 复核。

## 证据

- `agentteam validate REQ-0001`：exit 0，全部 12 个必需章节齐全，无占位符，6 条 AC 均含 Given/When/Then。
- `handoff/prd--qa.md@8b1f04d`：`verdict = "ready"`（已试做 18 条用例标题，覆盖 AC-1..AC-6）。
- `handoff/prd--ui.md@9c3a12e`：`verdict = "ready"`（已试做登录页 6 种状态清单）。
- `handoff/prd--dev.md@a4d220f`：`verdict = "ready"`（已试做 5 项实现任务映射 AC-1..AC-6）。

## 审批记录

待人类审批人在对话中回复「批准/驳回 + 理由」后，由 CTO 执行 `agentteam gate record REQ-0001 prd` 写入原话与时间。
```

---

## 四、CTO 发给人的一页审批请求（对话消息）

> **【闸门审批请求】REQ-0001 · PRD 定稿（chat 闸门）**
>
> - **结论**：`prd.md@7a2e91c` 已通过脚本校验及 QA / UI / 开发三方试做接手（3/3 `ready`，0 未关闭问题），建议**批准**进入 UI 设计阶段。
> - **关键决策**：
>   1. 连续 5 次输错密码锁定 15 分钟（`AC-4`、`AC-5`）
>   2. 邮箱不存在与密码错误统一提示，防账号枚举（`AC-2`）
>   3. 非目标：注册、找回密码、OAuth、验证码均不在本期
> - **已知风险**：无验证码时存在恶意触发单账号锁定的可能，已加 IP 限流要求并将在验证阶段由安全工程师把关。
> - **制品与证据**：`docs/work/REQ-0001-login/prd.md`、`docs/work/REQ-0001-login/gates/prd.md`
> - **需要你做什么**：请在对话中明确回复 **「批准」** 或 **「驳回 + 理由」**。
