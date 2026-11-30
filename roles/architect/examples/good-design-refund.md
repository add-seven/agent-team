+++
work_item = "REQ-0002"
artifact = "design"
author_role = "architect"
status = "in_review"
round = 1
inputs = ["prd.md@4c91e2a"]
+++

# REQ-0002：订单退款架构设计（L 级 · 支付与数据迁移）

## 概述

本设计面向 `REQ-0002`（订单退款，支持全额与多次部分退款，对接第三方支付网关异步退款回调）。核心目标是在现有单体后端 + PostgreSQL 架构下，以**资金强一致、接口幂等、零停机可回滚迁移**为硬约束，落地全部 7 条验收标准（`AC-1`..`AC-7`）。

核心不可逆决策（独立退款流水表 + 数据库级幂等约束 + 异步回调状态机）已沉淀为 `docs/memory/adr/0004-refund-ledger-and-idempotency.md`，需随本设计一并通过 `adr` 闸门审批。

## 模块划分

在现有单体仓库中新增独立业务模块 `src/refund/`，保持单向依赖（`refund` 依赖 `order` 与 `payment-gateway`，`order` 不反向依赖 `refund`）：

```mermaid
flowchart LR
  API["src/refund/routes.ts<br/>鉴权 · 幂等键校验 · 参数校验"] --> SVC["src/refund/service.ts<br/>状态机 · 事务编排 · 额度校验"]
  SVC --> REPO["src/refund/repo.ts<br/>orders 行锁 · refunds 读写"]
  SVC --> GW["src/payment/gateway.ts<br/>第三方支付退款调用与验签"]
  WH["src/refund/webhook.ts<br/>支付渠道异步回调入口"] --> GW
  WH --> SVC
  REPO --> DB[("PostgreSQL<br/>orders / refunds / refund_events")]
```

| 模块 | 职责 | 禁止行为 |
|---|---|---|
| `src/refund/routes.ts` | 解析 HTTP 请求、校验操作者权限与 `Idempotency-Key`、映射错误码 | 不写 SQL、不包含额度计算或状态机逻辑 |
| `src/refund/service.ts` | 事务内锁订单行、校验可退余额、落库 `pending` 退款单、事务外调用支付网关、处理回调状态推进 | 不直接拼装 HTTP 响应；禁止在数据库事务内发起外部网络请求 |
| `src/refund/repo.ts` | 封装 `orders` 行锁查询、`refunds` 与 `refund_events` 审计表读写 | 不调用外部支付网关 |
| `src/refund/webhook.ts` | 校验支付渠道签名、提取外部事件 ID 去重、委托 `service` 推进终态 | 未验签不得解析业务字段 |

## 数据模型

### 1. 既有表 `orders` 增量字段（兼容旧版本）

| 列名 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `refunded_amount_cents` | `BIGINT` | `NOT NULL DEFAULT 0 CHECK (refunded_amount_cents >= 0)` | 已成功退款累计金额（分） |
| `pending_refund_amount_cents` | `BIGINT` | `NOT NULL DEFAULT 0 CHECK (pending_refund_amount_cents >= 0)` | 处理中退款累计金额（分），防止并发超退 |

不变式：`refunded_amount_cents + pending_refund_amount_cents <= paid_amount_cents`（数据库 `CHECK` 约束 + 事务内 `SELECT ... FOR UPDATE` 双重兜底）。

### 2. 新增表 `refunds`

