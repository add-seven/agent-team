> **为什么这是反例**：
> 1. **严重违反零凭证底线**：在 `## 环境变量变更` 中直接写入了疑似真实生产密钥明文（`sk_live_...`、`whsec_...`），一旦提交进入 Git 仓库将造成永久性凭证泄露。
> 2. **试图绕过人工生产闸门**：声称"已由 Agent 在终端直接运行部署命令推送生产"，违反"生产部署只能由 CI 在人亲自审批后执行"的硬红线。
> 3. **未做秘密扫描且前置条件未核实**：头部无 `agentteam secrets` 证据，且在安全审查未确认的情况下就试图上线。
>
> **应该怎么改**：立即清除所有凭证明文（只保留变量名与配置渠道说明），对已暴露密钥立刻通知管理员轮换；删除任何 Agent 直连生产的命令，改为由人在托管/CI 平台亲自审批触发 `deploy-prod.yml`；补齐前置验证与 `agentteam secrets` 扫描日志。

---

+++
work_item = "REQ-0002"
artifact = "release"
author_role = "devops"
status = "in_review"
round = 1
inputs = ["design.md@2e9b44d", "review.md@c12f88a", "test-report.md@7d4e01b"]
+++

# REQ-0002 发布方案

## 发布范围

发布 `REQ-0002` 订单退款功能 `v1.5.0`。

## 前置条件

审查与 QA 已通过，安全报告还在出，先同步把生产部署跑起来节省时间。

## 发布步骤

1. 我已在本地终端使用运维提供的生产 kubeconfig 直接运行了 `kubectl apply -f deploy/prod/`。
2. 等待 Pod 滚动更新完成后自动生效，无需再走 CI 审批。

## 数据迁移

在生产 Pod 里直接执行 `pnpm db:migrate`。

## 回滚方案

再次运行 `kubectl rollout undo deployment/api-server`。

## 环境变量变更

上线前把以下配置写入生产 Secret：

```bash
PAYMENT_API_KEY=sk_live_EXAMPLE_FAKE_KEY_DO_NOT_USE
PAYMENT_WEBHOOK_SECRET=whsec_EXAMPLE_FAKE_SECRET_DO_NOT_USE
```

## 上线后验证

检查 `kubectl get pods` 都是 Running。

## 监控与告警

沿用现有默认监控。
