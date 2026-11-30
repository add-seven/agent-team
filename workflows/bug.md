# 缺陷处理流程（Bug & P0 Hotfix）

本文件规范 `BUG` 类工作项的完整生命周期、P0 紧急热修路径、安全缺陷保密规则、回归测试硬门槛与缺陷溯源闭环。

> 状态机以 `workflows/states.toml` 的 `[bug]` 段为准：`reported` → `needs_info` / `rejected` / `triaged` → `fixing` → `verifying` → `closed`（支持 `closed` → `fixing` 重开，触发 `rounds.reopen + 1`）。

---

## 1. 标准缺陷流程图

```mermaid
flowchart LR
  R["reported<br/>(qa 补全 bug.md)"] -->|"缺少复现信息"| NI["needs_info<br/>(human)"]
  NI -->|"补充信息"| R
  R -->|"非缺陷/重复/不可复现"| RJ["rejected"]
  R -->|"确认严重级+优先级+级别<br/>transition triaged"| T["triaged<br/>(cto)"]
  T -->|"transition fixing"| F["fixing<br/>(dev: 根因+回归测试+修复)"]
  F -->|"bug_regression + CI 全绿<br/>transition verifying"| V["verifying<br/>(reviewer + qa<br/>+ sensitive 时 security)"]
  V -->|"打回"| F
  V -->|"三方 approved + merge 闸门<br/>+ escaped_from<br/>transition closed"| C["closed"]
  C -.->|"线上复发<br/>transition fixing (reopen+1)"| F
```

---

## 2. 逐阶段执行规范

### 阶段 1：报告与确认（`reported` → `triaged`）
1. CTO 通过 `agentteam new bug <slug> --title "..." --tier <S|M|L> --priority <P0..P3> --severity <S1..S4> [--sensitive] --branch` 建项。
2. 派单 `qa` 复现问题并补齐 `bug.md` 前半部分必需章节：`## 现象`、`## 复现步骤`、`## 期望`、`## 实际`、`## 环境`、`## 证据`。
   - 若缺少必要信息导致无法复现，CTO 执行 `agentteam transition <ID> needs_info --by cto --reason "缺少复现步骤/账号信息"` 交由 `human` 补充；补充后转回 `reported`。
   - 若确认为预期行为或重复缺陷，执行 `agentteam transition <ID> rejected --by cto --reason "与 REQ-xxxx AC-3 一致 / 与 BUG-xxxx 重复"`。
3. 确认可复现后，核定 `severity`（`S1`–`S4`，QA/报告人定）与 `priority`（`P0`–`P3`，CTO 建议、人确认）及 `tier`（命中敏感路径则 `sensitive = true` 且至少 M 级），执行：
   ```bash
   agentteam transition <ID> triaged --by cto --reason "已复现，S2/P1，定级 S"
   ```

### 阶段 2：定位、写回归测试与修复（`triaged` → `fixing` → `verifying`）
1. CTO 执行 `agentteam transition <ID> fixing --by cto --reason "派单开发修复"`。
2. `dev` 必须严格按 **TDD 回归闭环** 执行：
   - **先写失败的回归测试**：依据 `bug.md` 的复现步骤编写自动化回归测试（单测/集成测试），在**未修复代码前**运行该测试，确认其**失败**（退出码非 0），保存日志到 `evidence/dev/regression-before.log`。
   - **再修复代码**：定位根因，最小化修改代码。
   - **再跑回归测试与全量 CI**：运行同一回归测试，确认其**通过**（退出码 0），保存日志到 `evidence/dev/regression-after.log`；同时跑通 `lint`、`typecheck`、`test`。
3. 更新制品：
   - 在 `impl-notes.md` 记录根因、修复方案、自测证据与回归测试路径。
   - 由 `qa`（或 `bug.md` 补齐流程）将 `bug.md` 头部的 `regression_before_exit`（非 0）与 `regression_after_exit`（0）及 `## 根因`、`## 修复方案`、`## 回归测试` 补齐（注意：`role-scopes.toml` 中 `bug.md` 写权限属于 `qa`，`dev` 在 `impl-notes.md` 中完整提供根因、修复方案与两次回归退出码/日志路径，由 `qa` 在验证闭环前核验并回填 `bug.md`，确保 `bug_regression` 检查通过）。
4. CTO 验证后执行 `agentteam transition <ID> verifying --by cto --reason "回归测试先败后胜，本地 CI 全绿"`。

### 阶段 3：验证与关闭（`verifying` → `closed`）
1. 并行派单 `reviewer`、`qa`（若 `sensitive = true` 或 L 级加 `security`）：
   - `reviewer` 审查根因是否治本、回归测试是否真正断言了失败条件（非空壳测试）。
   - `qa` **必须按 `bug.md` 中的原始复现步骤在运行环境中亲自复验**，产出 `test-report.md` 并将 `bug.md` 的 `status` 置为 `approved`。
