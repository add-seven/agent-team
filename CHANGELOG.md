# Changelog

本文件记录 `agent-team` 框架的演进，遵循语义化版本（SemVer）：
- **MAJOR**：契约不兼容（如 `contracts.toml` 字段变更、制品必需章节变更、目录结构调整）；必须附带 `migrations/vX-to-vY.md`。
- **MINOR**：向后兼容的新增能力（新角色、新工作流、新检查项、新 CLI 命令）。
- **PATCH**：措辞优化、经验条目（`lessons.md`）、校准样例、bug 修复。

## [0.5.0] - Unreleased

### Added
- 需求和技术债完成适用的审查、验收、合并与归档后，可从 `merge_gate` 直接进入 `closed`。已处于 `releasing` 的工作项也可完成归档后结项。

### Changed
- 生产发布按项目排期执行。实际部署仍须通过适用的 `prod` 审批和生产产物校验。
- 看板生命周期按实际经过的状态展示发布阶段，并在有发布活动或记录时展示相应制品与审批信息。

## [0.4.1] - 2026-12-01

### Fixed
- 修复看板全局「待办清单」把已关闭（`closed`）工作项的历史条目计入待办数的问题：全局待办现在只汇总非终态活跃工作项。
- 修复 `impl-notes.md` 处于 `in_review`（已满足 `states.toml` `artifact_ready` 门槛）却被误标为「正在执行」，以及 `review`/`test-report`/`security` 一次通过时不存在的返工接手记录（`handoff/*--dev.md`）被误标为「未开始」的问题。
- 独立状态分支（`mode = "branch"`）下看板新增兜底扫描：若工作区或其他本地分支存在尚未迁入 `agent-team/state` 的新工作项，不再静默遗漏，而是展示并标注 `未迁入状态分支` 警告。
- 修复看板「待办清单」类别胶囊标签在窄列下竖向折行的样式问题（`.pill` 增加 `white-space: nowrap`）。

## [0.4.0] - 2026-12-01

### Added
- **独立 Git 状态分支架构（`agent-team/state`）**：新增 `scripts/lib/state_store.py` 与 `scripts/lib/state_branch_cmd.py`，通过无工作树 Git plumbing（`hash-object` / `mktree` / `commit-tree` / `update-ref`）配合跨 worktree 文件锁读写孤立状态分支，将动态流程状态（`status.md`、`gates/*.md`、`ledger.md`）与业务代码分支彻底解耦；业务分支仅保留代码绑定制品与静态 `meta.toml`。
- 新增 `agentteam state` 命令族：`init`、`show`、`set`（白名单字段更新，禁直接改 `state`）、`migrate`（扫描工作区与全部本地分支一键收敛迁移）、`pull`、`push`、`log`。
- `team.toml` 新增 `[state]` 配置段（新项目默认 `mode = "branch"`；存量未配置项目自动兼容 `mode = "worktree"`），`agent-guard.yml` 模板自动拉取远端 `agent-team/state`，`verify-merge` 兼容 `meta.toml` 不可变范围绑定。
- 进度看板 `--serve` 在 `branch` 模式下支持跨任意业务分支直接审批闸门、推进状态和结项，不再需要 `closeout` 二次业务分支。

### Fixed
- 修复传统 `worktree` 模式下 `agentteam board` 只扫描 `wi/*` 与 `hotfix/*` 分支导致漏掉 `develop`/`main`/`codex/*` 等分支最新状态的问题，并在工作树 `status.md` 落后于其他分支时在看板展示「工作树滞后」提醒。

## [0.3.0] - 2026-12-01

### Added
- 新增零外部依赖的交互式进度看板与半交互式控制面（`agentteam board --serve`）及离线单文件 HTML 快照导出（`agentteam board --html [PATH]`）。
- 新增统一看板数据聚合与健康度量引擎 `scripts/lib/board_data.py`：支持跨分支工作项聚合、WIP 严格槽位统计（`wip.in_progress`）、工作项三态分类（未开始 / 正在执行 / 已完成）、生命周期阶段步进条、需求 AC 与设计任务拆分自动提取、全局执行待办清单、团队健康指标（一次接手/验证/闸门通过率、阶段平均耗时与阻塞占比、缺陷逃逸溯源分布）与 9 角色配置/负载矩阵，并严格落实敏感安全缺陷全量脱敏。
- 新增本地标准库 HTTP 服务 `scripts/lib/board_server.py` 与零构建 5 模块前端 `scripts/board_ui/`：默认绑定 `127.0.0.1`，内置会话 CSRF Token、Origin 校验、跨分支写保护（`409`）及 `platform` 闸门二次确认，所有写操作复用既有 CLI 校验且绝不自动 `git commit` / `git push`。
- `team.toml` `[board]` 新增可选配置 `html_output = "docs/work/BOARD.html"`。

