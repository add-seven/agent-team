# 变更分级规则（S / M / L）

本文件定义工作项（`req` / `bug` / `debt` / `inc`）的分级标准、敏感路径升级规则、人工覆盖机制与判例。分级决定参与角色、必需制品、接手验收范围与人工闸门。

> 权威配置：各级别启用的闸门由 `.agent-team/team.toml` 的 `[gates]` 定义，各制品适用级别由 `workflows/contracts.toml` 的 `tiers` / `also_when` / `only_when` 定义。

---

## 1. 分级总表

| 级别 | 定位 | 典型判定标准 | 参与角色 | 必需制品 | 人工闸门（默认） |
|---|---|---|---|---|---|
| **S** | 小改动 | 文案调整、样式微调、配置更新、局部 bug 修复；不改接口契约与数据模型；预计改动文件数 ≤ `team.toml` `[tiering].s_max_files`（默认 3 个，不含测试与文档） | `cto` `dev` `reviewer` `qa` | `status` `impl-notes` `review` `test-report` `ledger` | `merge` |
| **M** | 标准功能 | 新功能、新页面、新接口、跨模块缺陷修复；不改核心架构与数据库底层模型；无不可逆技术选型 | S 级角色 + `pm` +（`has_ui = true` 时 `ui`）+ `devops` | S 级制品 + `prd` +（`has_ui = true` 时 `ui-spec`）+ `release` | `prd`、`ui`（`has_ui = true` 时）、`merge` |
| **L** | 重大变更 | 新子系统、核心架构演进、数据库结构迁移、跨服务契约变更、鉴权/权限体系调整、支付/资金链路、高风险重构 | 全员（`cto` `pm` `architect` `ui` `dev` `reviewer` `qa` `security` `devops`） | M 级制品 + `design` + `adr` + `security` | `prd`、`adr`、`ui`（`has_ui = true` 时）、`merge`、`prod` |

说明：
- `has_ui = false` 时，M/L 级跳过 `ui-spec` 与 `ui` 闸门（`contracts.toml` 中 `only_when = ["has_ui"]`）。
- 即使处于 M 级，若改动涉及数据库迁移或需要 `release.md` 走生产变更，`cto` 可按需启用 `prod` 闸门或直接升为 L 级。

---

## 2. 判定规则（就高不就低）

CTO 在分诊阶段按以下维度逐项评估，**命中任意一条更高级别条件即按更高级别定级**：

1. **架构与数据模型**：
   - 涉及表结构变更/数据迁移、新增存储引擎/中间件、改变核心模块边界或通信协议 → **L**。
   - 新增或修改对外/跨模块 API 字段，但不改底层架构 → **M**。
   - 不改接口契约、不改数据结构 → **S**。
2. **改动范围**：
   - 跨越多个业务域或需要并行拆分子任务 → **L**。
   - 改动 > `s_max_files`（默认 3 个源码文件），或新增页面/交互流程 → **M**。
   - 改动 ≤ `s_max_files` 且语义清晰、无需求歧义 → **S**。
3. **需求清晰度**：
   - 需要 PM 澄清用户场景、非目标、权限矩阵与完整 `AC-n` → 至少 **M**（S 级不产出 `prd.md`）。
4. **回滚成本**：
   - 发布后无法通过简单 `git revert` / 重部署恢复（如不可逆迁移、外部协议变更） → **L**。

---

## 3. 敏感路径自动升级

项目在 `.agent-team/team.toml` 的 `[paths].sensitive` 中维护敏感路径 glob 列表（默认涵盖 `**/auth/**`、`**/migrations/**`、`**/payment*/**`、`infra/**`、`.github/workflows/**`、`**/*secret*`、`**/*permission*`）。

**硬规则**：
1. 只要工作项预计改动（或在实现/审查阶段实际改动）命中任意一条 `sensitive` 路径：
   - `status.md` 必须标记 `sensitive = true`。
   - `security` 角色**强制介入**（`contracts.toml` 中 `[artifacts.security]` 配置了 `also_when = ["sensitive"]`）。
   - 级别为 S 的工作项**至少升级为 M**；若同时涉及鉴权体系重构、资金链路或数据迁移，升级为 **L**。
