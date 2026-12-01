# Git、权限与框架版本规范

本文件规范分支模型、提交时机、提交信息格式、禁止命令、推送权限、`AGENT_TEAM_ROLE` 环境变量、证据文件大小与 LFS，以及框架语义化版本与 `.agent-team/kit/` 固定策略。

---

## 1. 分支模型

- **`main`**（或 `team.toml` `[git].base_branch`）：受保护主干，**禁止直接提交与直接推送**，只能通过 PR 由 `human` 在平台批准后以 `--no-ff` 合入。
- **`wi/<ID>-<slug>`**：工作项主分支（如 `wi/REQ-0001-login`）。**制品（`docs/work/<ID>-<slug>/`）与业务代码在同一分支演进**，确保审阅 PR 时文档、证据与代码版本严格绑定。
- **`wi/<ID>-<slug>--<part>`**：并行开发子分支（见 `workflows/parallel.md`），经独立 worktree 开发后由 `cto` 以 `--no-ff` 合回 `wi/<ID>-<slug>`。
- **`hotfix/<ID>-<slug>`**：P0 线上紧急缺陷分支（如 `hotfix/BUG-0007-token-expiry`），从 `main` 切出，修复验证后走 PR 合入 `main`。
- **`agent-team/state`**（独立状态分支，默认由 `team.toml [state].mode = "branch"` 启用）：无工作树孤立分支，作为全局唯一的状态真相源，统一存储 `work/<ID>-<slug>/status.md`、`gates/*.md`、`ledger.md`。业务分支只保留代码、制品、证据与静态 `meta.toml`，**状态不再随切分支漂移，PR 合入主干后也无需再开 `closeout` 分支或第二个 PR 来写 `closed`**；通过 `agentteam state pull / push` 与远端同步。
- **合并后清理**：PR 合入 `main` 后，由 `cto`（或平台自动化）在合并提交上打 tag `wi/<ID>`（如 `wi/REQ-0001`），随后删除已合并的工作分支，并直接在 `agent-team/state` 完成 `releasing → released → closed` 结项与 `agentteam state push`。

---

## 2. 提交时机与提交人

| 时机 | 责任角色 | 说明 |
|---|---|---|
| 创建工作项 | `cto` | 提交 `status.md`、`ledger.md` 及初始主制品 |
| 角色交付制品 | 该产出角色 | **未提交的制品不得作为下游输入**（`agentteam hash` 会拒收未提交文件） |
| 接手验收结论 | 接手方角色 | 提交 `handoff/<artifact>--<role>.md` |
| 闸门请求/记录与状态迁移 | `cto` | 提交 `gates/<gate>.md` 与 `status.md`；闸门通过时可附 `Approved-By: <人名>` |
| 开发实现 | `dev` | 按逻辑步骤原子提交（每次提交可编译、不破单测），完成后提交 `impl-notes.md` 与证据 |
| 每轮返工 | 被打回角色 | **追加新提交**，绝不 `amend` 或 `rebase` 已被审查/引用的提交 |
| 验证报告 | `reviewer` / `qa` / `security` | 提交各自验证制品与证据 |
| 发布 / 关闭 | `devops` / `cto` | 提交 `release.md`、更新后的 `ledger.md` 与 `docs/memory/` |

---

## 3. 提交信息规范

由 `.githooks/commit-msg` 调用 `agentteam commit-msg` 本地校验，并由 CI 的 `agentteam guard --range BASE..HEAD` 逐提交复核：

```text
<type>(<scope>): <summary ≤72 字符>

<可选正文：说明为什么这么改，而非复述 diff>

Work-Item: REQ-0001
Role: dev
Stage: implement
Round: 2
Refs: AC-2, review.md#R-1
Evidence: docs/work/REQ-0001-login/evidence/dev/test-r2.log
```

- **合法 `type`**：`feat`、`fix`、`refactor`、`perf`、`test`、`docs`、`design`、`ci`、`build`、`chore`、`revert`。
- **必填 trailer**（按 `team.toml` `[git].require_trailers`）：
  - `Work-Item`：工作项 ID（如 `REQ-0001`），框架维护或无工作项提交填 `none`。
  - `Role`：必须是合法角色 ID（`cto` `pm` `architect` `ui` `dev` `reviewer` `qa` `security` `devops` `human`）。
- **权限联动**：`commit-msg` 与 CI `guard` 会读取提交中的 `Role:` trailer，调用 `agentteam scope --role <Role>` 检查本次提交的所有改动文件是否全部落在 `.agent-team/role-scopes.toml` 允许的白名单内（且未命中 `deny`）。

---

## 4. 禁止命令清单

