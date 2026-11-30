# 反例 1：无证据的过度设计（提前分布式化）

## 为什么这是反例、应该怎么改

**错在哪里**：
1. **脱离项目现状与量级证据**：当前是单体应用 + PostgreSQL、峰值 50 QPS 的产品，却为了一个订单退款需求硬拆出独立退款微服务、引入 Kafka、MongoDB 审计库和分布式 Saga 编排器，没有任何性能基准或业务约束支撑。
2. **没有方案 A/B 权衡**：直接把最重、撤回代价最高的分布式架构当成唯一方案，没有对比"在现有单体 + PostgreSQL 内用行锁和唯一索引实现"的简单方案。
3. **制造高运维成本与故障面**：原本一个数据库事务就能保证的余额不变式，被拆成跨服务最终一致性，反而增加了消息丢失、重复消费、对账延迟和部署复杂度。

**应该怎么改**：
- 先核对 PRD 非功能需求（实际 QPS、一致性要求）和现有技术栈（`team.toml [stack]`）。
- 优先选择最小必要复杂度、最容易撤回的方案（现有单体新增模块 + PostgreSQL 行锁与唯一索引）。
- 在 `## 风险与权衡` 与 ADR 中对比简单方案与分布式方案，说明在什么明确的量化阈值（如单表超 5000 万行）触发时再演进，而不是现在就透支复杂度。

---

## 反例本体（错误示范）

```markdown
+++
work_item = "REQ-0002"
artifact = "design"
author_role = "architect"
status = "in_review"
round = 1
inputs = ["prd.md@4c91e2a"]
+++

# REQ-0002：订单退款架构设计

## 概述
为了应对未来可能出现的亿级高并发退款场景，我们借本次需求正式开启微服务化改造，新建独立的 `refund-service`，引入 Kafka 事件总线、Redis 分布式锁、Temporal Saga 编排引擎和 MongoDB 审计库。

## 模块划分
1. `api-gateway`：路由转发。
2. `refund-command-service`：接收退款命令，写入 Kafka `refund.requested` topic。
3. `refund-saga-worker`：消费 Kafka，通过 gRPC 分别调用 `order-service` 和 `payment-service`，利用 Temporal 做分布式事务补偿。
4. `refund-query-service`：基于 CQRS 消费事件投影到 Elasticsearch 供前端查询。

## 数据模型
使用事件溯源（Event Sourcing），不再保存订单已退余额字段，每次查询动态重放所有 `RefundEvent` 聚合根计算余额。

## 风险与权衡
虽然目前日均订单只有 2000 单，但一步到位上事件溯源和微服务可以避免以后重构，架构非常先进。
```
