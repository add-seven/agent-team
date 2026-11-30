+++
work_item = "REQ-0001"
artifact = "test-report"
author_role = "qa"
status = "approved"
round = 2
inputs = ["prd.md@3f8a21c", "ui-spec.md@9c4d10e"]

[[evidence]]
cmd = "docker compose up -d --wait && pnpm db:seed"
exit_code = 0
log = "evidence/qa/env-up-r2.log"

[[evidence]]
cmd = "pnpm e2e --grep 'REQ-0001'"
exit_code = 0
log = "evidence/qa/e2e-r2.log"

[[findings]]
id = "D-1"
severity = "blocker"
status = "verified"
location = "POST /api/auth/login (AC-4)"
summary = "连续 5 次密码错误后，第 6 次输入正确密码仍返回 200 并登录成功，未触发 15 分钟锁定"
expected = "第 5 次失败后锁定账号 15 分钟，第 6 次即使密码正确也返回 423 并展示锁定倒计时提示"
link = ""

[[findings]]
id = "D-2"
severity = "minor"
status = "deferred"
location = "/login 邮箱输入框 (AC-2)"
summary = "邮箱首尾带空格（\" alice@example.com \"）时直接提示格式错误，未自动去除首尾空格"
expected = "建议提交前 trim 首尾空格；PRD 未强制要求，经 CTO 确认延后处理"
link = "BUG-0003"
+++

# REQ-0001 黑盒验收测试报告（第 2 轮）

## 结论

**通过（approved）**。

第 2 轮在全新启动的本地测试环境中完成 REQ-0001（邮箱密码登录，含失败锁定）全部 5 条 AC 及 `ui-spec.md` 6 种界面状态的黑盒验证。12/12 个自动化 E2E 用例全部通过（退出码 0）。第 1 轮发现的阻塞缺陷 `D-1` 已按原步骤复测确认修复（`verified`）；轻微体验项 `D-2` 已关联 `BUG-0003` 并标记为 `deferred`。

## 测试环境

- **启动命令**：`docker compose up -d --wait`（退出码 0，日志：`evidence/qa/env-up-r2.log`）
- **种子数据**：`pnpm db:seed`（退出码 0，内置测试账号见 `docs/test-accounts.md`：`alice@example.com` 正常用户、`disabled@example.com` 停用用户）
- **访问地址**：`http://localhost:3000/login`
- **浏览器引擎**：Playwright Chromium 130（桌面 1440×900 与移动端 390×844）
- **清理命令**：测试完成后已执行 `docker compose down -v`

## AC 追溯矩阵

| AC 编号 | 验收标准摘要 | 对应测试用例（`tests/e2e/auth-login.spec.ts`） | 覆盖类型 | 结果 | 证据 |
|---|---|---|---|---|---|
| AC-1 | 有效邮箱与正确密码登录成功并跳转工作台，刷新后保持登录态 | `REQ-0001-AC1 正常登录与刷新保持会话` | 正常 | PASS | `evidence/qa/e2e-r2.log#L12-L24` |
| AC-2 | 邮箱格式非法或密码为空时前端即时阻止提交并显示字段错误 | `REQ-0001-AC2 非法邮箱格式与空字段拦截` | 边界 / 异常 | PASS | `evidence/qa/e2e-r2.log#L25-L39` |
| AC-3 | 邮箱不存在或密码错误均返回统一提示"邮箱或密码错误"，不泄露账号是否存在 | `REQ-0001-AC3 不存在邮箱与错误密码统一提示` | 异常 | PASS | `evidence/qa/e2e-r2.log#L40-L53` |
| AC-4 | 同一账号连续 5 次密码错误后锁定 15 分钟，锁定期间输入正确密码仍拒绝并提示剩余锁定时间 | `REQ-0001-AC4 4次失败后成功登录`、`REQ-0001-AC4 5次失败触发锁定且第6次正确密码被拒`、`REQ-0001-AC4 锁定到期后恢复登录` | 边界 / 异常 | PASS | `evidence/qa/e2e-r2.log#L54-L89`、`evidence/qa/d1-verified-r2.png` |
| AC-5 | 停用账号登录被拒并显示"账号已停用，请联系管理员" | `REQ-0001-AC5 停用账号登录提示` | 异常 | PASS | `evidence/qa/e2e-r2.log#L90-L102` |
| UI 状态 | 加载态防重复点击、错误横幅、锁定倒计时条、移动端布局 | `REQ-0001-UI 提交中禁用按钮与各状态视觉校验` | 状态 / 响应式 | PASS | `evidence/qa/e2e-r2.log#L103-L128`、`evidence/qa/ui-states-r2.png` |

## 缺陷清单

### D-1（blocker，已验证 `verified`）

- **位置**：`POST /api/auth/login` 与 `/login` 页面（对应 AC-4）
- **第 1 轮复现步骤**：
  1. 使用种子账号 `alice@example.com` 访问 `http://localhost:3000/login`。
  2. 连续 5 次输入错误密码 `WrongPass!1` 并点击"登录"，每次收到 401 与"邮箱或密码错误"。
  3. 第 6 次输入正确密码 `CorrectPass!1` 并点击"登录"。
- **期望**：第 6 次请求返回 HTTP 423，页面显示锁定提示条"尝试次数过多，账号已锁定 15 分钟"，不可进入 `/dashboard`。
- **第 1 轮实际**：第 6 次返回 HTTP 200 并成功跳转 `/dashboard`（证据：`evidence/qa/e2e-r1.log#L58-L72`）。
- **第 2 轮复测结果**：按上述完全相同步骤复测，第 5 次失败后第 6 次输入正确密码返回 HTTP 423，页面展示锁定提示条并阻止跳转；连续失败 4 次后第 5 次输入正确密码可正常登录（边界正确）。证据：`evidence/qa/e2e-r2.log#L64-L82`、`evidence/qa/d1-verified-r2.png`。状态更新为 `verified`。

### D-2（minor，已延期 `deferred` → `BUG-0003`）

- **位置**：`/login` 邮箱输入框（对应 AC-2）
- **复现步骤**：在邮箱输入框粘贴 `" alice@example.com "`（前后各带 1 个空格）并输入正确密码点击"登录"。
- **期望**：去除首尾空格后正常校验或明确提示包含空格。
- **实际**：输入框下方提示"请输入有效的邮箱地址"，用户不易察觉是复制带来的首尾空格。
- **处置**：PRD AC-2 未要求自动 trim，不影响核心验收；经 CTO 确认建 `BUG-0003` 后续优化。

## 未覆盖说明

- **真实 15 分钟自然等待**：自动 E2E 中"锁定到期后恢复登录"通过测试环境提供的时钟推进端点（`POST /api/test/advance-time`，仅测试环境开启）模拟 15 分钟流逝，未实际等待 900 秒物理时间。
- **跨浏览器兼容性**：本轮仅验证 Chromium（桌面与移动端视口），未在 Safari / Firefox 上执行自动化测试。
- **高并发暴力破解压测**：单账号每秒百级并发下的锁定一致性不在本轮功能黑盒范围内，建议由安全或专项压测覆盖。