以下 Git 操作在框架内**一律禁止**：
1. `git push --force` / `git push -f` / `--force-with-lease`（保护审计链路与上游 hash 引用）。
2. `git commit --no-verify` / `git push --no-verify`（绕过钩子视同违规，CI `agent-guard` 仍会拦截）。
3. 修改 `git config core.hooksPath` 或擅自禁用/篡改 `.githooks/`（仅 `devops` 有权按规范维护钩子）。
4. 对已推送或已被下游/审查引用的提交执行 `git commit --amend`、`git rebase`、`git reset --hard`。
5. 直接在 `main` 分支提交或推送。
6. `git add -A` / `git add .`（必须显式暂存明确文件路径，防止误提交密钥、临时文件或越界文件）。

---

## 5. 推送权限与 `AGENT_TEAM_ROLE` 环境变量

### 5.1 推送权限
- 默认只有 `team.toml` `[git].push_allowed_roles` 中列出的角色（默认 `["cto", "human"]`）允许执行 `git push`。
- 其他子 Agent（`pm`、`architect`、`ui`、`dev`、`reviewer`、`qa`、`security`、`devops`）只在本地工作分支做 `git commit`，**禁止自行 `git push`**，统一由 `cto` 核对 `validate` 与 `scope` 后推送。

### 5.2 `AGENT_TEAM_ROLE` 环境变量
- 钩子（`.githooks/pre-push`、`.githooks/pre-commit` 等）通过环境变量 `AGENT_TEAM_ROLE` 识别当前执行者角色：
  - CTO 推送时显式传入：`AGENT_TEAM_ROLE=cto git push -u origin wi/REQ-0001-login`
  - 人类在本地终端操作时可设置 `export AGENT_TEAM_ROLE=human`（或未设置时按项目钩子约定处理，禁止子 Agent 伪造 `AGENT_TEAM_ROLE=cto` 或 `human`）。
- `pre-push` 钩子检查 `AGENT_TEAM_ROLE` 是否在 `push_allowed_roles` 内，且拦截直接推送到 `base_branch`（`main`）。

---

## 6. 证据文件大小与 Git LFS

为防止大体积日志或录屏撑爆仓库：
1. **单文件大小上限**：由 `team.toml` `[git].max_file_kb` 控制（默认 `1024` KB，即 1 MB）。`pre-commit` 钩子会拒绝超过上限的非 LFS 普通文件。
2. **日志瘦身**：测试与扫描日志保留摘要、命令、退出码与失败上下文；超长全量日志应精简或只保留关键片段，避免把数 MB 的冗余 stdout 提交入库。
3. **二进制与录屏使用 LFS**：`team.toml` `[git].lfs_patterns` 默认配置 `docs/work/*/evidence/**/*.mp4`、`*.mov` 走 Git LFS；`ui` 导出的 Penpot PNG 截图应压缩至合理分辨率（单张 ≤ 1 MB）。

---

## 7. 框架语义化版本与 `.agent-team/kit/` 固定策略

### 7.1 语义化版本（SemVer）
框架版本记录在框架根目录 `VERSION` 与项目 `team.toml` 的 `framework = "agent-team@X.Y.Z"` 中：
- **MAJOR（主版本）**：契约不兼容变更（如 `contracts.toml` 必填字段、必需章节、`states.toml` 状态名变更）。发版必须附 `migrations/vX-to-vY.md` 迁移指南。
- **MINOR（次版本）**：向后兼容的新增能力（新 CLI 子命令、新可选配置项、新检查项）。
- **PATCH（修订版）**：提示词优化、角色 `lessons.md` 扩充、样例更新、脚本 bug 修复。

### 7.2 `.agent-team/kit/` 版本固定
- `agentteam init` 会把全局框架的 `scripts/`、`workflows/contracts.toml`、`workflows/states.toml`、`templates/work-item/`、`templates/handoff/`、`VERSION` 复制到项目的 `.agent-team/kit/` 中并提交入库。
- **钩子与 CI 永远调用项目内的 `python3 .agent-team/kit/scripts/agentteam.py`**，不依赖宿主机全局路径，确保项目版本固定且 CI 环境离线可复现。
- **启动校验**：`agentteam doctor` 会比对 `team.toml` 的 `framework` 与 `.agent-team/kit/VERSION`：
  - MAJOR 不一致：报错退出 `1`，拒绝继续运行。
  - MINOR/PATCH 不一致：打印警告，提示评估是否升级。
- **显式升级**：在项目根执行 `agentteam upgrade` 用全局框架更新 `.agent-team/kit/` 与 `team.toml`；若跨 MAJOR 版本，CLI 会打印 `migrations/` 文档路径并要求加 `--yes` 确认。
