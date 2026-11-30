# M 级变更流程（Flow-M）

适用于新功能、新页面、新接口、跨模块缺陷修复，以及命中敏感路径但未改核心架构的变更。

- **参与角色**：`cto`、`pm`、`ui`（`has_ui = true` 时）、`dev`、`reviewer`、`qa`、`security`（`sensitive = true` 时）、`devops`、`human`
- **人工闸门**：`prd`（对话）、`ui`（对话，`has_ui = true` 时）、`merge`（平台）；若 `team.toml` 启用或涉及生产迁移，可增加 `prod`
- **跳过制品**：`design`、`adr`（均为 L 级专属）；`has_ui = false` 时跳过 `ui-spec`；`sensitive = false` 时跳过 `security`

---

## 1. 流程图

```mermaid
flowchart LR
  T["triaged<br/>(cto)"] -->|"transition defining"| DEF["defining<br/>(pm -> prd.md)"]
  DEF -->|"PRD DoR + prd 闸门<br/>transition designing"| DES["designing<br/>(ui -> ui-spec.md<br/>无 UI 则直接跳过)"]
  DES -->|"UI DoR + ui 闸门<br/>transition implementing"| IMP["implementing<br/>(dev -> 代码 + impl-notes)"]
  IMP -->|"CI 全绿<br/>transition verifying"| VER["verifying<br/>(reviewer + qa<br/>+ sensitive 时 security)"]
  VER -->|"打回"| IMP
  IMP -->|"需求问题回退"| DEF
  DES -->|"需求问题回退"| DEF
  VER -->|"全部通过<br/>transition merge_gate"| MG["merge_gate<br/>(human 平台批 PR)"]
  MG -->|"gate record merge<br/>transition releasing"| REL["releasing<br/>(devops -> release.md)"]
  REL -->|"发布验证完成<br/>transition released"| RD["released<br/>(cto)"]
  RD -->|"ledger + memory 提升<br/>transition closed"| CL["closed"]
```

---

## 2. 逐阶段执行表

