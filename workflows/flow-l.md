# L 级变更流程（Flow-L）

适用于新子系统、核心架构演进、数据库迁移、鉴权/支付等高风险或跨多域的重大变更。全员参与，走满全部 5 道人工闸门（`has_ui = false` 时跳过 `ui` 闸门）。

- **参与角色**：全员（`cto`、`pm`、`architect`、`ui`、`dev`、`reviewer`、`qa`、`security`、`devops`、`human`）
- **人工闸门**：`prd`（对话）、`adr`（对话）、`ui`（对话，`has_ui = true` 时）、`merge`（平台）、`prod`（平台）
- **特殊机制**：关键技术/风险决策可召开 L 级评审会（见 `workflows/council.md`）；满足条件时实现阶段可按 `design.md` 拆分并行开发（见 `workflows/parallel.md`）。

---

## 1. 流程图

```mermaid
flowchart LR
  T["triaged<br/>(cto)"] -->|"transition defining"| DEF["defining<br/>(pm -> prd.md)"]
  DEF -->|"PRD DoR + prd 闸门<br/>transition designing"| DES["designing<br/>(architect -> design+adr<br/>ui -> ui-spec)"]
  DES -->|"可选: 评审会 council"| DES
  DES -->|"Design/UI DoR + adr/ui 闸门<br/>transition implementing"| IMP["implementing<br/>(dev 串行/并行 -> 代码+impl-notes)"]
  IMP -->|"CI 全绿<br/>transition verifying"| VER["verifying<br/>(reviewer + qa + security 并行)"]
  VER -->|"打回"| IMP
  IMP -->|"设计/契约问题回退"| DES
  IMP -->|"需求问题回退"| DEF
  DES -->|"需求问题回退"| DEF
  VER -->|"全部 approved<br/>transition merge_gate"| MG["merge_gate<br/>(human 平台批 PR)"]
  MG -->|"gate record merge<br/>transition releasing"| REL["releasing<br/>(devops -> release.md<br/>预发演练回滚 + prod 闸门)"]
  REL -->|"gate record prod<br/>transition released"| RD["released<br/>(cto)"]
  RD -->|"ledger + memory 提升<br/>transition closed"| CL["closed"]
```

---

## 2. 逐阶段执行表

