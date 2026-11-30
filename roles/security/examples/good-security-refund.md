+++
work_item = "REQ-0002"
artifact = "security"
author_role = "security"
status = "approved"
round = 2
inputs = ["prd.md@5a1c80f", "design.md@2e9b44d", "impl-notes.md@8f3a12b"]

[[evidence]]
cmd = "agentteam secrets --range main..HEAD"
exit_code = 0
log = "evidence/security/secrets-r2.log"

[[evidence]]
cmd = "semgrep --config auto --error src/payment src/orders"
exit_code = 0
log = "evidence/security/sast-r2.log"

[[evidence]]
cmd = "pnpm audit --audit-level high"
exit_code = 0
log = "evidence/security/deps-audit-r2.log"

[[findings]]
id = "S-1"
severity = "blocker"
status = "verified"
location = "src/orders/refund.controller.ts:34-48"
summary = "POST /api/orders/:orderId/refund 仅校验登录态，未校验订单归属，存在对象级水平越权（IDOR）"
expected = "查询订单时绑定 user_id（或显式校验客服退款权限），越权请求统一返回 404"
link = ""
cwe = "CWE-639"

[[findings]]
id = "S-2"
severity = "major"
status = "verified"
location = "src/payment/refund.service.ts:61-82"
summary = "退款金额校验与写入退款单不在行锁事务内，并发请求可触发重复退款（TOCTOU 双花）"
expected = "在事务内对 orders 记录加 SELECT ... FOR UPDATE 并校验唯一幂等键 (order_id, idempotency_key)"
link = ""
cwe = "CWE-362"

[[findings]]
id = "S-3"
severity = "minor"
status = "deferred"
location = "src/payment/webhook.controller.ts:27"
summary = "Webhook 验签失败日志未记录来源 IP，后续排查伪造探测不便"
expected = "在验签失败审计日志中补充脱敏后的客户端 IP 与 User-Agent"
link = "DEBT-0004"
cwe = "CWE-778"
+++

# REQ-0002 订单退款安全审查报告（第 2 轮）

## 结论

**通过（approved）**。

本工作项为 L 级且命中敏感路径 `**/payment*/**`、`**/migrations/**`。第 2 轮复核确认：
- 第 1 轮拦截的 `S-1`（blocker，CWE-639 水平越权）与 `S-2`（major，CWE-362 并发重复退款）均已在代码中彻底修复，复审通过（`verified`）。
- 秘密扫描、SAST 与依赖高危漏洞审计全部退出码 0，无新增告警。
- `S-3`（minor，审计日志补充来源 IP）已关联 `DEBT-0004` 并标记为 `deferred`。

## 威胁模型

### 保护资产

1. 资金安全：已支付订单的可退余额（防止超额退款、重复退款）。
2. 支付渠道凭证：支付网关 API Key 与 Webhook 验签密钥（环境变量注入，禁止入库或打日志）。
3. 交易审计链路：退款申请人、审批/触发时间、退款金额与渠道流水号。

### 数据流与信任边界

```text
[不可信外部: 浏览器/客户端]
    │  POST /api/orders/:orderId/refund (JWT + Idempotency-Key + amount)
    ▼  === 信任边界 1: 认证 + 对象级鉴权 + 参数校验 ===
[API 服务: refund.controller.ts → refund.service.ts]
    │  事务行锁 SELECT ... FOR UPDATE + 幂等唯一约束
    ▼  === 信任边界 2: 内部数据库与迁移表 ===
[PostgreSQL: orders, refunds, refund_audit_logs]
    │  HTTPS + 环境变量密钥 + 幂等键
    ▼  === 信任边界 3: 第三方支付网关 ===
[支付网关] ── Webhook (HMAC-SHA256 + Timestamp) ──▶ === 信任边界 4: 恒定时间验签 + 5分钟防重放 ===
```

### 重点威胁评估（STRIDE）

| 威胁类型 | 场景 | 防护核验结论 |
|---|---|---|
| 提权 / 越权（E） | 普通用户传入他人 `orderId` 发起退款 | 第 1 轮暴露 `S-1`，第 2 轮已增加 `user_id` 绑定与 RBAC 校验（通过） |
| 篡改 / 竞态（T） | 并发发起 2 笔退款请求或篡改负数/超额金额 | 第 1 轮暴露 `S-2`，第 2 轮已加行锁、数据库 `CHECK (amount > 0)` 与唯一幂等键（通过） |
| 假冒（S） | 外部伪造支付网关退款成功 Webhook | 已使用 `crypto.timingSafeEqual` 校验 HMAC-SHA256，拒绝超过 300s 的旧时间戳并按 `event_id` 去重（通过） |
| 信息泄露（I） | 退款失败日志泄露支付网关密钥或完整银行卡信息 | 日志仅记录 `orderId`、`refundId`、`gatewayErrorCode`，未打印凭证与请求头（通过） |
| 抵赖（R） | 无法追溯谁在何时发起了退款 | 已写入 `refund_audit_logs`（`actor_id`、`actor_role`、`order_id`、`amount`、`created_at`）（通过） |

## 发现清单

### S-1（blocker，CWE-639，已验证 `verified`）

- **位置**：`src/orders/refund.controller.ts:34-48`
- **威胁场景**：已登录攻击者只需遍历或猜解 `orderId`，即可调用 `POST /api/orders/:orderId/refund` 为其他用户的已支付订单发起全额退款。
- **修复要求**：普通用户仅可查询 `user_id = req.user.id` 的订单；客服角色需校验 `refund:any` 权限；无权限统一返回 404 避免暴露订单存在性。
- **第 2 轮复核**：已确认 `refund.service.ts:29-41` 按角色严格附加 `user_id` 条件，无匹配抛出 `NotFoundError`（HTTP 404），对应权限单测已覆盖。状态更新为 `verified`。

### S-2（major，CWE-362，已验证 `verified`）

- **位置**：`src/payment/refund.service.ts:61-82`
- **威胁场景**：攻击者在毫秒级并发发送 2 个相同金额的退款请求，两次查询均看到 `refundable_amount >= request.amount`，导致向支付网关发起两次退款造成资金损失。
- **修复要求**：在数据库事务中对目标订单执行 `SELECT ... FOR UPDATE`，并在 `refunds` 表迁移中新增 `UNIQUE (order_id, idempotency_key)` 与 `CHECK (amount > 0)` 约束。
- **第 2 轮复核**：已确认迁移文件 `migrations/20261130_add_refunds.sql` 含唯一约束与金额正数检查，服务层已使用行锁事务，前端交互无额外负担。状态更新为 `verified`。

### S-3（minor，CWE-778，已延期 `deferred` → `DEBT-0004`）

- **位置**：`src/payment/webhook.controller.ts:27`
- **说明**：Webhook 验签失败时当前仅记录 `event_id` 与错误码，未记录脱敏来源 IP。不影响防护生效，已建 `DEBT-0004` 后续完善。

## 扫描证据

| 检查项 | 命令 | 退出码 | 日志 | 结论 |
|---|---|---|---|---|
| 密钥扫描 | `agentteam secrets --range main..HEAD` | 0 | `evidence/security/secrets-r2.log` | 无硬编码密钥或 `.env` 入库 |
| SAST 静态分析 | `semgrep --config auto --error src/payment src/orders` | 0 | `evidence/security/sast-r2.log` | 0 新增告警（已对照 `.agent-team/baseline/`） |
| 依赖高危审计 | `pnpm audit --audit-level high` | 0 | `evidence/security/deps-audit-r2.log` | 0 高危/严重漏洞 |

## 风险接受

本工作项无高危或严重遗留风险需要人工签署风险接受。
