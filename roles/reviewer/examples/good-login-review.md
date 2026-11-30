+++
work_item = "REQ-0001"
artifact = "review"
author_role = "reviewer"
status = "changes_requested"
round = 1
inputs = ["prd.md@a1b2c3d", "impl-notes.md@4b8e21a"]

[[findings]]
id = "R-1"
severity = "blocker"
status = "open"
location = "src/auth/lockout.store.ts:29-41"
summary = "失败计数采用非原子 GET + SET + EXPIRE，并发请求下会漏计失败次数导致 AC-4 锁定失效"
expected = "改用单条 Redis Lua 原子脚本合并自增与 900s 过期设置，并补充并发 5 次失败触发锁定的单测"
link = ""

[[findings]]
id = "R-2"
severity = "major"
status = "open"
location = "src/pages/login/LoginPage.tsx:108-119"
summary = "触发 423 锁定态后，用户修改邮箱输入未重置 isLocked 状态，导致更换其他正常账号也无法点击登录"
expected = "在邮箱 onChange 中检测到邮箱变更时清除锁定状态与顶部锁定横幅，并恢复按钮可点，补充对应前端单测"
link = ""

[[findings]]
id = "R-3"
severity = "minor"
status = "open"
location = "src/auth/login.service.ts:26, src/auth/lockout.store.ts:19"
summary = "邮箱 trim().toLowerCase() 规范化逻辑在两处重复编写，后续修改易漏改一处"
expected = "抽取公共辅助函数 normalizeEmail(raw: string) 供两处复用（不阻塞合并，可顺手修复或转 DEBT）"
link = ""

[[evidence]]
cmd = "agentteam validate REQ-0001 --artifact review"
exit_code = 0
log = "evidence/reviewer/validate-r1.log"
+++

## 结论

**`changes_requested`**（第 1 轮审查）。

核心登录主流程与防枚举错误返回（`401 AUTH_INVALID_CREDENTIALS`）实现正确，但存在 1 个 `blocker`（并发锁定竞态）和 1 个 `major`（锁定态切换邮箱死锁），需修复并补充对应测试后进入第 2 轮复审。

## 审查范围

- **基线与提交范围**：`main..4b8e21a`（共改动 9 个文件，新增 412 行 / 删除 18 行）
- **核对上游输入**：`prd.md@a1b2c3d`、`impl-notes.md@4b8e21a`（仅阅读 `## 偏离设计` 与 `## 自测证据`）
- **验证证据核查**：`evidence/dev/lint-r1.log`（exit 0）、`evidence/dev/typecheck-r1.log`（exit 0）、`evidence/dev/test-r1.log`（exit 0，18 passed）、`evidence/dev/build-r1.log`（exit 0）均真实存在且对应最新提交。

## 问题清单

### `[blocker]` R-1：锁定计数非原子操作存在并发竞态

- **位置**：`src/auth/lockout.store.ts:29-41`
- **问题与故障场景**：`recordFailure(email)` 先调用 `redis.get(key)` 读取当前失败次数，再在应用层 `+1` 后分别执行 `redis.set(key, next)` 与 `redis.expire(key, 900)`。若攻击者或弱网重试并发发出 5 个错误密码请求，多个请求会读到相同的旧值并互相覆盖，导致实际失败超过 5 次仍未触发锁定（直接违背 AC-4）；且若 `set` 成功而 `expire` 前进程崩溃，该 key 将永久无过期时间。
- **期望改法**：使用单条 Redis Lua 脚本原子执行 `INCR` 并在首次计数或达到阈值时设置 `EXPIRE 900`；在 `tests/unit/auth/lockout.test.ts` 中补充并发请求测试（如 `Promise.all` 并发 5 次失败后第 6 次必返回锁定）。

### `[major]` R-2：锁定态下修改邮箱未解除禁用状态

- **位置**：`src/pages/login/LoginPage.tsx:108-119`
- **问题与故障场景**：收到 `423 AUTH_ACCOUNT_LOCKED` 后组件设置 `setIsLocked(true)` 并禁用登录按钮，但邮箱输入框的 `onChange` 仅更新 `email` 状态，未重置 `isLocked` 和 `serverError`。当用户输错自己邮箱触发锁定、改填另一个正常邮箱时，按钮仍然被锁死，必须刷新整个页面才能继续登录。
- **期望改法**：当 `isLocked` 为 `true` 且邮箱值发生变更时，清除 `isLocked` 与锁定提示横幅并恢复登录按钮可点击；在 `tests/unit/pages/LoginPage.test.tsx` 中补充交互测试验证该路径。

### `[minor]` R-3：邮箱规范化逻辑重复

- **位置**：`src/auth/login.service.ts:26`、`src/auth/lockout.store.ts:19`
- **问题与故障场景**：两处分别手写 `email.trim().toLowerCase()`，后续若调整规范化规则容易出现登录键与锁定键不一致。
- **期望改法**：抽离 `normalizeEmail` 辅助函数复用。本项不阻塞合并，开发可在本轮顺手修复，或经 CTO 确认后 `deferred` 并挂接 `DEBT`。

## 检查清单结论

对照 `checklists/review.md` 逐项核查结果：

| 检查项 | 结论 | 依据 / 说明 |
|---|---|---|
| 1. AC 与需求一致性 | **不通过** | AC-1/2/3/5 已满足；AC-4 存在并发计数竞态（`R-1`）与切换邮箱未解锁（`R-2`） |
| 2. 契约与偏离核查 | **通过** | `impl-notes#偏离设计` 声明无契约偏离，核对 `login.controller.ts` 状态码（200/400/401/423）与 `retry_after_seconds` 字段与 PRD 一致 |
| 3. 边界、异常与并发 | **不通过** | 空输入、超时与 5xx 处理正确；但 `lockout.store.ts` 存在并发竞态（`R-1`） |
| 4. 测试质量与覆盖 | **不通过** | 18 个用例断言有效，但缺少并发锁定测试（`R-1`）与锁定态改邮箱测试（`R-2`） |
| 5. 改动范围与可维护性 | **通过（含 minor）** | diff 紧扣 `REQ-0001`，无无关文件修改；仅有 1 处小幅重复（`R-3`） |
| 6. 明显安全问题标记 | **通过** | 密码使用 Argon2id 且不存在账号执行 dummy hash；未打印明文密码；无硬编码密钥；认证路径变更已触发安全角色独立审查 |
| 7. 自测与 CI 证据 | **通过** | `lint`、`typecheck`、`test`、`build` 四项日志完整且全部退出码为 `0` |