| 阶段 | 状态 (`state`) | 持球角色 (`holder`) | 派单输入 | 产出制品与证据 | 接手验收 (DoR) 与试做 | 人工闸门 | 进入下一状态的命令 |
|---|---|---|---|---|---|---|---|
| 1. 分诊 | `triaged` | `cto` | 需求原文、`team.toml`、memory 索引 | `status.md`、`ledger.md`、工作分支 | — | — | `agentteam transition <ID> defining --by cto --reason "L 级分诊完成，派单 PM"` |
| 2. 需求定义 | `defining` | `pm` | 需求原文与澄清、`glossary.md`、历史 PRD（禁看 `src/**`） | `prd.md`（完整 `AC-n`、非目标、权限矩阵、非功能需求、边界异常） | `checklists/ready/prd.md`：并行派 `qa`（三类用例标题）、`architect`（实体/接口/待决清单）、`has_ui=true` 时加 `ui`（页面与状态清单） | **`prd`**（对话审批） | `agentteam transition <ID> designing --by cto --reason "PRD 接手与闸门通过"` |
| 3. 架构与 UI 设计 | `designing` | `architect`（产出接口契约后可并行 `ui`） | `architect`：`prd.md@<hash>`、ADR、`conventions.md`、`pitfalls.md`、代码库；<br/>`ui`：`prd.md@<hash>`、`design.md#接口契约`、设计系统 | `design.md` + `docs/memory/adr/NNNN-<slug>.md`；<br/>`has_ui = true` 时：Penpot 设计稿 + 导出图 `design/` + `ui-spec.md` | `design.md` 走 `checklists/ready/design.md`：并行派 `dev`（任务拆分含文件+AC）、`devops`（部署/迁移/回滚草案）、`security`（数据流与信任边界）；<br/>`ui-spec.md` 走 `checklists/ready/ui-spec.md`：并行派 `dev`（组件映射）、`qa`（界面验收点） | **`adr`**（对话审批）；<br/>**`ui`**（对话审批，`has_ui = true` 时） | `agentteam transition <ID> implementing --by cto --reason "design/ADR 与 UI 接手及闸门全部通过"` |
| 4. 开发实现 | `implementing` | `dev`（可多实例 worktree 并行） | `prd.md@<hash>`、`design.md@<hash>`、`ui-spec.md@<hash>`、`conventions.md`、`pitfalls.md`、写范围 | 代码 + 单测、`impl-notes.md`、`evidence/dev/`（lint/typecheck/test 全绿）；**不得修改 `design.md` 接口契约** | `checklists/ready/code.md`（启动环境、到达被测页面、证据核对） | — | `agentteam transition <ID> verifying --by cto --reason "开发完成、子分支已合回且 CI 全绿"` |
| 5. 三方并行验证 | `verifying` | `reviewer`（并行 `reviewer` + `qa` + `security`） | 按 `contracts.toml` 严格隔离输入（`qa` 禁看代码/diff/`impl-notes`/`design#任务拆分`；`reviewer`/`security` 禁看开发推理） | `review.md`、`test-report.md`、`security.md` 及各自 `evidence/<role>/`（含 SAST/依赖扫描） | 若打回：`dev` 按对应 `checklists/ready/` 试做（修复方案/复现验证） | — | 打回：`agentteam transition <ID> implementing --by cto --reason "验证打回"`；<br/>通过：`agentteam transition <ID> merge_gate --by cto --reason "审查、QA、安全三方均已通过"` |
| 6. 合并闸门 | `merge_gate` | `human` | `gates/merge.md`、PR 链接、三方验证摘要 | `gates/merge.md`（`approver = "platform:<人名>"`） | — | **`merge`**（平台批准合并 PR） | `agentteam transition <ID> releasing --by cto --reason "PR 已在平台批准合并"` |
| 7. 发布与生产闸门 | `releasing` | `devops` | `design.md#迁移方案`、`team.toml`、`review.md`、`test-report.md`、`security.md` | `release.md`（含预发演练回滚证据、数据迁移脚本校验、环境变量名、监控告警）+ `gates/prod.md` | `checklists/ready/release.md`（`human` 核对） | **`prod`**（人在 CI/部署平台亲自触发） | `agentteam transition <ID> released --by cto --reason "生产闸门已批且上线后验证通过"` |
| 8. 关闭归档 | `released` | `cto` | 全量状态历史、发现项、ADR、经验 | `ledger.md`（`agentteam ledger <ID> --write`）、更新 `docs/memory/`（ADR 状态设为 accepted、沉淀新坑与角色经验） | — | — | `agentteam transition <ID> closed --by cto --reason "台账、ADR 归档与经验提升完成"` |

---

## 3. L 级关键控制点

1. **设计阶段的顺序与评审会**：
   - 先由 `architect` 产出 `design.md` 与 `adr`；当 `design.md#接口契约` 稳定后，`ui` 可并行产出 `ui-spec.md`。
   - 若存在高争议架构选型、安全与体验冲突或不可逆迁移方案，CTO 在发起 `adr` 闸门前按 `workflows/council.md` 召开评审会，将汇总表附入 `gates/adr.md`。
2. **契约不可私改**：
   - `implementing` 阶段若 `dev` 发现 `design.md` 的接口契约或数据模型不可实现，**禁止直接修改代码去偏离契约**，必须回传 `blocked`，由 CTO 执行 `agentteam transition <ID> designing --by cto --reason "接口契约需调整"` 回退给 `architect`，重过 `design` 接手验收与 `adr` 闸门。
3. **预发回滚演练**：
   - L 级 `release.md` 必须附带预发环境的迁移与回滚演练证据（命令、退出码、日志保存在 `evidence/devops/`），否则不得发起 `prod` 闸门。
4. **ADR 状态闭环**：
   - 仅在 `adr` 闸门由 `human` 批准后，CTO 才可将 `docs/memory/adr/NNNN-<slug>.md` 的 `status` 设为 `approved`（接受），并在 `status.md` 的 `[links].adrs` 中记录该 ADR 编号。
