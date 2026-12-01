+++
work_item = ""
artifact = "bug"
author_role = "qa"
status = "draft"               # draft | in_review | approved | changes_requested
round = 1
inputs = []
severity = ""                  # S1 | S2 | S3 | S4（QA/报告人定级）
priority = ""                  # P0 | P1 | P2 | P3（CTO 建议、人确认）
regression_test = ""           # 回归测试文件路径（修复时由 dev 填写）
regression_before_exit = 0     # 修复前运行回归测试的退出码（必须非 0；默认 0 防止未跑测试误通过）
regression_after_exit = 1      # 修复后运行回归测试的退出码（必须为 0；默认 1 防止未跑测试误通过）
escaped_from = ""              # 关闭时必填：漏在哪个环节（角色 ID 或 "none"）
verified_by = ""               # 验证关闭的 QA 角色 ID（通常为 "qa"）

# 复现与回归测试日志证据：
# [[evidence]]
# cmd = "pnpm test tests/unit/login-bug.test.ts"
# exit_code = 0
# log = "evidence/qa/verify-bug.log"
+++

## 现象

<!-- 用简洁准确的事实描述缺陷表现、影响用户范围与出现频率。若为安全缺陷，请遵循敏感信息保护原则。 -->

## 复现步骤

<!-- 写出从干净初始状态出发、任何人都能稳定复现的逐步操作与输入数据。 -->

## 期望

<!-- 说明依据 PRD / 契约 / 正常业务逻辑应当出现的结果。 -->

## 实际

<!-- 说明当前系统实际表现、错误提示、状态码或异常行为。 -->

## 环境

<!-- 记录复现时的代码版本（commit/tag）、运行环境、浏览器/系统版本与测试账号（假数据）。 -->

## 证据

<!-- 列出复现日志、报错堆栈、截图或录屏路径（存放于 evidence/<role>/ 下）。 -->

## 根因

<!-- 修复阶段由 dev 填写：触发缺陷的根本技术原因与涉及的代码位置。 -->

## 修复方案

<!-- 修复阶段由 dev 填写：采用的修复方式、改动范围及为何不会引入副作用。 -->

## 回归测试

<!-- 写明新增的自动化回归测试路径、修复前失败的日志路径（exit_code 非 0）与修复后通过的日志路径（exit_code 为 0），须与头部字段一致。 -->

## 漏在哪个环节

<!-- 关闭前必填：分析该缺陷最初是在哪个角色/环节（pm / architect / ui / dev / reviewer / qa / security / devops / none）逃逸的，并写明需要回流到 DoR、检查清单或角色经验的具体改进项。 -->
