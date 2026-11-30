+++
work_item = ""
artifact = "security"
author_role = "security"
status = "draft"               # draft | in_review | approved | changes_requested
round = 1
inputs = []

# 启用候选合并门禁时填写完整 Git 提交 ID：
# [candidate]
# repository = ""
# target = ""
# base = ""
# commit = ""

# 安全发现项（编号 S-1、S-2… 跨轮次递增不复用；须填 CWE 编号；只有 security 可将 fixed 改为 verified）：
# [[findings]]
# id = "S-1"
# severity = "blocker"         # blocker | major | minor | question
# status = "open"              # open | fixed | verified | deferred | rejected
# location = "src/api/orders.ts:88"
# summary = "订单详情接口未校验当前用户与订单归属关系，存在越权读取"
# expected = "校验 order.userId === currentUser.id，非本人返回 403"
# link = ""                    # status = deferred 时必填：BUG-xxxx 或 DEBT-xxxx
# cwe = "CWE-639"

# 必须至少附带一条安全扫描或验证命令证据（如 sast / deps_audit / secrets 扫描）：
# [[evidence]]
# cmd = "semgrep --config auto --error"
# exit_code = 0
# log = "evidence/security/sast-r1.log"
+++

## 结论

<!-- 给出安全评审结论（通过 / 需修改 / 有条件通过）、触发安全介入的原因（L 级或命中敏感路径列表）以及未关闭高危/严重发现数。 -->

## 威胁模型

<!-- 基于 design.md 数据模型与接口契约画出数据流与信任边界，按 STRIDE 或常见攻击面列出关键资产、攻击者假设与入口点。 -->

## 发现清单

<!-- 安全发现的权威清单在文件头部的 `[[findings]]` 中（脚本与统计以头部为准）。
请在下方按 `S-n` 编号逐条说明威胁场景、利用条件、影响范围、CWE 编号、体验影响最小的修复方案与验证方法；如无发现请写「无发现项」。 -->

## 扫描证据

<!-- 汇总本次执行的 SAST、依赖漏洞审计、密钥扫描及手工安全测试结果、退出码与日志路径（须与头部 [[evidence]] 一致），说明是否涉及基线豁免。 -->

| 检查项 | 命令 / 工具 | 退出码 | 日志路径 | 基线豁免说明 |
|---|---|---|---|---|

## 风险接受

<!-- 若存在暂时无法修复的遗留风险，须在此说明风险等级、缓解措施、关联 BUG/DEBT 编号与人类审批人的明确接受记录；无风险接受请写「无」。 -->