| 阶段 | 状态 (`state`) | 持球角色 (`holder`) | 派单输入 | 产出制品与证据 | 接手验收 (DoR) 与试做 | 人工闸门 | 进入下一状态的命令 |
|---|---|---|---|---|---|---|---|
| 1. 分诊 | `triaged` | `cto` | 需求原文、`team.toml`、`docs/memory/glossary.md` | `status.md`、`ledger.md`、工作分支 | — | — | `agentteam transition <ID> defining --by cto --reason "M 级分诊完成，派单 PM"` |
| 2. 需求定义 | `defining` | `pm` | 需求原文与澄清、`glossary.md`、历史 PRD（**禁看 `src/**`**） | `prd.md`（含编号 `AC-n`、G/W/T、非目标、权限矩阵、边界异常） | `checklists/ready/prd.md`：并行派 `qa`（每条 AC 写正常/边界/异常用例标题）、`dev`（列实现任务与 AC 映射）、`has_ui=true` 时加 `ui`（列页面与状态清单） | **`prd`**（对话审批） | `agentteam transition <ID> designing --by cto --reason "PRD 接手验收与闸门通过"` |
| 3. 界面设计 | `designing` | `ui`（无 UI 时由 `cto` 直接推进） | 已批 `prd.md@<hash>`、设计系统 | `has_ui = true`：Penpot 设计稿 + 导出图 `design/` + `ui-spec.md`；<br/>`has_ui = false`：无制品（`design` 仅 L 级） | `has_ui = true` 时走 `checklists/ready/ui-spec.md`：并行派 `dev`（组件映射）、`qa`（界面验收点） | **`ui`**（对话审批，`has_ui = true` 时） | `agentteam transition <ID> implementing --by cto --reason "UI 接手与闸门通过（或无 UI 直接进入实现）"` |
| 4. 开发实现 | `implementing` | `dev` | `prd.md@<hash>`、`ui-spec.md@<hash>`（如有）、`conventions.md`、`pitfalls.md`、写范围 | 代码 + 单测、`impl-notes.md`、`evidence/dev/`（lint/typecheck/test 全绿） | `checklists/ready/code.md`（启动与证据核对） | — | `agentteam transition <ID> verifying --by cto --reason "实现完成且本地 CI 全绿"` |
| 5. 并行验证 | `verifying` | `reviewer`（并行 `reviewer` + `qa` + `sensitive=true` 时 `security`） | 按 `contracts.toml` 隔离派单（`qa` 禁看代码/diff/`impl-notes`；`reviewer`/`security` 禁看开发推理） | `review.md`、`test-report.md`、`security.md`（`sensitive=true` 时）及各自 `evidence/<role>/` | 若打回：`dev` 按对应 `checklists/ready/` 试做 | — | 打回：`agentteam transition <ID> implementing --by cto --reason "验证打回"`；<br/>通过：`agentteam transition <ID> merge_gate --by cto --reason "全部验证通过"` |
| 6. 合并闸门 | `merge_gate` | `human` | `gates/merge.md`、PR 链接、验证摘要 | `gates/merge.md`（`approver = "platform:<人名>"`） | — | **`merge`**（平台批准合并） | `agentteam transition <ID> releasing --by cto --reason "PR 已在平台批准合并"` |
| 7. 发布交付 | `releasing` | `devops` | `team.toml`、`review.md`、`test-report.md`、`security.md`（如有） | `release.md`（发布步骤、回滚方案、环境变量、上线后验证）+ 上线验证证据 | `checklists/ready/release.md`（由 `human`/`cto` 核对） | M 级默认无 `prod` 闸门（若 `team.toml` `[gates].M` 包含 `prod` 则须平台审批） | `agentteam transition <ID> released --by cto --reason "发布完成且上线验证通过"` |
| 8. 关闭归档 | `released` | `cto` | 全量状态历史、发现项、新坑与经验 | `ledger.md`（`agentteam ledger <ID> --write`）、`docs/memory/` 更新 | — | — | `agentteam transition <ID> closed --by cto --reason "台账与经验沉淀完成"` |

---

## 3. M 级特有注意事项

1. **`has_ui = false` 时的 `designing` 状态**：
   - `states.toml` 规定 `defining -> designing` 后 `effects` 会写入 `holder=architect`，但 `contracts.toml` 中 `design` 仅适用于 L 级、`ui-spec` 仅在 `has_ui = true` 时适用。
   - 因此当 M 级且 `has_ui = false` 时，`designing` 阶段无须派单 `architect` 或 `ui`，CTO 确认后直接执行 `agentteam transition <ID> implementing --by cto --reason "M 级无 UI 改动，跳过设计阶段"`。
   - 当 M 级且 `has_ui = true` 时，CTO 进入 `designing` 后直接派单 `ui`（持球人实际为 `ui`）。
2. **M 级 `prd.md` 的接手方**：
   - 依据 `contracts.toml`，M 级 `prd.md` 的接手方为 `qa`、`dev`（代替 L 级的 `architect`），以及 `has_ui = true` 时的 `ui`。
   - 全部接手方在 `handoff/prd--<role>.md` 给出 `verdict = "ready"` 后，CTO 才将 `prd.md` 的 `status` 置为 `approved` 并发起 `agentteam gate request <ID> prd`。
3. **敏感路径触发安全验证**：
   - 若 `sensitive = true`，`status.md` 中 `[verifying].security` 在进入 `verifying` 时会被重置为 `pending`（而非 `na`），CTO 必须派单 `security` 产出 `security.md` 并获 `approved` 后方可进入 `merge_gate`。
4. **回退上游**：
   - 若在 `designing` 或 `implementing` 阶段发现需求遗漏或矛盾，不可私自改需求；CTO 执行 `agentteam transition <ID> defining --by cto --reason "发现需求缺口：<说明>"` 回退给 `pm`，修改 `prd.md` 后必须重走接手验收与 `prd` 闸门，并重做过期的下游制品。
