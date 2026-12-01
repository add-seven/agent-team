+++
work_item = "BUG-0001"
artifact = "review"
author_role = "reviewer"
status = "approved"
round = 2
inputs = ["impl-notes.md@0b0e723"]

[[findings]]
id = "R-1"
severity = "major"
status = "verified"
location = "scripts/lib/state_cmd.py:109"
summary = "首轮在 fork 工作区优先检查 origin，忽略显式主干上游。"
expected = "显式配置上游时按该远端及其目标分支核验合入历史。"

[[findings]]
id = "R-2"
severity = "major"
status = "verified"
location = "scripts/lib/state_cmd.py:120"
summary = "首轮仅解析本地工作分支，标准合入清理后仍无法结项。"
expected = "已清理工作分支时支持结项标签，并保留元数据与主干祖先检查。"

[[evidence]]
cmd = "python3 -B .agent-team/kit/scripts/agentteam.py doctor"
exit_code = 0
log = "evidence/reviewer/candidate-r1.log"

[[evidence]]
cmd = "python3 -B -m unittest discover -s tests"
exit_code = 0
log = "evidence/reviewer/unittest-r1.log"
+++

## 结论

审查通过。前轮两项 major 均已在提交候选中修复，独立全量测试 52 项通过，开放的 blocker、major、minor、question 均为 0。

## 审查范围

- 基线 `07591af`，候选 `2647934c609fd8c35e99be1a012ec220fa99d144`。
- 核心差异为 `scripts/lib/state_cmd.py`、`workflows/states.toml`、两份对应的固定 Kit 文件及 `tests/test_onboarding_closeout.py`。人工提交仅包含源状态配置与两份 Kit 文件。
- 对照专用存量接入的结项要求、审批记录身份、候选进入目标主干的证据及普通工作项与发布的既有状态迁移。工作项文档和角色日志提交只核对范围，独立审查不采用 QA 验收结果。

## 问题清单

- R-1 已验证。先读取主干的 `branch.<base>.remote` 和 `branch.<base>.merge`，测试分别验证 fork 的 origin 含候选而 upstream 不含时拒绝、upstream 更新后通过。
- R-2 已验证。工作分支清理后解析 `wi/<ID>` 标签至提交，并继续匹配工作项元数据和主干祖先关系。回归验证 annotated tag 与删分支路径可结项。
- 远端核验使用本地已获取的追踪引用，调用前需要更新目标主干引用。缺少所需引用时返回失败。

## 检查清单结论

| 清单项 | 结论 | 依据 |
|---|---|---|
| CR-01 | pass | 专用存量接入同时核验批准与合入，普通需求和缺陷保持原门槛。 |
| CR-02 | pass | 使用现有状态、审批与 Git 元数据，普通合并和发布的配置边及 API 参数未修改。 |
| CR-03 | pass | 提交差异限结项逻辑、对应 Kit、聚焦回归及工作项材料。 |
| CR-04 | pass | 缺审批、缺候选引用、缺目标主干及无效元数据均拒绝。 |
| CR-05 | pass | Git 调用按退出码判定，审批头或提交元数据解析失败返回检查失败。 |
| CR-06 | pass | Git 检查按解析出的固定提交执行，状态写入仍由现有迁移和状态存储流程完成。 |
| CR-07 | na | 未增加时间计算、金额、分页或编码转换。 |
| CR-08 | pass | 仅增加一个专用前置检查，继续复用现有迁移器。 |
| CR-09 | pass | 两份状态配置及源码与 Kit 运行脚本逐字节相同。 |
| CR-10 | pass | 既有批准记录字段可沿用，工作树模式保留已提交的状态文件读取方式。 |
| CR-11 | pass | 新回归断言获批结项、未合入、未批、显式 upstream 和删分支后的标签行为，并覆盖普通需求和缺陷。 |
| CR-12 | pass | 修前日志记录结项检查缺少迁移，新增用例确认修复后实际写入 closed。 |
| CR-13 | pass | 配置的全量测试独立运行 52 项，退出码 0。lint 和 typecheck 未配置。 |
| CR-14 | pass | Git 对象与配置按次读取，无新增数据轮询或网络访问。 |
| CR-15 | pass | 使用 Python 标准库及现有 Git 调用，不增加依赖或配置。 |
| CR-16 | pass | Git 参数数组传入，精确引用读取，祖先与对象检查禁用替换对象。 |
