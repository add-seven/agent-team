> **为什么这是反例**：
> 1. **严重违反黑盒隔离（`contracts.toml` `forbidden`）**：QA 直接阅读了 `src/services/auth.ts` 与 `impl-notes.md`，在测试报告中引用源码行号、内部函数名和 Redis 键名，丧失了独立用户视角。
> 2. **把单测和代码阅读当黑盒验证**：没有通过运行的应用执行端到端测试，没有贴出实际运行命令的日志，却直接引用开发的单测结果作为通过依据。
> 3. **缺陷描述不可黑盒复现**：`D-1` 写的是代码层面的猜测，没有给测试账号、操作步骤、期望与实际页面/接口表现。
>
> **应该怎么改**：删除所有源码与 `impl-notes.md` 引用；严格按 `team.toml [env]` 启动运行环境，仅对照 `prd.md#验收标准` 和 `ui-spec.md` 执行黑盒用例；每条缺陷按"前置数据 → 操作步骤 → 期望 → 实际 → 证据路径"撰写。

---

+++
work_item = "REQ-0001"
artifact = "test-report"
author_role = "qa"
status = "changes_requested"
round = 1
inputs = ["prd.md@3f8a21c", "impl-notes.md@7b2e90a"]

[[evidence]]
cmd = "pnpm test --filter auth"
exit_code = 0
log = "evidence/dev/unit-test.log"

[[findings]]
id = "D-1"
severity = "blocker"
status = "open"
location = "src/services/auth.ts:88"
summary = "checkLockout 函数里用的是 > 5 而不是 >= 5，导致第 6 次才锁"
expected = "把 src/services/auth.ts 第 88 行的 > 5 改成 >= 5"
link = ""
+++

# REQ-0001 测试报告

## 结论

不通过。我看了开发提交的 `src/services/auth.ts` 和 `impl-notes.md`，发现锁定判断条件写错了。

## 测试环境

看了开发跑的单测日志 `evidence/dev/unit-test.log`，本地没起 docker，直接静态检查了代码逻辑。

## AC 追溯矩阵

- AC-1 ~ AC-3：看 `auth.test.ts` 里都有单测覆盖，退出码 0，应该没问题。
- AC-4：看代码第 88 行 `failCount > MAX_ATTEMPTS` 有 off-by-one 错误，不通过。
- AC-5：代码里有 `if (user.disabled) throw ForbiddenError`，通过。

## 缺陷清单

- D-1：`src/services/auth.ts:88` 的 `checkLockout()` 条件判断错误，且 Redis key `login:fail:${email}` 没有统一转小写，建议开发一并修改。

## 未覆盖说明

无。
