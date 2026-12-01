+++
work_item = ""
artifact = "impl-notes"
author_role = "dev"
status = "draft"               # draft | in_review | approved | changes_requested
round = 1
inputs = []

# 至少保留一条退出码为 0 的自测证据（提交 verifying 前须覆盖 team.toml 中的 lint/typecheck/test）：
# [[evidence]]
# cmd = "pnpm test"
# exit_code = 0
# log = "evidence/dev/test-r1.log"
+++

## 改动摘要

<!-- 简明概括本次实现的核心变更、涉及模块与关键提交说明（不含冗长推理过程）。 -->

## AC 实现映射

<!-- 将 PRD 中的每条 AC-n（或 S 级需求条目）映射到具体代码文件/符号与对应的单元/集成测试。 -->

| AC 编号 | 实现位置（文件:符号） | 自动化测试位置 |
|---|---|---|

## 偏离设计

<!-- 如实现与 design.md 或 ui-spec.md 存在任何偏离（不含接口契约，接口契约禁止私自修改），逐条说明偏离点、原因与影响；完全一致请写「无偏离」。审查官会重点核对此章节。 -->

## 自测证据

<!-- 列出本地运行的 lint / typecheck / test / build 等命令、退出码与日志路径，须与头部 [[evidence]] 一致。 -->

| 检查项 | 命令 | 退出码 | 日志路径 |
|---|---|---|---|

## 遗留事项

<!-- 列出本次未处理但需后续跟进的非阻塞项、已知限制或建议创建的 DEBT；无遗留请写「无」。 -->
