+++
work_item = "REQ-0002"
artifact = "release"
author_role = "devops"
status = "in_review"
round = 1
inputs = ["design.md@2e9b44d", "review.md@c12f88a", "test-report.md@7d4e01b", "security.md@9a6c33e"]

[[evidence]]
cmd = "docker compose -f compose.staging.yml up -d --wait && pnpm --filter db migrate:up && ./scripts/verify-rollback.sh"
exit_code = 0
log = "evidence/devops/migration-rollback-r1.log"

[[evidence]]
cmd = "agentteam secrets --range main..HEAD"
exit_code = 0
log = "evidence/devops/secrets-r1.log"
+++

# REQ-0002 订单退款发布方案

## 发布范围

- **工作项**：`REQ-0002`（订单退款，L 级，含支付网关集成与数据库迁移）
- **拟发布版本**：`v1.5.0`（对应 `main` 合并提交 `a4f912c`，基准回滚版本 `v1.4.2`）
- **影响服务**：
  - `api-server`（新增 `POST /api/orders/:orderId/refund`、`POST /api/webhooks/payment`）
  - `web-app`（订单详情页新增退款入口与状态展示）
  - PostgreSQL 主库（新增 `refunds`、`refund_audit_logs` 两张表）
- **预期停机时间**：零停机（迁移为 expand-only 纯新增表，完全向后兼容 `v1.4.2`）。

## 前置条件

| 检查项 | 状态 | 依据 |
|---|---|---|
| 代码审查通过 | 已满足 | `review.md@c12f88a`（`status = approved`） |
| QA 黑盒验收通过 | 已满足 | `test-report.md@7d4e01b`（`status = approved`） |
| 安全审查通过 | 已满足 | `security.md@9a6c33e`（`status = approved`，S-1/S-2 均已 verified） |
| 合并闸门已批 | 已满足 | `gates/merge.md`（人已在托管平台批准合并至 `main`） |
| 主干 CI 全绿 | 已满足 | GitHub Actions `ci.yml` + `agent-guard.yml` 全部通过 |
| 预发迁移与回滚演练 | 已满足 | `evidence/devops/migration-rollback-r1.log`（退出码 0） |
| 生产环境变量就绪 | 待管理员确认 | 见 `## 环境变量变更`，须在触发生产部署前完成配置 |

## 发布步骤

> **重要**：所有生产操作仅通过 GitHub Actions 执行，**禁止**任何人员或 Agent 手动 SSH 登录生产节点。

1. **管理员核对密钥配置**：项目管理员确认 GitHub Actions Environment `production` 中已配置本方案列出的全部新增环境变量。
2. **触发生产发布工作流**：由 CTO 发起 `prod` 平台闸门后，**人在 GitHub Actions 中手动审批 `deploy-prod.yml` 的 `production` 环境门禁**，输入参数 `tag = v1.5.0`。
3. **CI 自动执行以下阶段**：
   - 阶段 1（迁移前快照）：调用托管数据库自动快照接口创建 `pre-v1.5.0` 快照。
   - 阶段 2（数据库迁移）：执行幂等迁移任务 `pnpm --filter db migrate:up`（仅执行 `20261130_add_refunds.sql`）。
   - 阶段 3（灰度发布）：先更新 20% `api-server` 副本，等待 `/healthz` 与 `/readyz` 连续 3 次返回 200 且 3 分钟内 5xx 率 < 0.1%。
   - 阶段 4（全量滚动）：滚动更新剩余 80% `api-server` 与 `web-app` 副本。
4. **执行上线后验证**：按 `## 上线后验证` 完成冒烟核验，并持续观测 30 分钟。

## 数据迁移

- **迁移脚本**：`migrations/20261130_add_refunds.sql`
- **变更内容**：
  - 新建表 `refunds`（含主键 `id`、外键 `order_id`、`CHECK (amount > 0)`、`UNIQUE (order_id, idempotency_key)`）
  - 新建表 `refund_audit_logs`（只追加审计表）
  - 不修改、不删除任何既有 `orders` 表列，不触发大表锁表。
