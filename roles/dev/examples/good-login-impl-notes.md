+++
work_item = "REQ-0001"
artifact = "impl-notes"
author_role = "dev"
status = "in_review"
round = 1
inputs = ["prd.md@a1b2c3d", "ui-spec.md@e7a9c12"]

[[evidence]]
cmd = "pnpm lint"
exit_code = 0
log = "evidence/dev/lint-r1.log"

[[evidence]]
cmd = "pnpm tsc --noEmit"
exit_code = 0
log = "evidence/dev/typecheck-r1.log"

[[evidence]]
cmd = "pnpm test --filter auth"
exit_code = 0
log = "evidence/dev/test-r1.log"

[[evidence]]
cmd = "pnpm build"
exit_code = 0
log = "evidence/dev/build-r1.log"
+++

## 改动摘要

实现 REQ-0001 邮箱密码登录及连续失败锁定能力（M 级，`has_ui = true`）：

- **后端认证与锁定**：
  - `src/auth/login.service.ts`：实现邮箱规范化（trim + lowercase）、Argon2id 密码校验（对不存在账号执行固定 dummy hash 校验以降低时序差异）、会话签发与失败计数管理。
  - `src/auth/lockout.store.ts`：基于 Redis Lua 原子脚本实现同一邮箱连续 5 次失败后锁定 15 分钟（900s），登录成功立即清零计数。
  - `src/auth/login.controller.ts`：暴露 `POST /api/auth/login`，返回 `200`（成功）、`400`（入参格式错）、`401 AUTH_INVALID_CREDENTIALS`（凭证无效）、`423 AUTH_ACCOUNT_LOCKED`（含 `retry_after_seconds`）。
- **前端登录页与组件**：
  - `src/components/ui/PasswordInput.tsx`：基于现有 `Input` 封装密码可见性切换组件，满足 `ui-spec.md` 组件映射与 `aria-label` 要求。
  - `src/pages/login/LoginPage.tsx`：严格按 `ui-spec.md@e7a9c12` 实现全部 7 种界面状态（默认、加载、字段校验错、凭证错、锁定倒计时、服务异常、已登录重定向）、逐字文案、键盘导航与焦点控制。
- **自动化测试**：
  - `tests/unit/auth/lockout.test.ts`、`tests/integration/auth/login.api.test.ts`、`tests/unit/pages/LoginPage.test.tsx` 共新增 18 个测试用例。

## AC 实现映射

| AC 编号 | 代码落点 | 自动化测试 | 说明 |
|---|---|---|---|
| `AC-1` | `src/auth/login.service.ts:24-58`、`src/pages/login/LoginPage.tsx:62-91` | `tests/integration/auth/login.api.test.ts::returns_200_and_session_on_valid_credentials`、`tests/unit/pages/LoginPage.test.tsx::redirects_to_dashboard_on_success` | 正确邮箱密码登录成功并跳转 `/dashboard`，提交中按钮加载禁用 |
| `AC-2` | `src/auth/login.schema.ts:5-14`、`src/pages/login/LoginPage.tsx:41-60` | `tests/unit/pages/LoginPage.test.tsx::blocks_submit_and_focuses_first_invalid_field`、`tests/integration/auth/login.api.test.ts::rejects_malformed_email_with_400` | 前端阻止空密码/非法邮箱提交并聚焦首个错误框，后端同步校验 |
| `AC-3` | `src/auth/login.service.ts:36-49`、`src/pages/login/LoginPage.tsx:93-104` | `tests/integration/auth/login.api.test.ts::returns_identical_401_for_unknown_email_and_wrong_password`、`tests/unit/pages/LoginPage.test.tsx::keeps_email_and_clears_password_on_401` | 邮箱不存在与密码错误均返回 `401 AUTH_INVALID_CREDENTIALS`；前端保留邮箱、清空并聚焦密码框 |
| `AC-4` | `src/auth/lockout.store.ts:18-52`、`src/auth/login.service.ts:28-35,51-56`、`src/pages/login/LoginPage.tsx:105-128` | `tests/unit/auth/lockout.test.ts::locks_for_900s_after_5_failures_and_resets_on_expiry`、`tests/unit/pages/LoginPage.test.tsx::disables_submit_on_423_and_unlocks_when_email_changes` | 连续 5 次失败返回 `423` + `retry_after_seconds`；前端展示剩余分钟数并禁用按钮，改输入邮箱立即解除锁定态 |
| `AC-5` | `src/pages/login/LoginPage.tsx:129-142` | `tests/unit/pages/LoginPage.test.tsx::shows_retryable_error_and_preserves_inputs_on_5xx_or_timeout` | 10s 超时或 `5xx` 提示「服务暂时不可用，请稍后重试」，保留输入并可重试 |

## 偏离设计

无契约与 UI 偏离。所有接口状态码、错误码、字段名均与 `prd.md@a1b2c3d` 一致，全部 7 种状态与逐字文案均与 `ui-spec.md@e7a9c12` 一致。

唯一内部实现细节说明：前端 10 秒超时控制通过项目已有 `src/lib/http.ts` 的 `AbortController` 封装实现，未引入新的 HTTP 依赖库。

## 自测证据

以下命令均在最新提交 `4b8e21a` 对应的工作区执行，退出码全部为 `0`：

| 检查项 | 命令 | 退出码 | 结果摘要 | 日志文件 |
|---|---|---|---|---|
| 代码规范 | `pnpm lint` | `0` | 0 errors, 0 warnings | `evidence/dev/lint-r1.log` |
| 类型检查 | `pnpm tsc --noEmit` | `0` | 无类型错误 | `evidence/dev/typecheck-r1.log` |
| 单测与集成测试 | `pnpm test --filter auth` | `0` | 3 test suites, 18 passed, 0 failed | `evidence/dev/test-r1.log` |
| 生产构建 | `pnpm build` | `0` | 前后端产物构建成功 | `evidence/dev/build-r1.log` |

## 遗留事项

无阻塞遗留项。

- （非阻塞观察）`src/lib/http.ts:45` 存在一处旧的未类型化错误透传逻辑，本次未改动以免扩大 diff，建议 CTO 评估是否记为后续 `DEBT`。
