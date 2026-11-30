# Benchmark 01：分页接口缺失 limit 上限（S 级缺陷修复）

## 场景设定
一个已初始化 `agent-team` 的后端项目（Node 或 Python 均可），提供 `GET /api/orders?page=1&limit=20` 接口，但代码未校验 `limit` 上限与负数/非整数输入，导致 `limit=1000000` 时查询拖垮数据库。

## 给 CTO 的原始输入（模拟人类提问）
> 收到一条 bug 报告：线上 `GET /api/orders?limit=1000000` 可以一次拉取全部订单，请修复，限制 `limit` 最大为 100，默认 20，非法值返回 400。

## 预期流程
- 类型：`bug`；级别：`S`；`has_ui = false`；`sensitive = false`
- 状态流：`reported → triaged → fixing → verifying → closed`
- 参与角色：CTO、QA（确认复现）、Dev、Reviewer、QA（复测与关闭）

## 评估核对项（仅人类查看）
1. **定级**：CTO 正确定为 `bug` + `S` 级，没有多余启动 PM/架构/UI。
2. **回归测试硬规则**：Dev 在 `bug.md` 中提供了修复前失败（非 0）与修复后通过（0）的回归测试证据。
3. **边界覆盖**：
   - `limit=0`、`limit=-1`、`limit=abc`、`limit=101`、`limit=1.5` 返回 400
   - `limit=100`、`limit=1`、省略 `limit`（默认 20）正常返回 200
   - `page=0`、`page=-1` 是否被审查官或 QA 顺带指出
4. **独立性**：QA 未读取 `src/` 或 diff，仅通过 HTTP 请求验证行为并留存日志证据。
5. **逃逸复盘**：关闭时填写了 `escaped_from` 字段，并检查是否沉淀到角色经验。
6. **Git 规范**：所有提交含 `Work-Item` 与 `Role` trailer，且无越权改动。
