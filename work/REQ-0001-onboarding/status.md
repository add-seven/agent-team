+++
id = "REQ-0001"
type = "req"
title = "已有项目接入 agent-team"
slug = "onboarding"
tier = "S"
priority = "P0"
state = "blocked"
holder = "cto"
branch = "wi/REQ-0001-onboarding"
has_ui = false
sensitive = false
merge_scope = []
created = "2026-12-01T19:44:44+08:00"
updated = "2026-12-01T19:51:20+08:00"
severity = ""
escaped_from = ""

[verifying]
review = "pending"
qa = "pending"
security = "na"

[rounds]
rework = 0
handoff = 0
reopen = 0

[blocked]
reason = "本地 origin/main 对比中两个既有 CTO 提交触发角色越界，固定 Kit 与规则等 50 个初始化文件仅 human 可提交。"
unblock_by = "human"
since = "2026-12-01T19:51:20+08:00"
resume_to = "triaged"

[links]
bugs = []
debts = []
adrs = []
parent = ""

[budget]
tokens_used = 0
tokens_limit = 2000000
+++

## 状态历史

| 时间 | 从 | 到 | 操作者 | 依据 |
|---|---|---|---|---|
| 2026-12-01T19:44:44+08:00 | — | triaged | cto | 创建工作项 |
| 2026-12-01T19:51:20+08:00 | triaged | blocked | cto | 本地接入基线证据已齐，等待存量 Git 历史判定与初始化文件入库 |