## [0.2.0] - Unreleased

### Added
- 新增可接入受控执行入口的 `verify-merge` 和 `verify-release`，分别核对实际合并候选和获批部署产物。项目可独立启用，GitHub 接入可选。

## [0.1.5] - 2026-11-30

### Changed
- `templates/project/agent-team/team.toml` 中的 `[models]` 与 `[role_models]` 默认改为空（保留注释示例），新项目默认继承当前宿主模型，按需取消注释启用分角色模型路由。

## [0.1.4] - 2026-11-30

### Added
- 新增 `agentteam adr-index` 命令，自动扫描 `docs/memory/adr/NNNN-*.md` 生成并同步 `docs/memory/adr/README.md` 索引表（兼容已有无标记的 `README.md`）。
- `agentteam scaffold <ID> adr` 创建 ADR 后自动同步索引表。
- `agentteam doctor` 新增检查项：若有 ADR 文件未收录在 `docs/memory/adr/README.md` 中，自动提示运行 `agentteam adr-index`。

## [0.1.3] - 2026-11-30

### Added
- 模型分层与分角色路由配置：`team.toml` 新增 `[models]`（逻辑档位别名映射）与 `[role_models]`（支持 `primary`、`s_tier`、`fallback`），默认配置为 GPT Pro / GPT Fast + Gemini Pro / Gemini Fast 零额外成本异模型组合。
- `dispatch.md` 新增 `model` 字段，`SKILL.md` 补充按级别选模、限流降级与跨宿主文件总线接力说明。
- `agentteam doctor` 新增校验 `[role_models]` 角色名与 `[models]` 别名引用一致性。

## [0.1.2] - 2026-11-30

### Added
- 角色自固化技能机制：各角色可将可复用多步骤工作起草为 `docs/memory/skills/<role>/<slug>.md`（`draft`），经 CTO 核对且人确认后激活（`active`）并挂载到 `team.toml [role_skills]`，跨项目通用项可提升至框架 `roles/<role>/skills/`。
- 新增技能模板 `templates/work-item/role-skill.md`、项目记忆目录说明 `templates/project/memory/skills/README.md`，并在 `role-scopes.toml` `[common]` 放开各角色对自身技能目录 `docs/memory/skills/{role}/**` 的写权限。
- `workflows/memory.md` 新增 §6 角色自固化技能规范；`SKILL.md` 派单与关闭流程同步接入。
- `agentteam doctor` 新增校验 `team.toml [role_skills]` 中项目技能的存在性、`status = "active"` 与 `owner_role` 一致性（自动拦截未审核的 `draft` 或跨角色挂载）。

## [0.1.1] - 2026-11-30

### Added
- 内置方法论协议目录 `methods/`：新增 `methods/grill-me.md`（PM / 架构师决策树追问澄清）与 `methods/tdd.md`（开发 Red → Green → Refactor 纪律）。
- 分角色 Skill 白名单机制：`team.toml` 新增 `[role_skills]`，`dispatch.md` 新增 `allowed_skills` 与优先级规则，`contracts.toml` 补充 `recommended_skills`。
- `agentteam init` / `upgrade` 自动同步 `methods/` 至 `.agent-team/kit/methods/`，`agentteam doctor` 校验 `[role_skills]` 角色名与内置方法论路径。

## [0.1.0] - 2026-11-30

### Added
- 完整的 9 角色定义体系（`roles/{cto,pm,architect,ui,dev,reviewer,qa,security,devops}/`），每角色含 `role.md`、`standards.md`、1 个好样例 + 2 个反例、`lessons.md`。
- 单一权威契约 `workflows/contracts.toml` 与状态机 `workflows/states.toml`，以及约定文档 `CONVENTIONS.md`。
- 完整流程文档：S/M/L 分级与流程、分诊、新项目启动（bootstrap）、旧项目接入（onboarding）、人工闸门、返工与升级、worktree 并行、L 级评审会、Git 规范、缺陷与热修、节奏控制、Penpot UI 流程、记忆层与经验回流、度量与基准。
- 接手标准（`checklists/ready/`）、产出方自检（`checklists/done/`）与对抗式检查清单（review / security / qa-blackbox / release）。
- 全部工作项制品模板、交接模板与项目初始化模板。
- 零依赖 Python 3.11+ CLI（`scripts/agentteam.py`），涵盖初始化、升级、建单、脚手架、校验、状态迁移、闸门、写权限检查、提交检查、密钥扫描、CI 守卫、看板、台账、自检。
- Git 钩子模板（`pre-commit`、`commit-msg`、`pre-push`）与 GitHub Actions 模板（`ci.yml`、`agent-guard.yml`）。
- 3 个基准回归场景（`benchmarks/`）。
