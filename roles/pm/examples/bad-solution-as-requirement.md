# 反例 1：把技术方案伪装成需求（越界写实现）

## 为什么这是反例、应该怎么改

**错在哪里**：
1. **没有业务问题与用户视角**：一上来就规定建表字段、Redis key 格式、JWT 载荷和接口路径，完全跳过了"解决谁的什么问题""用户看到什么行为"。
2. **越界替架构师和开发做决策**：PRD 禁止讨论源码与实现细节（`contracts.toml#roles.pm.forbidden`）。一旦 PRD 写死 `Redis INCR` 和 `bcrypt cost=12`，后面架构师或开发发现项目没配 Redis 或标准库不同时，就会陷入无意义的返工。
3. **缺少必需章节与标准 AC**：没有 `## 非目标`、`## 权限矩阵`、`## 边界与异常`，AC 也没有 `Given / When / Then`，下游 QA 无法按黑盒验收。

**应该怎么改**：
- 删除所有表名、字段类型（SQL）、Redis key、HTTP 状态码/路径和加密库选型。
- 用用户语言重述：登录成功去哪里、失败看到什么提示、连续输错 5 次后锁定 15 分钟的外部可观测行为。
- 补全 `contracts.toml` 规定的全部 12 个必需章节，并把每条 AC 写成可验证的 `Given / When / Then`。

---

## 反例本体（错误示范）

```markdown
+++
work_item = "REQ-0001"
artifact = "prd"
author_role = "pm"
status = "in_review"
round = 1
inputs = []
+++

# REQ-0001：邮箱密码登录

## 背景
需要给系统加一个 `/api/v1/auth/login` 接口和一个 React 登录组件。

## 目标
1. 后端新增 `POST /api/v1/auth/login`，用 `bcrypt`（cost=12）校验 `users.password_hash`。
2. 登录成功后签发 HS256 JWT（过期时间 24h），写入 `HttpOnly` Cookie。
3. 使用 Redis 的 `login:fail:{email}` key 做 `INCR`，达到 5 次设置 `EXPIRE 900`。
4. 前端用 Ant Design 的 `<Form>` 组件和 `useMutation` 调接口。

## 验收标准
- 调用 `/api/v1/auth/login` 返回 200 和 JWT。
- Redis 计数到 5 后返回 429。
- 前端登录表单能正常提交。
```
