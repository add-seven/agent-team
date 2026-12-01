# 项目工程与代码约定

以下约定基于源提交 `4fb6c9a` 和当前项目接入配置。

## 目录与命名规范

- CLI 入口和命令说明位于 `scripts/agentteam.py` 与 `scripts/CLI.md`。命令逻辑按职责放入 `scripts/lib/*_cmd.py`，共享 Git 和 TOML 逻辑分别位于 `git_utils.py`、`toml_io.py`。
- 通用流程、契约和项目初始化模板位于 `workflows/` 与 `templates/`。本仓库自接入产生的项目规则位于 `.agent-team/`，项目经验位于 `docs/memory/`。通用框架的变更从根目录源文件起步。
- 工作项目录使用 `docs/work/<ID>-<slug>/`。工作项 ID、制品命名、`+++` TOML 头部及提交 trailer 采用 [框架约定](../../CONVENTIONS.md)。分支存储边界见 [ADR-0001](adr/0001-dedicated-git-state-branch.md)。

## 接口与错误处理规范

- 常用子命令支持 `--repo` 选择项目、`--json` 输出结构化结果。`AppContext.emit` 负责输出形式，命令函数用整数退出码反映结果。入口捕获 `UsageError`、`FrontMatterError` 和 `GitError`，写入标准错误并返回 2；单个校验器的退出约定见 CLI 文档。
- 工作项证据以相对路径引用日志，输入制品以提交版本标识。生成代码或日志时遵循项目的凭证边界与角色路径白名单。

## 测试约定

- 在仓库根运行 `python3 -B -m unittest discover -s tests`。测试使用 `test_*.py` 命名，公共工具位于 `tests/helpers.py`。
- 涉及 Git 状态、闸门和迁移的测试，通过临时仓库与合成输入隔离真实项目。可用 `tests/test_local_dual_branch_trial.py` 定位双分支演练回归。

## 代码质量与工具配置

- 项目配置当前登记现有 `unittest` 命令。是否执行其他质量命令以 `.agent-team/team.toml` 和实际证据为准。
- 仓库钩子和 CI 入口调用固定 Kit。提交前按工作项精确暂存角色文件，保留 `Work-Item` 与 `Role` trailer；通过 `agentteam transition` 记录状态迁移。
