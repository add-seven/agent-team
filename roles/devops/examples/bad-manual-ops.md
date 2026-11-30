> **为什么这是反例**：
> 1. **依赖手动运维与不可重复操作**：发布步骤要求人工 SSH 到生产服务器手动 `git pull`、手敲 SQL 和手动重启进程，没有任何 CI 审批流水线与审计记录。
> 2. **破坏性迁移且完全无法回滚**：上线直接执行 `ALTER TABLE orders DROP COLUMN old_pay_info`，既会锁表又导致旧版本回滚必崩；`## 回滚方案` 只写了一句空话，没有回滚版本号、步骤和演练日志。
> 3. **零验证与零监控**：没有上线后健康检查命令，也没有具体的监控指标与告警阈值；头部缺少演练证据。
>
> **应该怎么改**：全部改为通过 CI 流水线并由人在平台审批执行；数据库迁移改为向后兼容（expand-only），并在隔离/预发环境演练回滚并附上日志；补充明确的上线后冒烟检查与量化监控告警阈值。

---

+++
work_item = "REQ-0002"
artifact = "release"
author_role = "devops"
status = "in_review"
round = 1
inputs = ["design.md@2e9b44d"]
+++

# REQ-0002 发布方案

## 发布范围

上线订单退款功能。

## 前置条件

开发说代码已经合并好了，应该可以直接发。

## 发布步骤

1. SSH 登录到生产服务器 `prod-app-01`。
2. `cd /srv/app && git pull origin main && pnpm install && pnpm build`。
3. 手动连接生产数据库执行 `migrations/20261130_add_refunds.sql`。
4. 执行 `pm2 restart all` 重启服务。

## 数据迁移

直接运行 SQL 文件，同时顺手执行 `ALTER TABLE orders DROP COLUMN old_pay_info;` 清理旧字段。

## 回滚方案

如果上线后发现报错，再 SSH 上去 `git checkout HEAD~1` 重启一下就行，数据库表手动删掉。

## 环境变量变更

需要改一下线上的 `.env` 文件，加上支付相关配置。

## 上线后验证

打开网站看一眼能不能访问，问问客服有没有用户报错。

## 监控与告警

注意盯着服务器日志看半小时。
