+++
work_item = ""
artifact = "review"
author_role = "reviewer"
status = "draft"               # draft | in_review | approved | changes_requested
round = 1
inputs = []

# 启用候选合并门禁时填写完整 Git 提交 ID：
# [candidate]
# repository = ""
# target = ""
# base = ""
# commit = ""

# 审查问题项（编号 R-1、R-2… 跨轮次递增不复用；只有 reviewer 可将 fixed 改为 verified）：
# [[findings]]
# id = "R-1"
# severity = "blocker"         # blocker | major | minor | question
# status = "open"              # open | fixed | verified | deferred | rejected
# location = "src/auth/login.ts:42"
# summary = "未处理 findById 返回 null 导致的空指针异常"
# expected = "用户不存在时返回 404 错误响应并记录审计日志"
# link = ""                    # status = deferred 时必填：BUG-xxxx 或 DEBT-xxxx

# 如执行了独立验证命令，可在此记录证据：
# [[evidence]]
# cmd = "pnpm test --filter auth"
# exit_code = 0
# log = "evidence/reviewer/test-r1.log"
+++

## 结论

<!-- 给出明确审查结论（通过 / 需修改）、本轮各严重级问题统计（blocker / major / minor / question）与核心评价；无 blocker 且无未解决 major 时方可设为 approved。 -->

## 审查范围

<!-- 列出审查的提交范围（commit hash 区间）、核心改动文件与对照依据（PRD / design.md / impl-notes#偏离设计）。 -->

## 问题清单

<!-- 发现项的权威清单在文件头部的 `[[findings]]` 中（脚本与统计以头部为准）。
请在下方按 `R-n` 编号逐条补充详细上下文、影响分析、复现路径或修复建议；如本轮无问题请写「无发现项」。 -->

## 检查清单结论

<!-- 对照 `checklists/review.md` 逐项给出结论（通过 / 不适用 / 存在问题并关联 R-n），不得笼统写「全部通过」。 -->

| 清单项 | 结论 | 依据 / 关联问题 |
|---|---|---|