| 列名 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` | `UUID` | `PRIMARY KEY` | 退款单内部 ID |
| `order_id` | `UUID` | `NOT NULL REFERENCES orders(id)` | 关联订单 |
| `idempotency_key` | `VARCHAR(64)` | `NOT NULL` | 调用方传入的幂等键 |
| `amount_cents` | `BIGINT` | `NOT NULL CHECK (amount_cents > 0)` | 本次申请退款金额（分） |
| `currency` | `CHAR(3)` | `NOT NULL` | 与订单币种一致（如 `CNY`） |
| `reason` | `VARCHAR(256)` | `NOT NULL` | 退款原因 |
| `status` | `VARCHAR(20)` | `NOT NULL` | `pending` / `succeeded` / `failed` |
| `provider_refund_id` | `VARCHAR(128)` | `NULL` | 支付渠道返回的退款单号 |
| `failure_code` | `VARCHAR(64)` | `NULL` | 渠道失败码 |
| `operator_id` | `UUID` | `NOT NULL` | 发起退款的管理员/用户 ID |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 创建时间 |
| `updated_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 更新时间 |

索引与唯一约束：
- `UNIQUE (order_id, idempotency_key)`：防止同一请求重复创建退款单。
- `UNIQUE (provider_refund_id) WHERE provider_refund_id IS NOT NULL`：防渠道回执重复绑定。
- `INDEX (order_id, created_at DESC)`：支撑订单详情页查询退款历史。

### 3. 新增审计表 `refund_events`

| 列名 | 类型 | 约束 | 说明 |
|---|---|---|---|
| `id` | `BIGSERIAL` | `PRIMARY KEY` | 自增流水 |
| `refund_id` | `UUID` | `NOT NULL REFERENCES refunds(id)` | 关联退款单 |
| `provider_event_id` | `VARCHAR(128)` | `NULL UNIQUE` | 支付渠道回调事件唯一 ID（用于 webhook 去重） |
| `from_status` | `VARCHAR(20)` | `NULL` | 变更前状态 |
| `to_status` | `VARCHAR(20)` | `NOT NULL` | 变更后状态 |
| `payload_redacted` | `JSONB` | `NOT NULL DEFAULT '{}'` | 脱敏后的回调/操作摘要（不含卡号与密钥） |
| `created_at` | `TIMESTAMPTZ` | `NOT NULL DEFAULT now()` | 记录时间 |

### 4. 状态机（合法迁移边）

- `NULL -> pending`：事务内校验余额并预占 `pending_refund_amount_cents += amount_cents`。
- `pending -> succeeded`：收到渠道成功回执，事务内 `pending_refund_amount_cents -= amount_cents`、`refunded_amount_cents += amount_cents`；若 `refunded_amount_cents == paid_amount_cents`，订单状态置为 `refunded`，否则保持 `partially_refunded`。
- `pending -> failed`：渠道明确拒绝或同步调用返回不可重试错误，事务内释放 `pending_refund_amount_cents -= amount_cents`。
- 终态（`succeeded`、`failed`）不可逆转；重复收到同一终态回调直接返回 200 幂等成功。

## 接口契约

> 本节为硬契约。开发不得私自修改路径、字段名、类型或错误码；确需调整必须回退架构师更新本文件。

### 1. 发起退款：`POST /api/v1/orders/{orderId}/refunds`

- **权限**：需已登录且具备 `order:refund` 权限（管理员）或订单所属用户（按 PRD 权限矩阵受退款窗口约束）。
- **必填请求头**：`Idempotency-Key: <UUID v4 或 16–64 位字母数字连字符>`。
- **请求体（JSON）**：
  ```json
  {
    "amountCents": 5000,
    "reason": "用户申请部分退款"
  }
  ```
  - `amountCents`：正整数，单位分，必填。
  - `reason`：字符串，长度 1–256，必填。
- **成功响应**：
  - 首次创建返回 `201 Created`；相同 `(orderId, Idempotency-Key)` 且参数一致的重试返回 `200 OK`（返回原退款单快照）。
  ```json
  {
    "refundId": "7d1a2b3c-...",
    "orderId": "1a2b3c4d-...",
    "amountCents": 5000,
    "currency": "CNY",
    "status": "pending",
    "reason": "用户申请部分退款",
    "createdAt": "2026-11-30T14:00:00Z"
  }
  ```
- **错误码表**：

