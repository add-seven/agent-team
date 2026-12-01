+++
work_item = "BUG-0001"
artifact = "test-report"
author_role = "qa"
status = "approved"
round = 1
inputs = []

[[evidence]]
cmd = "python3 -B .agent-team/kit/scripts/agentteam.py check REQ-0001 --to closed"
exit_code = 0
log = "evidence/qa/onboarding-closeout-final-2647934.log"

[[evidence]]
cmd = "python3 -B .agent-team/kit/scripts/agentteam.py transition REQ-0001 closed --by cto --reason 'isolated QA final 2647934' --dry-run"
exit_code = 0
log = "evidence/qa/onboarding-closeout-final-2647934.log"

[[evidence]]
cmd = "python3 -B .agent-team/kit/scripts/agentteam.py transition REQ-0001 closed --by cto --reason 'isolated QA final 2647934'"
exit_code = 0
log = "evidence/qa/onboarding-closeout-final-2647934.log"
+++

## 结论

通过。候选 `2647934c609fd8c35e99be1a012ec220fa99d144` 的四项独立 CLI 黑盒复验全部通过。原结项缺陷已复验，无新增发现项。

## 测试环境

在具有独立 Git 元数据和状态分支的干净隔离副本运行项目固定 Kit，Python 3.13.0、Git 2.50.1（Apple Git-155）。正向使用真实 `REQ-0001` 的只读状态快照和真实主干候选包含关系，负向的待批、未合入、普通请求均使用合成工作项。所有状态写入限制在隔离副本。

## AC 追溯矩阵

| 复验编号 | 用例 / 场景 | 结果 | 证据 |
|---|---|---|---|
| QA-1 | 真实快照的 onboarding 已批准且原候选已合入。运行恢复、结项检查和干跑，然后实际结项。 | 均退出 0。检查与干跑前后状态 SHA 相同，实际结项后快照和看板均为 `closed`。 | [正向日志](evidence/qa/onboarding-closeout-final-2647934.log) |
| QA-2 | 合成 onboarding 候选已合入隔离主干，审批为待处理。 | 检查与干跑退出 1，提示须批准。状态 SHA 不变。 | [待批日志](evidence/qa/onboarding-closeout-final-2647934.log) |
| QA-3 | 合成 onboarding 已批准，候选未进入目标主干。 | 检查与干跑退出 1，提示候选未合入。状态 SHA 不变。 | [未合入日志](evidence/qa/onboarding-closeout-final-2647934.log) |
| QA-4 | 普通 S/P0 需求在 `triaged` 尝试直接结项。 | 检查与干跑退出 1，未直接结项。状态 SHA 不变。 | [普通请求日志](evidence/qa/onboarding-closeout-final-2647934.log) |

## 缺陷清单

无发现项。

## 未覆盖说明

本轮验证 CLI 结项路径及隔离 Git 状态。真实共享工作项、平台审批、合并和部署均未执行。
