# 并行开发规范（Parallel）

框架默认**串行开发**以降低冲突与上下文开销。仅在满足严格前提的 L 级（或大型 M 级）工作项中，允许 CTO 调度多个 `dev` 实例并行实现不同子任务。

---

## 1. 允许并行的硬前提（缺一不可）

1. **接口契约已冻结**：`design.md` 的 `## 接口契约` 与 `## 数据模型` 已通过接手验收与 `adr` 闸门（有固定 commit hash）。
2. **文件写范围完全不重叠**：`design.md` 的 `## 任务拆分` 已将工作项拆分为多个子任务（`part-a`、`part-b`…），且各子任务的预计修改文件集合**交集为空**（包括共享类型文件、路由注册表、锁文件；若必须共享公共定义，先由串行前置子任务提交到工作项主分支，再分叉并行）。
3. **公共依赖已就绪**：如新增第三方包或数据库迁移文件，须在分叉并行前于 `wi/<ID>-<slug>` 上完成提交，避免多分支同时修改 `package.json`/lockfile。
4. **不超过 WIP 与预算限制**：并行实例仍受 `team.toml` `[budget].max_tokens_per_item` 约束，且每个开发实例只持 1 个子任务。

---

## 2. 分支命名与 Git Worktree 隔离

多个 `dev` 实例**禁止**共享同一工作目录，必须通过 `git worktree` 物理隔离工作区：

- **工作项主分支**：`wi/<ID>-<slug>`（例如 `wi/REQ-0012-billing`）
- **并行子分支**：`wi/<ID>-<slug>--<part>`（双连字符加子任务短名，例如 `wi/REQ-0012-billing--api`、`wi/REQ-0012-billing--web`）

### 2.1 创建 worktree（由 `cto` 执行）
```bash
# 确保当前在工作项主分支且工作区干净
git checkout wi/REQ-0012-billing

# 为各子任务创建独立 worktree（放在仓库外同级目录，避免污染仓库）
git worktree add ../wt-REQ-0012-api -b wi/REQ-0012-billing--api wi/REQ-0012-billing
git worktree add ../wt-REQ-0012-web -b wi/REQ-0012-billing--web wi/REQ-0012-billing
```

### 2.2 派单约束
CTO 给每个 `dev` 实例下发 `dispatch` 时，必须明确：
- **工作目录**：仅限其专属 worktree 路径（如 `../wt-REQ-0012-api`）。
- **子任务写范围（`write_scope`）**：在 `.agent-team/role-scopes.toml` 基础上进一步收窄为该子任务被分配的具体文件/目录列表。
- **制品写入约定**：为避免并发编辑 `impl-notes.md` 冲突，各并行实例先各自完成代码、单测与 `evidence/dev/<part>-*.log`，在回传中提供本部分的 AC 映射摘要；待全部子分支合回后，由最后一个收口实例（或主分支 `dev`）统一汇总写入 `impl-notes.md` 并跑全量 CI。

---

## 3. 合并顺序与冲突处理

1. **按依赖拓扑合回**：CTO 依据 `design.md#任务拆分` 确定合并顺序（通常为：共享契约/数据层 → 后端 API → 前端页面 → 联调胶水）。
2. **逐个合回工作项主分支**（由 `cto` 在主工作区执行）：
   ```bash
   git checkout wi/REQ-0012-billing
   git merge --no-ff wi/REQ-0012-billing--api -m "chore(merge): 合入 REQ-0012 api 子任务

   Work-Item: REQ-0012
   Role: cto"

   git merge --no-ff wi/REQ-0012-billing--web -m "chore(merge): 合入 REQ-0012 web 子任务

   Work-Item: REQ-0012
   Role: cto"
   ```
3. **冲突处理**：
   - 若出现意外文件冲突，CTO **不得**亲自改业务代码解冲突；应先 `git merge --abort`，派单对应 `dev` 在其子分支 `merge wi/<ID>-<slug>` 解冲突并重跑该子任务测试，再由 CTO 合回。
4. **合回后全量集成验证**：
   - 所有子分支合回 `wi/<ID>-<slug>` 后，CTO 派单 `dev` 在主分支汇总 `impl-notes.md` 并执行全量 `lint`、`typecheck`、`test`、`build`，确保跨模块联调全绿，之后再 `agentteam transition <ID> verifying`。

---

## 4. 清理 Worktree 与子分支

合回并确认无误后，CTO 清理临时 worktree 与子分支（工作项主分支 `wi/<ID>-<slug>` 保留直至合并到 `main`）：

```bash
git worktree remove ../wt-REQ-0012-api
git worktree remove ../wt-REQ-0012-web
git branch -d wi/REQ-0012-billing--api
git branch -d wi/REQ-0012-billing--web
```
