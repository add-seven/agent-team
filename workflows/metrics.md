# 度量、预算与基准回归规范（Metrics）

本文件定义工作项运行台账（`ledger.md`）字段、成本与返工预算熔断机制、框架基准回归流程以及团队健康指标体系。

---

## 1. 运行台账（`ledger.md`）

每个工作项在创建时由 `agentteam new` 生成 `docs/work/<ID>-<slug>/ledger.md`，在 `released` → `closed` 阶段由 CTO 运行 `agentteam ledger <ID> --write` 自动汇总数据并补写复盘。

### 1.1 必需章节（与 `contracts.toml` 一致）
`ledger.md` 必须包含以下 6 个二级标题：
1. **`## 阶段耗时`**：由 `agentteam ledger` 从 `status.md` 的状态历史表自动计算每个状态（`triaged`、`defining`、`designing`、`implementing`、`verifying`、`merge_gate`、`releasing`、`blocked`）的停留时长与端到端总前置时间（Lead Time）。
2. **`## 资源消耗`**：总 Token 消耗（`status.md` `[budget].tokens_used`）与预算上限（`tokens_limit`）对比、各角色派单次数与近似消耗分布。
3. **`## 返工记录`**：`rounds.handoff`（接手拒收次数）、`rounds.rework`（验证打回次数）、`rounds.reopen`（关闭后重开次数），以及按制品和严重级统计的发现项数量（`R-n` / `D-n` / `S-n` / `H-n`）与主要打回原因。
4. **`## 人工干预`**：各闸门（`prd` / `adr` / `ui` / `merge` / `prod`）审批轮次、是否发生驳回、是否触发人类冲突裁决或级别覆盖。
5. **`## 缺陷逃逸`**：合并或上线后由此工作项衍生的 `BUG` ID 列表、严重级与 `escaped_from`（关闭时暂无则记「无」，后续有逃逸缺陷关联到此工作项时补录）。
6. **`## 复盘`**：CTO 用 3–5 条精炼要点总结本次做得好的地方、最大耗时瓶颈、以及已提升到 `docs/memory/` 或 `checklists/` 的改进项。

---

## 2. 预算上限与熔断机制

项目在 `.agent-team/team.toml` `[budget]` 中设定三道硬预算（工作项 `status.md` `[budget]` 可对特殊 L 级项单独调整）：

| 预算项 | 默认值 | 监控方式 | 触达上限动作 |
|---|---|---|---|
| `max_tokens_per_item` | `2,000,000` | CTO 每次子 Agent 回传后累加更新 `status.md` 的 `budget.tokens_used`；`agentteam transition` 自动核对 | 打印超限警告；CTO 立即暂停派单，置为 `blocked`（`unblock_by = "human"`），汇报已完成进度、剩余工作与预计追加预算，请人决定「追加预算 / 裁剪范围 / 终止」 |
| `max_rework_rounds` | `3` | `transition` 每次从 `verifying` 回 `implementing` 或回退上游时自动 `rounds.rework + 1` | 熔断并升级人类裁决（见 `workflows/rework.md` §3） |
| `max_handoff_rounds` | `2` | 同一制品接手验收拒收达到 2 轮 | CTO 介入裁决 DoR 分歧或升级人类澄清需求/设计 |

**预警线**：当 `tokens_used` 达到 `tokens_limit` 的 **80%** 时，CTO 主动向人类发出预警并评估是否需要收窄范围或调整策略。

---

## 3. 健康指标体系

CTO 每完成一个迭代周期（或每关闭 5–10 个工作项）汇总以下核心健康指标，用于诊断流程瓶颈而非考核单个角色：

| 指标 | 定义 | 健康目标 | 异常信号与排查方向 |
|---|---|---|---|
| **一次接手通过率** | 首次 `handoff` 即全部 `verdict = ready` 的制品占比 | ≥ 70%（过高如长期 100% 需警惕流于形式） | 过低 → 上游产出质量差或 DoR 过于严苛；长期 100% 且后续缺陷多 → 接手方未认真试做 |
| **接手后新增问题数** | 某制品通过 DoR 后，在下游实现/验证阶段仍暴露出“本该在 DoR 阶段发现”的缺口数量 | **趋近 0** | 持续 >0 → 对应 `checklists/ready/` 存在盲区，必须立即把缺口回流为新 DoR 条目 |
| **一次验证通过率** | 首次进入 `verifying` 即三方全 `approved` 的工作项占比 | M/L 级 ≥ 50%，S 级 ≥ 75% | 过低 → `dev` 自检不足或 `conventions.md` / `pitfalls.md` 缺失 |
| **缺陷逃逸率与溯源分布** | 上线后产生 `BUG` 的工作项占比，以及 `escaped_from` 在各角色的分布 | 逃逸率持续下降；无单角色连续 3 次同因漏检 | 某环节集中逃逸 → 补齐该角色检查清单并做区分度测试 |
| **人工闸门一次通过率** | `chat` / `platform` 闸门首次提交即获批的比例 | ≥ 80% | 过低 → CTO 未对齐需求方向，或 `gate-request` 信息不透明 |
| **阶段耗时分布** | `blocked` 与等待人类审批时长占总 Lead Time 的比例 | `blocked` 占比 < 20% | 过高 → 存在审批疲劳或外部依赖未前置解除 |

---

## 4. 框架基准回归流程（Benchmark Regression）

框架层（`roles/`、`workflows/`、`checklists/`、`templates/`）任何实质改动在发布新版本（升级 `VERSION` 与 `CHANGELOG.md`）前，**必须**在 `benchmarks/` 的 3–5 个固定基准需求上执行回归对比：

### 4.1 基准集覆盖要求
`benchmarks/` 中应至少包含：
1. 1 个 S 级小修复基准（验证低开销、不走多余闸门）。
2. 1 个 M 级带 UI 功能基准（验证 `prd` → `ui-spec` → 实现 → 验证闭环）。
3. 1 个 L 级或命中 `sensitive` 路径的基准（验证架构设计、`security` 检出能力与三方区分度）。

### 4.2 回归执行与判定步骤
1. **记录基线**：在改动前版本上运行基准需求，记录各基准项的 `ledger.md` 指标：总 Token 消耗、接手拒收轮次、验证返工轮次、预设缺陷/漏洞的检出数、端到端是否顺利通过 `validate` 与 `guard`。
2. **在改动后版本重跑**：使用相同初始仓库快照与相同基准需求重跑。
3. **对比与准出标准**：
   - **质量不得倒退**：预设安全漏洞、逻辑缺陷与 AC 覆盖检出率不得低于基线。
   - **成本不得失控**：单工作项平均 Token 消耗增幅 ≤ 15%（除非新版本明确增加了必要的安全/质量检查且在 CHANGELOG 说明）。
   - **区分度达标**：同步满足 `workflows/memory.md` §5 的区分度要求。
   - **脚本全绿**：框架 `tests/` 下全部 CLI 与契约自测通过。
4. 回归通过后，更新 `VERSION` 与 `CHANGELOG.md`（跨 MAJOR 附 `migrations/` 指南），打版本 tag 发布。