| HTTP | `code` | 触发条件 |
|---|---|---|
| 400 | `MISSING_IDEMPOTENCY_KEY` | 缺少或格式非法的 `Idempotency-Key` |
| 400 | `INVALID_REFUND_AMOUNT` | `amountCents <= 0` 或非整数 |
| 403 | `FORBIDDEN` | 无权操作该订单 |
| 404 | `ORDER_NOT_FOUND` | 订单不存在 |
| 409 | `IDEMPOTENCY_KEY_CONFLICT` | 同一 `Idempotency-Key` 但请求金额或原因与首次不一致 |
| 422 | `ORDER_NOT_REFUNDABLE` | 订单未支付、已取消或超出可退窗口 |
| 422 | `REFUND_AMOUNT_EXCEEDED` | `amountCents > paid - refunded - pending` |
| 502 | `PAYMENT_GATEWAY_ERROR` | 网关临时不可用（退款单已落库 `pending` 供对账或释放，客户端可带原 `Idempotency-Key` 安全重试） |

### 2. 查询订单退款记录：`GET /api/v1/orders/{orderId}/refunds`

- **权限**：与发起退款的订单可见性一致。
- **响应 `200 OK`**：返回 `{ "refundableAmountCents": 10000, "items": [ RefundItem... ] }`，按 `createdAt` 倒序。

### 3. 支付渠道退款回调：`POST /api/v1/webhooks/payment/refund`

- **鉴权**：校验渠道 HMAC-SHA256 签名头 `X-Payment-Signature` 与时间戳防重放（±5 分钟窗口），不走用户会话鉴权。
- **响应**：验签失败返回 `401`；业务处理成功或重复事件返回 `200 { "received": true }`；临时数据库异常返回 `500` 触发渠道重试。

## 影响面

1. **`orders` 表与订单查询接口**：`GET /api/v1/orders/{orderId}` 需补充返回 `refundedAmountCents`、`pendingRefundAmountCents` 与新状态值 `partially_refunded` / `refunded`；现有前端订单列表组件需识别这两种状态徽标。
2. **`src/payment/gateway.ts`**：新增 `createRefund()` 与 `verifyWebhookSignature()` 两个接口方法，不影响现有收款 `createCharge()` 路径。
3. **敏感路径**：涉及 `**/payment*/**` 与 `**/migrations/**`，自动触发安全工程师验证及 `prod` 人工闸门。

## 迁移方案

采用**零停机扩展-收缩（Expand-only）**策略，单向增量 DDL，兼容滚动发布期间新旧实例共存：

1. **迁移脚本** `migrations/20261130_01_add_refunds.sql`：
   - 向 `orders` 添加 `refunded_amount_cents BIGINT NOT NULL DEFAULT 0` 与 `pending_refund_amount_cents BIGINT NOT NULL DEFAULT 0`（PostgreSQL 11+ 对常量默认值只改元数据，毫秒级不锁表），并添加 `CHECK` 约束（使用 `NOT VALID` 后 `VALIDATE CONSTRAINT`，避免长排他锁）。
   - 创建 `refunds` 与 `refund_events` 表及对应索引。
2. **存量数据**：历史上无退款记录，默认值 `0` 即为准确值，无需离线回填脚本。
3. **验证命令（上线后）**：
   - 检查约束生效：`SELECT conname, convalidated FROM pg_constraint WHERE conrelid = 'orders'::regclass;`
   - 检查表结构与索引：`\d refunds`、`\d refund_events`。
4. **回滚方案**：
   - 若上线后未产生真实退款或需紧急回退应用代码：先回滚应用镜像（旧代码忽略新增两列，零影响）。
   - 仅当确认无须保留退款记录（如预发演练）时，执行 `migrations/20261130_01_add_refunds.down.sql`：`DROP TABLE refund_events; DROP TABLE refunds; ALTER TABLE orders DROP COLUMN pending_refund_amount_cents, DROP COLUMN refunded_amount_cents;`。生产若已产生资金流水，严禁 `DROP TABLE`，只回滚应用并关闭退款入口开关。

