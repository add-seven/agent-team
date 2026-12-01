+++
work_item = ""
artifact = "gate"
author_role = "cto"
gate = ""                      # prd | adr | ui | merge | prod | onboarding | bootstrap
decision = "pending"           # pending | approved | rejected
approver = ""                  # 人的名字；merge / prod 闸门必须以 "platform:" 开头，如 "platform:alice"
quote = ""                     # 人在对话或平台中的原话（批准/驳回 + 理由）
decided_at = ""                # ISO 8601，由 agentteam gate record 写入
artifacts = []                 # 被审批制品及短 hash，如 ["prd.md@a1b2c3d"]
status = "in_review"           # draft | in_review | approved | changes_requested
round = 1
inputs = []
+++

## 结论摘要

<!-- 一段话交代：本次请求通过哪道闸门、工作项当前进展、是否全部满足前置校验与下游接手验收，以及需要人类做什么（chat 闸门：在对话中回复「批准/驳回 + 理由」；platform 闸门：前往代码托管平台亲自批准 PR 或触发生产部署）。 -->

## 关键决策

<!-- 提炼本次制品中最需要人类拍板的 2–5 个核心决策点（如范围取舍、架构选型、交互方案、权限或发布策略），附推荐选项。 -->

## 风险

<!-- 列出已知风险、未覆盖范围、被 deferred 的发现项及缓解措施；若存在争议或评审会分歧，附上各角色立场链接。 -->

## 证据

<!-- 列出被审批制品版本链接、下游接手记录（handoff/*）结论、CI / 测试 / 安全扫描证据路径与 `agentteam validate` 结果。 -->

## 审批记录

<!-- 由 `agentteam gate record` 写入后同步摘要：审批人、决定（approved / rejected）、时间与原话引用；如驳回，注明返工要求。 -->
