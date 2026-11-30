# S 级变更流程（Flow-S）

适用于小修复、文案、配置调整等低风险改动：不改接口契约与数据模型、不命中敏感路径、改动文件数 ≤ `s_max_files`（默认 3）。

- **参与角色**：`cto`、`dev`、`reviewer`、`qa`、`human`
- **人工闸门**：仅 `merge`（代码托管平台 PR 批准）
- **跳过制品**：`prd`、`design`、`adr`、`ui-spec`、`security`、`release`

---

## 1. 流程图

```mermaid
flowchart LR
  T["triaged<br/>(cto)"] -->|"transition implementing"| I["implementing<br/>(dev)"]
  I -->|"CI 全绿 + impl-notes<br/>transition verifying"| V["verifying<br/>(reviewer & qa 并行)"]
  V -->|"任一方打回<br/>transition implementing"| I
  V -->|"全部 approved<br/>transition merge_gate"| M["merge_gate<br/>(human 平台批 PR)"]
  M -->|"gate record merge<br/>transition releasing"| RG["releasing<br/>(cto/devops)"]
  RG -->|"transition released"| RD["released<br/>(cto)"]
  RD -->|"ledger + 经验提升<br/>transition closed"| C["closed"]
```

---

## 2. 逐阶段执行表

| 阶段 | 状态 (`state`) | 持球角色 (`holder`) | 派单输入 | 产出制品与证据 | 接手验收 (DoR) | 人工闸门 | 进入下一状态的命令 |
|---|---|---|---|---|---|---|---|
| 1. 分诊 | `triaged` | `cto` | 需求原文、`team.toml` | `status.md`、`ledger.md`、工作分支 `wi/<ID>-<slug>` | — | — | `agentteam transition <ID> implementing --by cto --reason "S 级分诊完成，派单开发"` |
| 2. 实现 | `implementing` | `dev` | 需求原文（写入派单）、`docs/memory/conventions.md`、`pitfalls.md`、允许写范围 | 代码 + 单测、`impl-notes.md`、`evidence/dev/`（lint/typecheck/test 全绿日志） | `checklists/ready/code.md`（由 `reviewer` / `qa` 在验证前核对环境与证据） | — | `agentteam transition <ID> verifying --by cto --reason "impl-notes 与本地 CI 证据齐全"` |
| 3. 并行验证 | `verifying` | `reviewer`（并行派单 `reviewer` + `qa`） | `reviewer`：需求描述、diff、CI 证据、`impl-notes#偏离设计`、`checklists/review.md`；<br/>`qa`：需求验收点、`team.toml#commands/env`（**禁看代码与 diff**） | `review.md`（`status = approved`）；<br/>`test-report.md`（`status = approved`）+ `evidence/qa/` + e2e 用例 | 若任一方打回：`dev` 按 `checklists/ready/review.md` / `test-report.md` 试做后进入返工 | — | 若打回：`agentteam transition <ID> implementing --by cto --reason "验证打回，进入第 N 轮返工"`；<br/>全部通过：`agentteam transition <ID> merge_gate --by cto --reason "审查与 QA 均已通过"` |
| 4. 合并闸门 | `merge_gate` | `human` | `gates/merge.md`、PR 链接、`review.md`、`test-report.md` 摘要 | `gates/merge.md`（`decision = approved`，`approver = "platform:<人名>"`） | — | **`merge`**（人在平台批准并合并 PR，CI 全绿） | `agentteam transition <ID> releasing --by cto --reason "人已在平台批准合并"` |
| 5. 发布确认 | `releasing` | `devops`（S 级无 `release.md` 与 `prod` 闸门，由 `cto` 确认合并后推进） | 合并提交 hash、CI 构建状态 | S 级不要求 `release.md`（`contracts.toml` 中 `release` 仅适用于 M/L），`prod` 闸门自动跳过 | — | — | `agentteam transition <ID> released --by cto --reason "S 级变更已合入主干并生效"` |
| 6. 关闭归档 | `released` | `cto` | `status.md`、各制品头部、返工与发现项 | 更新后的 `ledger.md`（`agentteam ledger <ID> --write`）、必要时提升到 `docs/memory/` | — | — | `agentteam transition <ID> closed --by cto --reason "台账与归档完成"` |

---

## 3. 关键操作细则

### 3.1 `implementing` 阶段（`dev`）
1. CTO 先运行 `agentteam scaffold <ID> impl-notes` 或由 `dev` 按模板创建 `impl-notes.md`。
2. `dev` 在 `impl-notes.md` 中将需求要点逐条映射到代码位置，并运行 `team.toml` `[commands]` 中的 `lint`、`typecheck`、`test`（非空项），日志保存至 `docs/work/<ID>-<slug>/evidence/dev/`。
3. 若开发过程中发现实际改动超过 `s_max_files`、需要修改接口/数据模型，或命中 `[paths].sensitive`，**立即停止**并回传 `blocked`，由 CTO 升级为 M/L 级。
4. `dev` 提交代码与 `impl-notes.md` 后回传 CTO。CTO 运行 `agentteam validate <ID>` 通过后执行 `transition verifying`。

### 3.2 `verifying` 阶段（`reviewer` + `qa` 并行）
1. CTO 在隔离上下文中并行派单 `reviewer` 与 `qa`，严格遵守 `contracts.toml` 的 `forbidden` 列表：
   - 不向 `reviewer` 传递 `dev` 的对话推理过程。
   - 不向 `qa` 传递源码路径、diff 或 `impl-notes.md`。
2. 两者各自完成后更新 `status.md` 中 `[verifying]` 对应字段（由 CTO 根据其制品 `status` 同步更新 `review = "approved"`、`qa = "approved"`、`security = "na"`）。
3. 只要任一方产出 `changes_requested` 或存在未关闭的 `blocker`/`major` 发现项，CTO 走 `workflows/rework.md` 打回 `implementing`。
4. 两者均为 `approved` 且所有 `blocker`/`major` 发现项已关闭、`deferred` 均已填写 `link` 后，CTO 执行 `agentteam check <ID> --to merge_gate` 确认无误，推进至 `merge_gate`。

### 3.3 `merge_gate` 到 `closed`
1. CTO 推送分支并创建 PR，运行 `agentteam gate request <ID> merge` 生成 `gates/merge.md` 并向人展示一页摘要。
2. 人类在代码托管平台亲自批准并 `--no-ff` 合并 PR，打 tag `wi/<ID>`。
3. CTO 记录平台审批：
   ```bash
   agentteam gate record <ID> merge --decision approved --approver "platform:<人名>" --quote "PR #<号> 已在平台批准合并"
   ```
4. 依次推进 `releasing` → `released` → 生成台账 `agentteam ledger <ID> --write` → `closed`，最后更新看板 `agentteam board --write`。
