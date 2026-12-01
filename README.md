# agent-team

一个通用、可复用的 **9 角色 AI 研发团队框架**，运行在现有 Coding Agent 宿主（Antigravity / Claude Code / Codex 等）之上，以 **Skill + Subagent + 项目规则文件 + 确定性脚本** 实现。

## 核心设计

- **星型 + 文件总线**：主会话作为 CTO（只调度、不写业务代码），其余 8 个角色作为上下文隔离的子 Agent，角色间只通过仓库内的文档制品交接。
- **三层分离**：框架层（本仓库，作为全局 Skill 加载） / 项目配置层（`.agent-team/`） / 项目记忆层（`docs/memory/`）。
- **下游验收（DoR + 试做）**：每个制品由下游角色定义接手标准，并通过“试做”验证材料是否可开工，拥有拒收权。
- **证据驱动与硬约束**：完成只认证据（命令 + 退出码 + 日志）；写权限、提交规范、密钥扫描由本地 Git 钩子与 CI `agent-guard` 强制把关；合并与生产部署必须由人在代码托管平台/CI 上亲自批准。
- **零依赖脚本**：`scripts/agentteam.py` 仅使用 Python 3.11+ 标准库（`tomllib` 等）。

## 9 个角色

| 角色 ID | 名称 | 核心职责 |
|---|---|---|
| `cto` | CTO / 总指挥 | 调度、定级、核对证据、推进状态机、裁决冲突、发起人工闸门 |
| `pm` | 产品经理 | 产出带可验证 AC 的 PRD，明确目标与非目标 |
| `architect` | 系统架构师 | 系统设计、接口契约、任务拆分、不可逆决策 ADR |
| `ui` | UI 设计工程师 | Penpot 设计稿（唯一写权限）、快照导出图与 `ui-spec.md` 状态索引 |
| `dev` | 全栈开发工程师 | 按契约最小清晰实现、单元测试、`impl-notes.md` 与自测证据 |
| `reviewer` | 独立代码审查官 | 上下文隔离的代码审查（只读只打回，不看开发推理过程） |
| `qa` | QA 测试工程师 | 黑盒验收（不看源码与 diff），按 AC 设计并执行测试、记录证据 |
| `security` | 安全工程师 | 威胁建模、漏洞与扫描复核（L 级或命中敏感路径时强制介入） |
| `devops` | DevOps 工程师 | 新项目 CI/一键环境、旧项目 CI 基线、发布与回滚方案、事故止损 |

## 快速开始

### 1. 安装为全局 Skill

将本仓库软链接到宿主的全局 skills 目录（例如 `~/.agents/skills/agent-team`）：

```bash
ln -s /path/to/agent-team ~/.agents/skills/agent-team
```

### 2. 在目标项目中初始化

在你的项目根目录运行：

```bash
# 新项目
python3 ~/.agents/skills/agent-team/scripts/agentteam.py init --kind greenfield --name my-app

# 已有项目
python3 ~/.agents/skills/agent-team/scripts/agentteam.py init --kind brownfield --name my-app
```

初始化会生成：
- `.agent-team/team.toml` 与 `role-scopes.toml`（请按项目实际命令与目录调整）
- `.agent-team/kit/`（固定版本的脚本、契约、状态机与模板副本，供钩子和 CI 使用）
- `.githooks/`（并自动配置 `core.hooksPath=.githooks`）
- `.github/workflows/ci.yml` 与 `agent-guard.yml`
- `AGENTS.md`（规则文件）与 `docs/memory/`、`docs/work/` 骨架

### 3. 启动 CTO 会话

在目标项目中打开 Coding Agent 主会话，触发 `agent-team` Skill。CTO 会自动执行：
1. `agentteam doctor`（自检环境与版本）
2. `agentteam board`（查看待处理与在途工作项）
3. 新项目先走 `workflows/bootstrap.md`，已有项目先走 `workflows/onboarding.md`，通过对应人工闸门后开始接需求。

## 常用命令

所有命令在项目根目录通过项目内的 kit 执行：

```bash
alias agentteam='python3 .agent-team/kit/scripts/agentteam.py'

agentteam doctor                                         # 环境与契约自检
agentteam board --write                                  # 刷新 Markdown 看板
agentteam board --serve                                  # 启动本地交互式进度看板（Web UI）
agentteam board --html                                   # 导出单文件离线 HTML 进度看板
agentteam new req login --title "邮箱密码登录" --tier M --ui --branch
agentteam scaffold REQ-0001 prd                          # 生成制品骨架
agentteam validate REQ-0001                              # 校验制品
agentteam check REQ-0001                                 # 查看可走的迁移
agentteam transition REQ-0001 defining --by cto --reason "定级 M"
agentteam gate request REQ-0001 prd                      # 发起闸门审批
agentteam gate record REQ-0001 prd --decision approved --approver "名字" --quote "批准"
agentteam findings REQ-0001 --open                       # 查看未关闭发现项
agentteam ledger REQ-0001 --write                        # 生成台账数据
agentteam state migrate --delete-worktree-copies         # 存量项目一键迁移到独立状态分支
agentteam state push / pull                              # 同步独立状态分支 agent-team/state
agentteam upgrade                                        # 从全局框架升级 kit
```

完整命令说明见 [scripts/CLI.md](scripts/CLI.md)，框架约定见 [CONVENTIONS.md](CONVENTIONS.md)。

## 目录结构

```
agent-team/
├── SKILL.md            # CTO 调度入口
├── CONVENTIONS.md      # 标识符、头部、章节、提交约定
├── VERSION / CHANGELOG.md
├── roles/<role>/       # 9 个角色（role.md / standards.md / examples/ / lessons.md）
├── workflows/          # contracts.toml / states.toml 与 16 份流程文档
├── checklists/         # ready/ (DoR) / done/ (DoD) / 对抗式检查清单
├── templates/          # work-item/ / handoff/ / project/
├── scripts/            # agentteam.py 与 lib/
├── benchmarks/         # 基准回归场景
├── migrations/         # MAJOR 版本迁移指引
└── tests/              # 脚本单元测试
```
