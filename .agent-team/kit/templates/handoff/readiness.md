+++
work_item = ""
artifact = "handoff"
author_role = ""               # 接手方角色 ID
target = ""                    # 被验收的制品 ID（如 prd | design | ui-spec | review | test-report | security）
target_version = ""            # 被验收制品当前版本，如 "prd.md@a1b2c3d"
verdict = "not_ready"          # ready | not_ready
status = "draft"               # draft | in_review | approved | changes_requested
round = 1
inputs = []

# 拒收项（编号 H-1、H-2…；只有对应 checklists/ready/<target>.md 中的 DoR 条目可拒收，必须填写 dor 编号；
# verdict = "ready" 时不得存在任何未关闭的 H-n 发现项）：
# [[findings]]
# id = "H-1"
# severity = "blocker"         # blocker | major | minor | question
# status = "open"              # open | fixed | verified | deferred | rejected
# location = "prd.md#验收标准 AC-3"
# summary = "AC-3 未给出异常输入的预期返回结果"
# expected = "补充非法参数与无权限时的 Given/When/Then"
# link = ""
# dor = "R2"                   # 对应的 DoR 条目编号
+++

## 试做产物

<!-- 必须执行 contracts.toml 中本角色对应的「试做（tryout）」动作，并把具体试做产出贴在这里（例如：QA 为每条 AC 写的正常/边界/异常用例标题、架构师列出的实体与接口清单、开发的任务拆分或组件映射、DevOps 的部署迁移草案）。严禁空喊「已阅读，没问题」。 -->

## 未通过条目

<!-- 发现项的权威清单在文件头部的 `[[findings]]` 中（脚本与统计以头部为准）。
仅列出命中 DoR 条目导致 `verdict = "not_ready"` 的拒收项，按 `H-n` 写明 DoR 编号、具体位置与期望修改内容；若全部通过请写「无未通过条目」。 -->

## 不阻塞的建议

<!-- 不属于 DoR 条目、不构成拒收理由但有助于提升质量的改进建议，供产出方参考；无建议请写「无」。 -->
