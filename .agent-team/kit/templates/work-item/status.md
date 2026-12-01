+++
id = ""
type = "req"                   # req | bug | debt | inc
title = ""
slug = ""
tier = "M"                     # S | M | L（bug/inc 同样定级，决定适用流程）
priority = "P1"                # P0 | P1 | P2 | P3
state = "triaged"
holder = "cto"                 # 当前持球角色 ID，关闭时为 "none"
branch = ""
has_ui = false                 # 是否涉及界面（决定 ui-spec 与 ui 闸门是否适用）
sensitive = false              # 是否命中敏感路径（true 时安全强制介入且至少 M 级）
merge_scope = []                # 启用候选合并门禁时填写，例如 ["src/**", "tests/**"]
created = ""                   # ISO 8601，由 agentteam new 写入
updated = ""                   # ISO 8601，由 agentteam transition 更新
severity = ""                  # 仅 bug：S1 | S2 | S3 | S4
escaped_from = ""              # 仅 bug：关闭时必填，漏在哪个环节（角色 ID 或 "none"）

[verifying]                    # 验证阶段各方进度：pending | in_progress | approved | changes_requested | na
review = "pending"
qa = "pending"
security = "na"

[rounds]                       # 计数器（由 transition 自动递增）
rework = 0
handoff = 0
reopen = 0

[blocked]
reason = ""
unblock_by = ""                # 角色 ID 或 "human"
since = ""
resume_to = ""                 # 解除阻塞后恢复的目标状态（脚本自动写入）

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

<!-- 以下表格只能由 `agentteam transition` 追加，禁止手工编辑。 -->

| 时间 | 从 | 到 | 操作者 | 依据 |
|---|---|---|---|---|
