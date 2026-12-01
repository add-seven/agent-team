# 系统架构现状

2026-12-01 接入基线，框架源提交 `4fb6c9a`，框架版本 `0.5.0`。

## 系统概览

本仓库提供可复用的九角色研发协作框架。Coding Agent 宿主负责会话与子 Agent 调度，项目文件用于角色交接，Python 3.11+ CLI 校验制品、推进状态和记录闸门。可选的内置看板通过本地 HTTP 服务或静态 HTML 展示项目进度。

## 核心模块与边界

| 模块 | 职责与依赖 |
| --- | --- |
| `SKILL.md`、`roles/`、`checklists/` | 定义调度、角色边界、接手试做与验收标准，供宿主加载。 |
| `scripts/agentteam.py`、`scripts/lib/context.py` | 解析参数、确定项目根和 Kit 根，分发命令。上下文加载 Kit 契约、项目配置与状态存储。 |
| `scripts/lib/workitem_cmd.py`、`state_cmd.py`、`validate_cmd.py` | 生成工作项与制品、执行状态机、校验 TOML 头部及证据引用。 |
| `scripts/lib/state_store.py`、`state_branch_cmd.py` | 封装 Git 状态存储、旧工作树兼容、状态迁移和远端同步。 |
| `scripts/lib/board_data.py`、`board_server.py`、`scripts/board_ui/` | 聚合状态与制品，提供本地看板和静态导出。服务端写操作复用工作项、状态和闸门命令。 |
| `scripts/lib/security_cmd.py`、`execution_gates.py` | 执行角色写范围、提交与密钥检查，验证受控入口传入的合并候选或生产产物。 |

主要数据流为宿主或 Git 钩子调用 CLI，CLI 按项目配置读取 Git 状态及业务分支制品，再返回命令结果、更新状态或生成看板。Git 和可选外部平台能力由各自入口提供。

## 数据存储与外部依赖

- 独立状态分支 `agent-team/state` 保存 `status.md`、`gates/*.md` 和 `ledger.md`。工作项 `meta.toml`、制品与证据随业务分支版本化。传统项目可使用工作树状态模式。见 [ADR-0001](adr/0001-dedicated-git-state-branch.md)。
- 框架运行用 Python 标准库和 Git。Git 承载状态、审计历史和业务分支制品，无应用数据库、缓存或消息队列。远端同步及外部审批由项目选择。

## 部署与运行环境

- 本地入口为 Python 和 Git。项目日常使用 `python3 -B .agent-team/kit/scripts/agentteam.py`。开发框架本身的测试从仓库根执行 `python3 -B -m unittest discover -s tests`。
- 钩子与 CI 模板调用固定 Kit；通用源文件位于仓库根，项目自身的接入配置位于 `.agent-team/`。CLI 与本地看板可在无业务应用实例或测试账号的环境运行。
- 已确认受控合并与生产产物校验器在源提交中存在。接入配置的 `merge_targets` 和 `production_targets` 为空，当前接入证据范围为本地。

## 已知架构约束

- 契约与状态机分别由 `workflows/contracts.toml` 和 `workflows/states.toml` 定义。项目执行以运行的 Kit 副本和项目配置为准。
- `592f23a` 引入独立状态分支。合并、发布、关闭三个事实分别记账，`a73b633` 增加合并后归档直接关闭路径。人工平台审批仍由受控入口承担。
- `3949832` 新增执行门禁校验。`4f56305` 新增隔离仓库双分支演练。演练结论适用于其测试环境。
