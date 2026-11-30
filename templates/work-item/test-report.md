+++
work_item = ""
artifact = "test-report"
author_role = "qa"
status = "draft"               # draft | in_review | approved | changes_requested
round = 1
inputs = []

# 启用候选合并门禁时填写完整 Git 提交 ID：
# [candidate]
# repository = ""
# target = ""
# base = ""
# commit = ""

# 缺陷项（编号 D-1、D-2… 跨轮次递增不复用；只有 qa 可将 fixed 改为 verified）：
# [[findings]]
# id = "D-1"
# severity = "major"           # blocker | major | minor | question
# status = "open"              # open | fixed | verified | deferred | rejected
# location = "AC-2 / 登录页错误提示"
# summary = "连续输入错误密码后未展示锁定提示文案"
# expected = "第 5 次失败后展示账号临时锁定 15 分钟提示"
# link = ""                    # status = deferred 时必填：BUG-xxxx 或 DEBT-xxxx

# 必须至少附带一条退出码为 0 的黑盒/E2E 验证证据：
# [[evidence]]
# cmd = "pnpm e2e --grep login"
# exit_code = 0
# log = "evidence/qa/e2e-r1.log"
+++

## 结论

<!-- 给出黑盒验收结论（通过 / 需修改）、AC 覆盖与通过统计、本轮发现缺陷数（blocker / major / minor / question）；每条 AC 至少有 1 个通过用例且无未关闭 blocker/major 时方可设为 approved。 -->

## 测试环境

<!-- 记录启动环境所用命令（team.toml [env]）、访问地址、测试数据/假账号来源、浏览器/客户端版本与被测提交版本。 -->

## AC 追溯矩阵

<!-- 逐条列出 PRD 中每条 AC-n 的正向、边界与异常测试用例、执行结果与证据路径（日志/截图）。 -->

| AC 编号 | 用例标题 / 场景 | 结果 | 证据文件 / 关联缺陷 |
|---|---|---|---|

## 缺陷清单

<!-- 缺陷的权威清单在文件头部的 `[[findings]]` 中（脚本与统计以头部为准）。
请在下方按 `D-n` 编号补充完整黑盒复现步骤、期望结果、实际结果与截图/日志引用；如本轮无缺陷请写「无发现项」。 -->

## 未覆盖说明

<!-- 列出受环境或前置条件限制未能黑盒覆盖的场景、原因、风险评估及建议补充方式；全部覆盖请写「无未覆盖项」。 -->
