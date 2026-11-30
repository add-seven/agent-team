> **为什么这是反例、应该怎么改**
>
> 这份 `impl-notes.md` 展示了两类隐蔽但危害极大的开发反模式：
> 1. **夹带无关重构 + 触碰禁止路径**：做 M 级登录需求时顺手改了 `migrations/`（在 `role-scopes.toml` 中属于 `dev` 的 `deny` 路径）并格式化了 34 个无关文件，既会触发 `scope` 钩子失败，也让审查官无法聚焦；
> 2. **证据作弊与占位符残留**：测试命令只跑了一个空壳测试文件（跳过失败用例），`lint` 退出码非 0 却强行改 `status = "in_review"`，正文里还留着 `TODO` 与 `TBD`。
>
> **改法**：立即回退无关文件的格式化与 `migrations/` 改动（如确需迁移须回退架构师与 DevOps）；修复全部 lint 错误与失败单测，在 `[[evidence]]` 填入退出码为 `0` 的全量检查日志；删除所有 `TODO`/`TBD` 占位符。

+++
work_item = "REQ-0001"
artifact = "impl-notes"
author_role = "dev"
status = "in_review"
round = 1
inputs = ["prd.md@a1b2c3d", "ui-spec.md@e7a9c12"]

[[evidence]]
cmd = "pnpm lint"
exit_code = 1
log = "evidence/dev/lint-r1.log"

[[evidence]]
cmd = "pnpm test tests/unit/smoke.test.ts"
exit_code = 0
log = "evidence/dev/test-smoke.log"
+++

## 改动摘要

- 实现邮箱密码登录与锁定逻辑。
- 顺手在 `db/migrations/20261130_add_login_lock.sql` 加了数据库迁移脚本。
- 顺手用 Prettier 统一格式化了 `src/` 下 34 个旧文件，顺便把 `src/utils/date.ts` 重构成了类写法。

## AC 实现映射

| AC 编号 | 代码落点 | 测试 |
|---|---|---|
| `AC-1` | `src/auth/login.service.ts` | TODO：后续补全 |
| `AC-2` | `src/pages/login/LoginPage.tsx` | `tests/unit/smoke.test.ts`（断言组件能渲染） |
| `AC-3` ~ `AC-5` | TBD | 同上 |

## 偏离设计

无。

## 自测证据

- `pnpm lint` 报了 3 个旧文件的 warning/error，和本次关系不大所以先忽略。
- `typecheck` 还没跑。
- `smoke.test.ts` 已通过。

## 遗留事项

- TODO：补齐锁定逻辑的并发测试。
