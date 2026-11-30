+++
work_item = "REQ-0001"
artifact = "ui-spec"
author_role = "ui"
status = "in_review"
round = 1
inputs = ["prd.md@a1b2c3d"]

[[evidence]]
cmd = "agentteam validate REQ-0001 --artifact ui-spec"
exit_code = 0
log = "evidence/ui/validate-r1.log"
+++

## 设计稿快照

- **工具**：Penpot
- **Penpot 文件 ID**：`penpot-file-9f4c2e10-8b3a-4d21-a6e7-001122334455`
- **快照 / 版本 ID**：`snap-20261130-r1-7d3a9b`（冻结时间：2026-11-30T11:20:00+08:00；下游引用此快照，不引用活动画板）
- **画板总览链接**：`https://design.penpot.app/#/workspace/team-core/project-auth/file/penpot-file-9f4c2e10-8b3a-4d21-a6e7-001122334455?version=snap-20261130-r1-7d3a9b`
- **导出图清单**（相对工作项目录 `docs/work/REQ-0001-login/`）：
  - `design/login-default.png` — 桌面端 1440px 默认态（画板 `Login / Desktop / Default`）
  - `design/login-loading.png` — 提交加载态（画板 `Login / Desktop / Loading`）
  - `design/login-validation-error.png` — 前端字段校验错误态（画板 `Login / Desktop / ValidationError`）
  - `design/login-auth-error.png` — 邮箱或密码错误态（画板 `Login / Desktop / AuthError`）
  - `design/login-locked.png` — 连续失败 5 次锁定态（画板 `Login / Desktop / Locked`）
  - `design/login-mobile-default.png` — 移动端 375px 默认态（画板 `Login / Mobile / Default`）

## 页面清单

| 页面 ID | 页面名称 | 路由 | 对应画板 | 导出图 |
|---|---|---|---|---|
| `P-1` | 邮箱密码登录页 | `/login` | `Login / Desktop / Default` 等 6 个画板 | `design/login-*.png` |

> 登录成功跳转至 `/dashboard`（既有页面，本次不改动）；"忘记密码"为既有路由 `/forgot-password` 的文本链接。

## AC 映射

| AC 编号 | PRD 验收要点 | 对应画板 | 导出图 | 关键界面表现 |
|---|---|---|---|---|
| `AC-1` | 输入正确邮箱与密码后登录成功并跳转 `/dashboard` | `Login / Desktop / Default`、`Login / Desktop / Loading` | `design/login-default.png`、`design/login-loading.png` | 表单提交期间按钮进入加载禁用态，成功后直接跳转，无多余中间弹窗 |
| `AC-2` | 邮箱格式不合法或密码为空时阻止提交并在对应字段下方提示 | `Login / Desktop / ValidationError` | `design/login-validation-error.png` | 出错输入框红框（`#DC2626`），字段下方 4px 展示具体错误文案，不发网络请求 |
| `AC-3` | 邮箱不存在或密码错误时统一提示，不泄露账号是否存在 | `Login / Desktop / AuthError` | `design/login-auth-error.png` | 表单顶部展示错误横幅「邮箱或密码错误」，保留邮箱输入、清空密码框并聚焦密码框 |
| `AC-4` | 同一邮箱连续失败 5 次后锁定 15 分钟，界面明确告知锁定状态与剩余时间 | `Login / Desktop / Locked` | `design/login-locked.png` | 表单顶部展示锁定横幅（含剩余分钟数），登录按钮保持禁用直至倒计时归零或用户修改邮箱 |
| `AC-5` | 服务端异常或网络超时时给出可重试反馈，不清空用户已填邮箱 | `Login / Desktop / AuthError`（复用顶部横幅样式） | `design/login-auth-error.png` | 顶部横幅提示「服务暂时不可用，请稍后重试」，恢复按钮可点击，邮箱保留 |

## 状态矩阵

页面 `P-1`（`/login`）全部状态如下：

| 状态 | 触发条件 | 视觉表现 | 交互与表单行为 | 对应导出图 |
|---|---|---|---|---|
| **默认态** | 首次进入 `/login` | 居中卡片（最大宽 400px），含标题、邮箱输入框、密码输入框（带明文切换图标）、主按钮「登录」 | 邮箱框自动聚焦；按钮默认可点（点击时触发校验，避免无反馈禁用） | `design/login-default.png` |
| **提交加载态** | 前端校验通过，点击「登录」或按 Enter 发送请求期间 | 按钮显示 16px `Spinner` + 文案「登录中...」，背景透明度 80% | 按钮 `disabled`，两输入框 `readOnly` 防并发修改与重复提交 | `design/login-loading.png` |
| **字段校验错误态** | 提交时邮箱为空/格式不符，或密码为空 | 出错字段边框 `#DC2626`，字段下方显示 12px 红色错误文案；若两项皆错同时标出 | 阻止提交；焦点自动移至第一个出错输入框；用户在出错字段继续输入时实时清除该字段错误 | `design/login-validation-error.png` |
| **业务错误态（凭证无效）** | 后端返回 `401 AUTH_INVALID_CREDENTIALS` | 表单顶部出现 `Alert(variant="error")`，文案「邮箱或密码错误」 | 保留邮箱值；清空密码值并将焦点移至密码输入框；按钮恢复可点 | `design/login-auth-error.png` |
| **锁定态** | 后端返回 `423 AUTH_ACCOUNT_LOCKED`（含 `retry_after_seconds`） | 表单顶部出现 `Alert(variant="error")`（带锁图标），显示剩余解锁分钟数（向上取整，如「账号已临时锁定，请 15 分钟后再试」） | 登录按钮 `disabled`；邮箱输入框保持可编辑（若用户改输入其他邮箱，立即退出当前锁定态并恢复按钮可点）；密码框清空 | `design/login-locked.png` |
| **服务异常 / 超时态** | 网络断连、请求超时（>10s）或后端返回 `5xx` | 表单顶部出现 `Alert(variant="error")`，文案「服务暂时不可用，请稍后重试」 | 邮箱与密码保留（避免网络抖动重打）；按钮恢复可点，允许直接重试 | `design/login-auth-error.png` |
| **已登录重定向态** | 已持有效会话访问 `/login` | 不渲染登录表单，直接显示全屏居中的轻量 `Spinner` 后跳转 `/dashboard` | 阻止表单闪现（FOUC） | 复用 `design/login-loading.png` 加载图标规范 |

