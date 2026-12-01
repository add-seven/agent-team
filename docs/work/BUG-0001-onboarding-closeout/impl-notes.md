+++
work_item = "BUG-0001"
artifact = "impl-notes"
author_role = "dev"
status = "in_review"
round = 1
inputs = []

[[evidence]]
cmd = "python3 -B -m unittest discover -s tests -p test_onboarding_closeout.py -v"
exit_code = 0
log = "evidence/dev/regression-reviewed.log"

[[evidence]]
cmd = "python3 -B .agent-team/kit/scripts/agentteam.py --repo <isolated-repo> check REQ-0001 --to closed"
exit_code = 0
log = "evidence/dev/fixed-kit-reviewed.log"

[[evidence]]
cmd = "python3 -B .agent-team/kit/scripts/agentteam.py --repo <isolated-repo> transition REQ-0001 closed --by cto --reason 已批准且合入"
exit_code = 0
log = "evidence/dev/fixed-kit-reviewed.log"

[[evidence]]
cmd = "python3 -B .agent-team/kit/scripts/agentteam.py --repo <isolated-repo> check REQ-0001 --to closed"
exit_code = 0
log = "evidence/dev/worktree-mode.log"

[[evidence]]
cmd = "python3 -B -m unittest discover -s tests"
exit_code = 0
log = "evidence/dev/unittest-reviewed.log"
+++

## 改动摘要

- 已有存量接入可通过新规则从 `triaged` 结项。规则核验专用工作项类型和人工审批，读取工作分支或清理后保留的结项标签，并确认包含该工作项元数据的候选已进入目标主干。
- 有远端时优先使用 Git 明确配置的主干上游，未配置主干远端时使用 `origin`。没有远端的项目使用明确的本地主干。缺少适用引用或无法证明祖先关系时拒绝结项。
- 普通需求和缺陷继续沿用现有合并、验证及结项规则。专用迁移仍校验台账和发现项，成功后通过状态机记录历史。

## AC 实现映射

| 接入结项要求 | 实现 | 自动化测试 |
|---|---|---|
| 已批准、已合入时正常结项 | `state_cmd.py:_check_onboarding_closeout` 与状态机 `triaged → closed` | `test_approved_onboarding_closes_after_remote_main_contains_candidate` |
| 缺少批准或可信主干包含关系时拒绝 | `state_cmd.py:_check_onboarding_closeout` | `test_merged_onboarding_still_requires_approval`、`test_approved_onboarding_must_be_in_target_history` |
| Fork 使用配置的主干上游，分支清理后读取结项标签 | `state_cmd.py:_check_onboarding_closeout` | `test_explicit_upstream_target_overrides_origin_in_a_fork`、`test_annotated_closeout_tag_survives_work_branch_cleanup` |
| 普通需求与缺陷保留原结项流程 | `state_cmd.py:_check_onboarding_closeout` 的项目和工作项匹配条件 | `test_regular_work_item_cannot_close_via_onboarding` |

## 偏离设计

实现遵循独立接入结项边、正式审批和 Git 证据要求。采用仓库已有的 `wi/<ID>` 结项标签支持已按流程清理工作分支的仓库。配置及固定 Kit 由维护者通过补丁交接。

## 自测证据

| 检查 | 退出码 | 证据 |
|---|---:|---|
| 修复前核心回归应失败 | 1 | [regression-before.log](evidence/dev/regression-before.log) |
| 审查意见回归在第一轮实现上应失败 | 1 | [regression-review-before.log](evidence/dev/regression-review-before.log) |
| 完整候选的六项聚焦回归 | 0 | [regression-reviewed.log](evidence/dev/regression-reviewed.log) |
| 固定 Kit 对隔离仓库执行检查和结项 | 0 | [fixed-kit-reviewed.log](evidence/dev/fixed-kit-reviewed.log) |
| 固定 Kit 验证本地 worktree 存储模式 | 0 | [worktree-mode.log](evidence/dev/worktree-mode.log) |
| 配置的全量测试，52 项通过 | 0 | [unittest-reviewed.log](evidence/dev/unittest-reviewed.log) |

## 遗留事项

应用 [维护者补丁](evidence/dev/human-onboarding-closeout.patch) 才能把源码修复接入状态机及固定 Kit。所有实现验证均在已应用补丁的隔离副本完成。真实接入工作项按正常合并流程更新工具后结项。
