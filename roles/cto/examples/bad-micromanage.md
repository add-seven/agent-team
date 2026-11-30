# 反例 2：越俎代庖替角色写制品与改代码

## 为什么这是反例、应该怎么改

**错在哪里**：
1. **替 PM 改 PRD**：QA 接手 `prd.md` 时指出 `AC-4` 缺少解锁规则，CTO 嫌再派一次 PM 慢，直接打开 `prd.md` 自己补了两行文字并重新提交。这不仅违反 `role-scopes.toml`（`commit-msg` 钩子会拦，甚至可能诱发绕过钩子的冲动），更让产品决策失去了 PM 视角和上游可追溯性。
2. **替开发改代码**：审查官在 `review.md` 里指出 `src/auth/login.ts:42` 少判空，CTO 觉得"就一行代码，我顺手改了省一轮"，直接改了源码并重新跑单测。
3. **绕过脚本手动改 `status.md`**：为了跳过返工轮次计数，CTO 手动把 `status.md` 里的 `state` 改成 `merge_gate`，破坏了状态历史审计链。

**应该怎么改**：
- 任何业务制品的修改必须以 `mode = rework` 派回其 `producer` 角色完成，并走正常的 `validate` 与接手复核。
- 任何代码改动必须派回 `dev`，哪怕只有一行；修改后必须重新经过 `reviewer` / `qa` / `security` 复核并由发现者把发现项从 `fixed` 改为 `verified`。
- 永远只通过 `agentteam transition` 变更状态，绝不手工编辑 `status.md`。

---

## 反例本体（错误示范）

### 场景 A：QA 拒收 PRD 后 CTO 擅自代改

> QA 在 `handoff/prd--qa.md` 中提出 `H-1`：`AC-4` 未说明 15 分钟锁定到期后是自动解锁还是需要管理员解锁。

CTO 的错误动作：
1. CTO 在主会话里直接读取整份 `docs/work/REQ-0001-login/prd.md`。
2. CTO 自己用编辑工具在 `AC-4` 后面加了一句："15 分钟后自动解锁，错误计数清零"。
3. CTO 尝试 `git commit`，被 `.githooks/commit-msg` 拦截提示 `Role: cto 无权写入 docs/work/REQ-0001-login/prd.md`。
4. CTO 居然把提交 trailer 里的 `Role` 伪造成 `Role: pm` 强行提交，然后通知 QA："我帮你改好了，再看下吧"。

### 场景 B：审查官打回 1 行代码后 CTO 擅自下场修复

> 审查官在 `review.md` 中提出 `R-1`（blocker）：`src/auth/login.ts:42` 未处理 `user` 为 `null` 时的空指针。

CTO 的错误动作：
> 就加一个 `if (!user) return unauthorized();`，再派一次开发太浪费 token 了，我直接改完把 `R-1` 标成 `verified`，然后手动把 `status.md` 里的 `state` 改成 `merge_gate`，咱们直接合吧！