- **兼容性**：完全向后兼容 `v1.4.2`（expand-only）。
- **预发演练结果**：在预发镜像库执行迁移耗时 0.4 秒，随后将应用回退至 `v1.4.2` 运行订单查询与下单冒烟测试全部通过（日志：`evidence/devops/migration-rollback-r1.log`，退出码 0）。

## 回滚方案

- **触发条件**（满足任一项立即回滚）：
  - 发布后 30 分钟内全局 5xx 错误率 > 0.5% 持续 3 分钟；
  - 退款接口 5xx 率 > 1% 或支付网关 Webhook 验签失败异常激增；
  - 出现资金金额不一致或越权告警。
- **应用回滚步骤**（预计耗时 ≤ 3 分钟）：
  1. 人在 GitHub Actions 触发 `deploy-prod.yml`，指定 `tag = v1.4.2`、`skip_migrations = true`，并在 `production` 环境门禁点击 **Approve**。
  2. CI 将 `api-server` 与 `web-app` 镜像回退至 `v1.4.2`，并校验 `/healthz` 恢复 200。
- **数据库回滚策略**：
  - 因 `20261130_add_refunds.sql` 为纯新增表，**回滚应用时无需执行 `DROP TABLE`**，保留已产生的退款与审计记录以便财务对账，避免二次数据丢失。
  - 若需彻底回退库结构，须在确认无生产退款记录后另行创建变更单审批执行。

## 环境变量变更

> 仅列出变量名与配置要求，**绝不包含任何明文值**。

| 变量名 | 变更类型 | 适用服务 | 必填 | 用途说明 | 配置渠道 |
|---|---|---|---|---|---|
| `PAYMENT_API_BASE_URL` | 新增 | `api-server` | 是 | 支付网关生产 API 地址（HTTPS） | GitHub Environment `production` Variables |
| `PAYMENT_API_KEY` | 新增 | `api-server` | 是 | 支付网关服务端鉴权密钥 | GitHub Environment `production` Secrets |
| `PAYMENT_WEBHOOK_SECRET` | 新增 | `api-server` | 是 | 支付网关异步回调 HMAC-SHA256 验签密钥 | GitHub Environment `production` Secrets |
| `REFUND_MAX_WINDOW_DAYS` | 新增 | `api-server` | 否 | 允许自助退款的天数上限，默认 `30` | GitHub Environment `production` Variables |

## 上线后验证

1. **基础健康检查**：`GET https://<prod-domain>/healthz` 与 `/readyz` 返回 HTTP `200`，响应字段 `version == "v1.5.0"`。
2. **存量主链路冒烟**：使用生产只读巡检账号访问订单列表与订单详情页，确认返回 `200` 且无前端控制台报错。
3. **退款链路安全验证**：使用内部测试商户的 0.01 元测试订单发起 1 笔全额退款，确认：
   - 返回 HTTP `202`/`200` 且幂等重试返回同一退款单；
   - 支付网关 Webhook 回调验签通过，订单状态更新为 `REFUNDED`；
   - `refund_audit_logs` 写入完整审计记录，且应用日志中无 `PAYMENT_API_KEY` 或 `PAYMENT_WEBHOOK_SECRET` 泄露。

## 监控与告警

| 指标 | 正常基线 | 告警阈值 | 观测窗口 | 通知渠道 |
|---|---|---|---|---|
| 全局 HTTP 5xx 比例 | < 0.05% | > 0.5% 持续 3 分钟 | 上线后持续 30 分钟重点值守 | 生产值班群（P1） |
| `POST /api/orders/*/refund` P99 延迟 | < 800ms | > 2000ms 持续 5 分钟 | 持续 | 生产值班群（P2） |
| `POST /api/webhooks/payment` 验签失败率 | < 0.1% | > 5% 或 5 分钟内 > 20 次 | 持续 | 安全与值班群（P1） |
| 数据库主库连接池使用率 | < 60% | > 85% 持续 3 分钟 | 上线后 30 分钟 | 生产值班群（P2） |
| 退款任务失败/死信队列积压 | 0 | > 0 持续 5 分钟 | 持续 | 生产值班群（P1） |