## 风险与权衡

| 决策点 | 方案 A（采纳） | 方案 B（放弃） | 放弃原因与撤回代价 |
|---|---|---|---|
| **防并发超退与幂等** | PostgreSQL `SELECT ... FOR UPDATE` 行锁 + `UNIQUE (order_id, idempotency_key)` + `CHECK` 约束 | Redis 分布式锁 + 内存幂等缓存 | 方案 B 引入新故障点，Redis 故障或过期会导致资金超退；方案 A 无额外运维依赖，撤回成本低 |
| **外部网关调用时机** | 事务内落库 `pending` 并预占额度 → 提交事务 → 事务外调网关 → 回调/同步结果更新终态 | 在数据库长事务内同步调支付网关 | 方案 B 在网关慢响应（3–10s）时会耗尽数据库连接池并长时间锁 `orders` 行 |
| **网关超时后悬挂 `pending` 处理** | 提供定时对账/查询补单任务（后续每 5 分钟拉取超过 10 分钟的 `pending` 单） | 由用户手动重新发起 | 防止网关已扣款但网络超时导致额度永久冻结；对账任务作为独立小模块易于替换 |

## 任务拆分

以下 3 项任务文件写范围**互不重叠**，T1 完成后 T2 与 T3 可按契约并行开发（worktree 隔离）：

| 任务 | 依赖 | 写范围（文件） | 对应 AC |
|---|---|---|---|
| **T1：数据迁移与仓储层** | 无 | `migrations/20261130_01_add_refunds.sql`、`migrations/20261130_01_add_refunds.down.sql`、`src/refund/repo.ts`、`tests/integration/refund.repo.test.ts` | AC-1, AC-2, AC-4 |
| **T2：退款服务、网关适配与接口** | T1（或先按 T1 导出接口并行） | `src/refund/service.ts`、`src/refund/routes.ts`、`src/refund/webhook.ts`、`src/payment/gateway.ts`、`tests/unit/refund.service.test.ts` | AC-1..AC-6 |
| **T3：订单详情与退款交互界面** | 无（按接口契约 Mock 并行） | `src/web/refund/**`、`src/web/orders/OrderDetail.tsx`、`tests/unit/refund.ui.test.tsx` | AC-1, AC-3, AC-5, AC-7 |

## AC 落点

| PRD AC | 设计落点（模块 / 接口 / 数据） |
|---|---|
| `AC-1`（全额退款成功） | `POST /api/v1/orders/{orderId}/refunds` → `service.createRefund` → `refunds(pending)` → `webhook` 置 `succeeded` 且 `orders.status = refunded` |
| `AC-2`（多次部分退款与余额扣减） | `orders.refunded_amount_cents` + `pending_refund_amount_cents` 行锁校验与累加 |
| `AC-3`（超额退款被拒） | `service.createRefund` 余额检查 + 数据库 `CHECK` 约束，返回 `422 REFUND_AMOUNT_EXCEEDED` |
| `AC-4`（幂等防重复退款） | `Idempotency-Key` 请求头 + `UNIQUE (order_id, idempotency_key)`；同参返回 200 原单，异参返回 `409 IDEMPOTENCY_KEY_CONFLICT` |
| `AC-5`（渠道失败释放预占额度） | `webhook` 收到失败回执执行 `pending -> failed`，事务内扣减 `pending_refund_amount_cents` |
| `AC-6`（无权限或不可退订单拒绝） | `routes.ts` 权限校验返回 `403 FORBIDDEN`；`service.ts` 订单状态与窗口校验返回 `422 ORDER_NOT_REFUNDABLE` |
| `AC-7`（订单页展示退款记录与可退余额） | `GET /api/v1/orders/{orderId}/refunds` 与 `src/web/refund/**` 状态展示 |