2. 走 `merge` 平台闸门：CTO 推送分支、发起 PR、`agentteam gate request <ID> merge`；人类在平台批准合并后执行 `agentteam gate record <ID> merge --decision approved --approver "platform:<人名>" --quote "..."`。
3. **必填「漏在哪个环节」**：
   - 关闭前必须在 `status.md` 填写 `escaped_from`（取值为漏掉该缺陷的角色 ID：`pm` / `architect` / `ui` / `dev` / `reviewer` / `qa` / `security` / `devops`，或无法归因时填 `none`），并在 `bug.md` 的 `## 漏在哪个环节` 写明原因与防复发措施（例如需补充哪条 DoR 或 `lessons.md`）。
   - 若为 M/L 级缺陷且需要生产发布，同步由 `devops` 产出 `release.md` 并完成上线验证（及必要时的 `prod` 平台闸门）。
4. 执行关闭：
   ```bash
   agentteam transition <ID> closed --by cto --reason "QA 复验通过，PR 已合并，溯源完成"
   ```
5. 执行 `agentteam ledger <ID> --write`，并按 `workflows/memory.md` 将防复发经验回流到 `docs/memory/` 或修订 `checklists/ready/`。

---

## 3. P0 紧急热修路径（Hotfix）

当 `priority = "P0"`（线上核心故障、资金错误、严重安全漏洞）时：
1. **立即抢占**：CTO 按 `workflows/cadence.md` 暂停低优先级在途任务，腾出开发与验证资源。
2. **专用分支**：使用 `agentteam new bug <slug> --priority P0 --severity S1 ... --branch`，自动从 `main` 创建 `hotfix/<ID>-<slug>`。
3. **精简但保底线的链路**：
   - 允许在 `bug.md` 写清复现步骤后立即进入 `fixing`，不拖延需求文档；
   - **不可跳过的硬底线**：
     1. `dev` 仍须提供回归测试与本地 CI 证据（极端线上止损无法写自动化复现时，须由 `human` 在 PR 中显式批准豁免并立即派生补测试的 `DEBT`）。
     2. 必须经过 `reviewer` 审查与 `qa` 原步骤复验（安全类 P0 必须经 `security` 复核）。
     3. **`merge` 与 `prod` 闸门仍必须由人类在平台亲自操作**，Agent 不得绕过。
4. 合并 `hotfix/<ID>-<slug>` 到 `main` 并打 tag `wi/<ID>` 后，若线上问题源于某次 `INC`，在 `status.md` 的 `[links].parent` 关联对应 `INC-xxxx`。

---

## 4. 安全缺陷保密规则

凡涉及安全漏洞（`sensitive = true` 或来自 `security` 的高危发现项）：
1. **看板脱敏**：`team.toml` 默认开启 `[board].hide_security_details = true`。`agentteam board` 渲染对外看板时，会自动将该 `BUG` 标题替换为「安全问题（严重级）」，隐藏具体漏洞类型与路径。
2. **最小知情面**：详细利用路径（PoC）与受影响代码位置只留在私有仓库的 `docs/work/<ID>-<slug>/bug.md` 与 `security.md` 中，**不得**粘贴到公开看板、外部群聊或公开 Issue 标题。
3. **禁止提交真实敏感数据**：复现证据中不得包含真实用户数据、生产 Token 或真实密钥，一律脱敏或使用本地测试账号复现。

---

## 5. 缺陷溯源（`escaped_from`）对照表

| `escaped_from` | 典型情形 | 后续回流动作 |
|---|---|---|
| `pm` | 需求遗漏关键边界/异常场景，AC 未覆盖 | 补充 `checklists/ready/prd.md` 与 `pm` 经验 |
| `architect` | 设计漏掉并发/一致性/降级/兼容影响面 | 补充 `checklists/ready/design.md` 与 `docs/memory/pitfalls.md` |
| `ui` | 漏画空态/错误态/无权限态或交互文案误导 | 补充 `checklists/ready/ui-spec.md` |
| `dev` | 违背已知约定、未处理空值/异常、漏写单测 | 补充 `docs/memory/pitfalls.md` 与 `dev` 经验 |
| `reviewer` | 明显逻辑/边界错误在审查中未发现 | 补充 `checklists/review.md` |
| `qa` | AC 已有描述但测试用例未覆盖该等价类/边界 | 补充 `checklists/qa-blackbox.md` 与回归套件 |
| `security` | 越权/注入/信息泄露未在安全检查中检出 | 补充 `checklists/security.md` 或 SAST 规则 |
| `devops` | 环境变量漏配、迁移顺序错误、回滚失效 | 补充 `checklists/release.md` |
| `none` | 第三方外部服务突发变更等非团队环节原因 | 记录外部依赖风险至 `pitfalls.md` |