## 组件映射

基于项目现有组件库（`src/components/ui/`）：

| 界面元素 | 对应组件 | 复用 / 新增 | 关键 Props / 变体说明 |
|---|---|---|---|
| 登录卡片容器 | `Card` | 复用 | `maxWidth="400px"`, `padding="32px"`（移动端降为 `16px` 无边框） |
| 邮箱输入框 | `Input` | 复用 | `type="email"`, `autoComplete="email"`, `error={emailError}` |
| 密码输入框 + 明文切换 | `PasswordInput` | **需新增**（基于 `Input` 封装） | 右侧内嵌眼睛图标按钮，切换 `type="password"/"text"`，带 `aria-label="显示密码"/"隐藏密码"` |
| 顶部错误/锁定提示 | `Alert` | 复用 | `variant="error"`, `role="alert"` |
| 登录提交按钮 | `Button` | 复用 | `variant="primary"`, `fullWidth`, `loading={isSubmitting}`, `disabled={isSubmitting \|\| isLocked}` |
| 忘记密码入口 | `Link` | 复用 | `href="/forgot-password"`, `variant="subtle"` |

## 文案

所有用户可见文案逐字定稿如下：

| 位置 | 文案 | 说明 |
|---|---|---|
| 页面标题 (`<h1>`) | `登录账号` | 24px / font-semibold / `#111827` |
| 邮箱标签 / 占位符 | 标签：`邮箱`；占位符：`name@example.com` | 必填 |
| 密码标签 / 占位符 | 标签：`密码`；占位符：`请输入密码` | 必填 |
| 主按钮（默认 / 加载中） | 默认：`登录`；加载中：`登录中...` | — |
| 辅助链接 | `忘记密码？` | 位于密码框右上方 |
| 校验错误：邮箱为空 | `请输入邮箱地址` | 显示在邮箱输入框下方 |
| 校验错误：邮箱格式错误 | `请输入有效的邮箱地址` | 显示在邮箱输入框下方 |
| 校验错误：密码为空 | `请输入密码` | 显示在密码输入框下方 |
| 业务错误：凭证无效 | `邮箱或密码错误` | 不区分邮箱不存在与密码错误，防账号枚举 |
| 业务错误：账号锁定 | `登录失败次数过多，账号已临时锁定，请 {minutes} 分钟后再试` | `{minutes}` = `Math.ceil(retry_after_seconds / 60)`，最小显示 `1` |
| 系统错误：网络或 5xx | `服务暂时不可用，请稍后重试` | — |

## 响应式与无障碍

- **断点规则**：
  - 桌面端（`>= 640px`）：页面浅灰背景 `#F9FAFB`，卡片水平垂直居中，宽度固定 `400px`，内边距 `32px`，圆角 `12px`，1px 边框 `#E5E7EB`。
  - 移动端（`< 640px`，基准图 `design/login-mobile-default.png`，375px）：纯白背景，去掉卡片边框与阴影，内容区左右内边距 `16px`，顶部留白 `48px`；输入框与按钮高度不小于 `44px`（满足触控最小点击区）。
- **键盘导航与焦点管理**：
  - Tab 顺序：邮箱输入框 → 密码输入框 → 密码可见性切换按钮 → 「忘记密码？」链接 → 「登录」按钮。
  - 在邮箱或密码框内按 `Enter` 直接触发表单提交。
  - 字段校验失败时，焦点移至第一个出错的输入框；业务错误（401）返回时，密码框清空并获得焦点。
- **ARIA 与对比度**：
  - 顶部错误/锁定 `Alert` 必须带 `role="alert"`（自动作为 `aria-live="assertive"` 播报）。
  - 字段错误文案使用唯一 `id` 并通过 `aria-describedby` 与 `aria-invalid="true"` 绑定到对应输入框。
  - 正文 `#111827` 与错误红 `#DC2626` 在 `#FFFFFF` 背景上对比度均 `>= 4.5:1`（满足 WCAG 2.1 AA）。
