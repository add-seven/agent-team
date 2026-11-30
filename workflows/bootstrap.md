# 新项目启动阶段（Bootstrap）

适用于全新项目（`team.toml` 中 `project.kind = "greenfield"`）。在进入首个业务需求开发之前，必须先完成工程底座搭建并通过 `bootstrap` 人工闸门，避免在无 CI、无一键环境、无测试骨架的状态下盲目写业务代码。

---

## 1. 启动流程图

```mermaid
flowchart LR
  I["1. agentteam init<br/>--kind greenfield"] --> S["2. 架构选型确认<br/>(architect + human)"]
  S --> D["3. 搭建工程底座<br/>(devops + dev)"]
  D --> V["4. 全量命令自检<br/>(doctor + commands + env)"]
  V --> G["5. bootstrap 闸门<br/>(human 对话批准)"]
  G --> R["进入正常需求迭代"]
```

---

## 2. 执行步骤

### 步骤 1：初始化框架配置（`cto`）
1. 在空仓库或初始化后的 Git 仓库中运行：
   ```bash
   agentteam init --kind greenfield --name <project-name>
   ```
2. 创建启动期追踪工作项（使用 `DEBT` 或 `REQ`，建议 `REQ-0001-bootstrap` 设为 L 级或直接以 `REQ` 承载 `gates/bootstrap.md`）：
   ```bash
   agentteam new req bootstrap --title "项目工程底座初始化" --tier S --priority P0 --no-ui --branch
   ```
3. 与人类确认技术栈（前端、后端、数据库、包管理器、CI 平台）与 UI 工具（`penpot` / `figma` / `none`），填入 `.agent-team/team.toml` 的 `[project]`、`[stack]`、`[ui]`。

### 步骤 2：基础目录与架构约定（`architect`）
1. 派单 `architect` 产出初始工程结构规范：
   - `docs/memory/architecture.md`：目录分层、模块边界、依赖方向。
   - `docs/memory/conventions.md`：命名规范、错误处理、日志格式、测试组织约定。
   - 必要时通过 `agentteam scaffold <ID> adr --adr-slug tech-stack` 记录核心技术栈 ADR（`docs/memory/adr/0001-tech-stack.md`）。
2. 核对 `.agent-team/role-scopes.toml` 中 `[scopes.dev].write` 与 `[paths].sensitive` 是否与新项目目录匹配（如 `src/**`、`apps/**`、`services/**`）。

### 步骤 3：搭建 CI、一键环境与测试骨架（`devops` + `dev`）
1. **`devops` 负责**：
   - 配置一键本地环境：`docker-compose.yml`（或 `compose.yaml`）、种子数据脚本（仅含假数据与测试账号），并填写 `team.toml` 的 `[env]`（`up`、`seed`、`down`、`url`、`test_accounts`）。
   - 配置 `.github/workflows/ci.yml`（跑 `install`、`lint`、`typecheck`、`test`、`build`、`sast`、`deps_audit`）与 `agent-guard.yml`（跑 `agentteam guard --range BASE..HEAD`）。
   - 确认 `.githooks/` 可执行且仓库启用了 `core.hooksPath = .githooks`。
2. **`dev` 负责**：
   - 初始化最小可运行工程骨架（如健康检查接口 `/health`、首页占位页）。
   - 初始化单元测试与 E2E 测试骨架，各包含至少 1 条可通过的冒烟测试。
   - 完善 `team.toml` 的 `[commands]`（`install`、`lint`、`typecheck`、`test`、`e2e`、`build`、`sast`、`deps_audit`）。

### 步骤 4：全量命令与环境验收（`cto` + `qa`）
必须真实执行以下检查并将日志保存到 `docs/work/<ID>-bootstrap/evidence/`：
1. `agentteam doctor` 退出码为 `0`（无错误）。
2. `team.toml` 中 `[commands]` 所有非空命令逐一运行通过（退出码为 `0`）。
3. `team.toml` 中 `[env]` 的 `up` → `seed` → 访问 `url` 健康检查 → `e2e` 冒烟 → `down` 完整闭环通过。
4. 验证分支保护与钩子生效：尝试一次非法 commit（缺少 `Role:` trailer 或越界文件），确认 `commit-msg` 钩子拦截退出 `1`；确认代码托管平台已为 `main` 开启分支保护（禁止直接推送、要求 CI 全绿与至少 1 人 Approve）。

### 步骤 5：过 `bootstrap` 人工闸门（`cto` → `human`）
1. CTO 运行 `agentteam gate request <ID> bootstrap`，呈交一页摘要（技术栈、命令验证表、一键环境验证日志、分支保护确认）。
2. 人类在对话中回复「批准 + 理由」后，CTO 执行：
   ```bash
   agentteam gate record <ID> bootstrap --decision approved --approver "<人名>" --quote "<原话>"
   ```
3. 合并启动分支到 `main`（仍走 PR 平台批准），打 tag `wi/<ID>`，关闭启动工作项。此后正式进入业务需求迭代。

---

## 3. 完成准出清单（全部满足方可发起 `bootstrap` 闸门）

- [ ] `agentteam doctor` 返回 0，无配置错误。
- [ ] `team.toml` 中 `[stack]`、`[commands]`、`[env]`、`[paths].sensitive` 已按项目填实。
- [ ] 一键本地环境 `up` → `seed` → 冒烟访问 → `down` 有真实命令与退出码 0 日志。
- [ ] CI 工作流（`ci.yml` 与 `agent-guard.yml`）已在远端跑绿至少一次。
- [ ] `main` 分支保护已配置（强制 PR + CI 检查 + 禁止 force push）。
- [ ] `docs/memory/` 基础文件（`architecture.md`、`conventions.md`、`glossary.md`、`pitfalls.md`）已初始化。
