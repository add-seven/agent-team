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
updated = "2026-12-01T20:53:37+08:00"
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
reason = "agent-team 0.5.0 未配置 onboarding 已批准且已合入后的结项迁移，triaged -> closed 干跑退出 1。"
unblock_by = "cto"
since = "2026-12-01T20:53:37+08:00"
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
| 2026-12-01T20:51:23+08:00 | blocked | triaged | cto | 核实 GitHub PR #2 已合入 origin/main 07591af，初始化文件已入库，两笔历史提交均已进入主干，主干 CI 通过 |
| 2026-12-01T20:53:37+08:00 | triaged | blocked | cto | onboarding 已获批且 PR #2 已合入，结项干跑被状态机拒绝 |
