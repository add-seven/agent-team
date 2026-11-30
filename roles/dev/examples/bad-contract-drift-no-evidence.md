> **为什么这是反例、应该怎么改**
>
> 这份 `impl-notes.md` 存在 4 个严重问题，会被 `agentteam validate`、`states.toml` 闸门检查和审查官直接打回：
> 1. **缺少 `[[evidence]]` 与真实日志**：`contracts.toml` 对 `impl-notes` 规定 `evidence_required = true`，且 `states.toml` 要求证据覆盖 `lint`、`typecheck`、`test`；仅在正文口头写“本地跑过没问题”完全无效；
> 2. **私自偏离契约且轻描淡写**：擅自把 `423 AUTH_ACCOUNT_LOCKED` 改成 `400`，把 `retry_after_seconds` 删掉，直接破坏前后端约定与 AC-4；
> 3. **AC 实现映射缺失**：没有逐条映射到代码位置与测试，甚至漏掉了 AC-5；
> 4. **把未完成的 AC 塞进遗留事项**：把锁定倒计时和移动端适配当成“以后再做”。
>
> **改法**：恢复契约定义的 `423` 状态码与 `retry_after_seconds` 字段；补齐全部 AC 与 UI 状态实现及自动化测试；运行 `lint`、`typecheck`、`test` 并将完整日志写入 `evidence/dev/` 与 TOML `[[evidence]]`；清空遗留事项中的未完成需求。

+++
work_item = "REQ-0001"
artifact = "impl-notes"
author_role = "dev"
status = "in_review"
round = 1
inputs = ["prd.md@a1b2c3d", "ui-spec.md@e7a9c12"]
+++

## 改动摘要

完成了邮箱密码登录的前后端开发，基本功能已经跑通。

## AC 实现映射

- AC-1 ~ AC-4：主要在 `src/auth/` 和 `src/pages/login/` 目录下实现，前端页面已联调通过。

## 偏离设计

- 锁定态返回 `423` 在浏览器控制台看着不太常见，所以我改成了通用的 `400` 并在 `message` 里直接返回中文提示，省去了 `retry_after_seconds` 字段。
- 密码错误时我区分返回了“用户不存在”和“密码错误”，方便前端调试。

## 自测证据

本地运行了开发服务器，手动用测试账号试了登录成功和密码错误，表现正常；单测因为环境有点慢先没跑，应该没问题。

## 遗留事项

- AC-5 的网络超时处理和 375px 移动端样式还没来得及做，准备下个迭代补。
- 失败 5 次锁定后的前端倒计时先写死了提示文字，后续再接。
