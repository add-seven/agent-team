+++
work_item = "BUG-0001"
artifact = "bug"
author_role = "qa"
status = "approved"
round = 1
inputs = []
severity = "S2"
priority = "P1"
regression_test = "tests/test_onboarding_closeout.py"
regression_before_exit = 1
regression_after_exit = 0
escaped_from = "none"
verified_by = "qa"

[[evidence]]
cmd = "python3 -B .agent-team/kit/scripts/agentteam.py check REQ-0001 --to closed"
exit_code = 1
log = "evidence/qa/onboarding-closeout-repro.log"

[[evidence]]
cmd = "python3 -B .agent-team/kit/scripts/agentteam.py transition REQ-0001 closed --by cto --reason QA-isolated-reproduction --dry-run"
exit_code = 1
log = "evidence/qa/onboarding-closeout-repro.log"

[[evidence]]
cmd = "git merge-base --is-ancestor 5190535546c4246f8f6d3e57beb1f4993d3b7e4c refs/remotes/origin/main"
exit_code = 0
log = "evidence/qa/req-0001-read-only.log"

[[evidence]]
cmd = "python3 -B .agent-team/kit/scripts/agentteam.py transition REQ-0001 closed --by cto --reason 'isolated QA final 2647934'"
exit_code = 0
log = "evidence/qa/onboarding-closeout-final-2647934.log"
+++

## 现象

存量项目的 onboarding 工作项已获批，接入候选也已合入主干，从初始 `triaged` 执行结项检查时仍被拒绝。本仓库 `REQ-0001` 的工作项历史记录了该失败，随后进入 `blocked`。隔离仓库独立复验同样失败。

## 复现步骤

1. 在独立的临时 Git 仓库中准备与候选相同的 agent-team 0.5.0 Kit 和 `brownfield` 配置，并在 `main` 提交基础配置。以下 `agentteam` 命令使用该隔离仓库内的固定 Kit。
2. 执行 `agentteam new req onboarding --title QA-onboarding-fixture --tier S --priority P0 --no-ui --branch`。在此空工作项仓库中得到 `REQ-0001` 和工作分支 `wi/REQ-0001-onboarding`。
3. 执行 `agentteam gate request REQ-0001 onboarding`，在隔离仓库记录合成批准。提交该工作项的 `meta.toml`，切回临时 `main`，执行 `git merge --no-ff --no-edit wi/REQ-0001-onboarding`，以 `git merge-base --is-ancestor` 验证候选在临时主干历史中。
4. 核对 onboarding 决定为 `approved`、工作项状态为 `triaged`。运行 `agentteam check REQ-0001 --to closed` 和 `agentteam transition REQ-0001 closed --by cto --reason QA-isolated-reproduction --dry-run`。

## 期望

按存量项目接入流程，专门的 onboarding 工作项在人工批准且候选已合入主干后应能通过结项检查。两条检查命令应退出 0，干跑应保留当前状态。正式结项只在满足接入前置条件后执行。[接入流程](../../../workflows/onboarding.md)

## 实际

`check` 输出「当前状态 'triaged' 没有匹配的可用迁移」，退出 1。`transition --dry-run` 输出「不允许的迁移: triaged -> closed（类型 req，级别 S）」，退出 1。隔离状态分支的 Git 引用在干跑前后相同。

## 环境

agent-team 0.5.0，行为基线 `07591afeb247c0f2dfa070bbbe0d14bc2b1a680b`。隔离本地 Git 仓库，Python 3.13.0、Git 2.50.1（Apple Git-155）。批准仅属于合成仓库。实际 `REQ-0001` 和本地远端跟踪引用只读核对。

## 证据

- [隔离仓库复验日志](evidence/qa/onboarding-closeout-repro.log)包含配置来源、构建测试状态的命令与退出码、模拟合入及失败输出。
- [原工作项只读核对](evidence/qa/req-0001-read-only.log)记录 `onboarding=approved`、`blocked` 的状态历史，以及 PR #2 候选提交已包含在本地 `origin/main`。
- [最终候选独立复验](evidence/qa/onboarding-closeout-final-2647934.log)记录候选 `2647934` 在隔离副本实际关闭原工作项快照，及待批、未合入和普通请求三个拒绝场景。共享状态分支前后一致。

## 根因

<!-- 修复阶段由 dev 填写：触发缺陷的根本技术原因与涉及的代码位置。 -->

## 修复方案

<!-- 修复阶段由 dev 填写：采用的修复方式、改动范围及为何不会引入副作用。 -->

## 回归测试

按 CTO 核实的开发回归记录回填 `tests/test_onboarding_closeout.py` 的修复前退出码 1、修复后退出码 0。[修复前](evidence/dev/regression-before.log) · [候选回归](evidence/dev/regression-reviewed.log)

QA 已以正常 CLI 独立复验原缺陷和三项边界，4/4 通过。[独立 QA 报告](test-report.md)

## 漏在哪个环节

现有证据确认原 QA 在真实接入结项时发现缺陷，无法确定更早的漏失角色。回归覆盖采用「已批准且已合入可结项」，并分别检查待批、未合入和普通请求三项拒绝行为。