2. 升级发生在执行中途（例如 S 级开发时发现必须改 `**/auth/**`）：
   - `dev` 立即停止并回传 `status: blocked`，说明命中了敏感路径。
   - `cto` 更新 `status.md` 的 `sensitive = true` 与 `tier`（如 S → M），记录原因到状态历史或 `status.md`，并按新级别补齐缺失阶段（如补派 `security` 验证；若升 M 且存在需求歧义则回退补 `prd.md`）。

---

## 4. 人工覆盖机制

- **定级权归属**：CTO 在分诊时给出建议级别与依据；**人类（`human`）拥有最终覆盖权**，可随时要求升档或降档。
- **升档**（如 S → M、M → L）：无条件生效。CTO 更新 `status.md` 的 `tier`，并按目标级别补齐对应制品与闸门。
- **降档**（如 L → M、M → S）：
  - 允许人工降档以节省成本，但 CTO 必须在对话中明确列出**被跳过的闸门与风险**（例如跳过 `design`/`adr` 意味着无架构审查，跳过 `prd` 意味着无完整 AC 矩阵）。
  - **不可降档的底线**：命中 `[paths].sensitive` 时的 `security` 介入与 `merge` 平台闸门**不可通过降档取消**；若人坚持跳过安全检查，必须走 `security.md` 的「风险接受」流程显式留痕，而非把 `sensitive` 改为 `false`。
- **留痕方式**：所有人工覆盖均在 `status.md` 的状态历史或 `gates/` 依据中注明 `human 覆盖级别：原级 -> 新级（理由）`。

---

## 5. 定级判例

| 编号 | 需求/问题场景 | 判定级别 | `has_ui` | `sensitive` | 理由 |
|---|---|---|---|---|---|
| T-01 | 修复订单列表页错别字，改 1 个前端文案文件 | **S** | `true`（S 级不出 `ui-spec`） | `false` | 单文件文案修正，无接口/模型变化，无需求歧义 |
| T-02 | 调整定时任务重试间隔配置（改 1 个配置文件） | **S** | `false` | `false` | 局部配置改动，≤3 文件，不涉及敏感路径 |
| T-03 | 修复登录 Token 过期校验逻辑的 2 行 Bug（改 `src/auth/jwt.ts`） | **M** | `false` | `true` | 虽仅改 1 文件，但命中 `**/auth/**` 敏感路径，强制 `sensitive = true` 且至少升为 M，必须经过 `security` 审查 |
| T-04 | 新增「导出订单为 CSV」按钮与后端导出接口（已有订单表，不改表结构） | **M** | `true` | `false` | 新功能 + 新界面交互，需 PM 明确导出字段、权限与大数据量异常，需 UI 出按钮与加载/错误状态，但不改核心架构 |
| T-05 | 为后台管理新增只读统计接口（无前端改动，不改表结构，改 4 个后端文件） | **M** | `false` | `false` | 新接口且超过 3 文件，需 PM 明确口径与权限矩阵；因 `has_ui = false`，跳过 `ui-spec` 与 `ui` 闸门 |
| T-06 | 引入 RBAC 细粒度权限系统（新增角色/权限表迁移 + 中间件 + 前端权限管理页） | **L** | `true` | `true` | 涉及核心鉴权架构、数据库迁移与敏感路径，必须产出 `design.md`、`adr`、`ui-spec.md`、`security.md` 并过全部 5 道闸门 |
| T-07 | 将单机本地缓存替换为 Redis 集群（无界面改动） | **L** | `false` | `false` | 引入新基础设施与架构变更，涉及不可逆部署与回滚方案，必须经过 `architect`（ADR）与 `devops`（`release.md` + `prod` 闸门） |
| T-08 | 在支付回调中增加幂等校验（改 `src/payment/webhook.ts` 并加唯一索引迁移） | **L** | `false` | `true` | 同时命中 `**/payment*/**` 与 `**/migrations/**`，涉及资金链路与数据迁移，定为 L 级 |
