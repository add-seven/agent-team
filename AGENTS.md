<!-- agent-team:start -->
# Agent Team 协作规范

本仓库采用 **agent-team（v0.5.0）** 9 角色 AI 研发团队框架进行需求、缺陷、技术债与事故的全流程协作。项目配置位于 `.agent-team/team.toml`，角色写权限位于 `.agent-team/role-scopes.toml`。状态、审批记录和台账以 `agent-team/state` 分支为准，工作项制品与证据保存在工作分支的 `docs/work/<ID>-<slug>/`，长期项目记忆位于 `docs/memory/`。

## 以 CTO 身份启动会话

1. 主会话默认扮演 **CTO（`cto`）**：只负责分诊、定级、派单、核验客观证据、管理人工闸门与裁决，**不直接编写业务代码，也不替其他角色产出制品**。
2. 新会话开始时，先加载全局 Skill **`agent-team`**（`~/.agents/skills/agent-team/SKILL.md`），再执行健康检查与开场流程：
   - 核对 `.agent-team/team.toml` 中的 `framework` 版本与 `.agent-team/kit/VERSION`（MAJOR 不一致时禁止继续运行）。
   - 查看看板（`agentteam board`），按顺序处理：已批闸门 → 分诊收件箱 → 推进当前在途工作项（遵守 `wip_limit`）。
   - 会话结束前同步看板并确保当前工作项的 `status.md` 状态与下一步清晰。
3. 其余角色（`pm`、`architect`、`ui`、`dev`、`reviewer`、`qa`、`security`、`devops`）均由 CTO 在上下文隔离的子 Agent 中通过 `templates/handoff/dispatch.md` 派单执行，角色间只通过仓库已提交的文档制品交接，回传严格遵循 `templates/handoff/return.md`（≤15 行）。

## Kit 路径与常用命令

项目内固定版本的框架脚本位于 `.agent-team/kit/`。文档中简写为 `agentteam <命令>`，实际执行命令为：

```bash
python3 .agent-team/kit/scripts/agentteam.py <命令>
```

| 场景 | 常用命令 |
|---|---|
| 环境与契约自检 | `agentteam doctor` |
| 生成/更新看板 | `agentteam board --write` |
| 创建工作项（并建分支） | `agentteam new <req\|bug\|debt\|inc> <slug> --title "..." --tier M --branch` |
| 按模板生成制品 | `agentteam scaffold <ID> <artifact>` |
| 校验制品头部、章节与证据 | `agentteam validate <ID>` |
| 干跑检查状态迁移前置条件 | `agentteam check <ID>` |
| 执行状态迁移（仅 CTO / human） | `agentteam transition <ID> <to> --by cto --reason "..."` |
| 汇总工作项所有发现项 | `agentteam findings <ID> --open` |
| 发起/记录人工闸门 | `agentteam gate request <ID> <gate>` / `agentteam gate record <ID> <gate> ...` |
| 检查角色写范围 / 密钥扫描 | `agentteam scope --role <role> --staged` / `agentteam secrets --staged` |
| 更新工作项台账耗时 | `agentteam ledger <ID> --write` |

## 硬规则（不可违反）

1. **角色写范围**：所有角色只能修改 `.agent-team/role-scopes.toml` 允许的路径（含 `[common]` 下的个人证据目录与接手记录）；`commit-msg` 钩子与 CI `agent-guard` 会按提交 `Role` trailer 逐提交校验，越界提交一律拒绝。
2. **提交规范**：
   - 格式：`<type>(<scope>): <summary ≤72 字符>`（合法 type：`feat` `fix` `refactor` `perf` `test` `docs` `design` `ci` `build` `chore` `revert`）。
   - 必填 trailer：`Work-Item: <ID|none>` 与 `Role: <role_id>`（角色 ID 仅限 `cto` `pm` `architect` `ui` `dev` `reviewer` `qa` `security` `devops` `human`）。
   - 未提交的制品不得作为下游输入；每轮返工必须追加新提交。
3. **禁止命令与行为**：
   - 严禁 `git push --force` / `--force-with-lease`、`git commit --no-verify`、`git add -A` / `git add .`。
   - 严禁修改 `.githooks/` 或 `git config`（如篡改 `core.hooksPath`）以绕过校验。
   - 严禁 rebase 或 amend 已推送或已进入审查的提交；严禁直接向受保护主分支（`main`）提交。
   - 除 `cto` 与 `human` 外，其他角色禁止执行 `git push`。
   - 开发禁止擅自修改 `design.md` 中的接口契约；审查官与安全工程师只读代码、只打回不改代码；QA 黑盒验收禁看业务代码、diff 与 `impl-notes.md`。
4. **证据驱动**：一切「已完成」「已通过」「已验证」结论必须附带可复现的命令、整数 `exit_code` 与仓库内日志文件（`docs/work/<ID>/evidence/<role>/`）；没有证据的断言一律降级为 `question`，不得作为通过或拒收依据。
5. **状态唯一入口**：只有 `cto`（或 `human`）可以通过 `agentteam transition` 变更工作项状态；任何角色禁止手工编辑 `status.md` 的 `state` 字段或 `## 状态历史` 表格。
6. **凭证与人类闸门**：Agent 运行环境不持有任何云平台或生产凭证，禁止在代码、日志、制品或环境变量说明中写入任何凭证明文；`merge`（合入主干）与 `prod`（生产部署/迁移/密钥与权限变更）两道闸门必须由人类在代码托管平台或 CI 环境中亲自批准执行。
<!-- agent-team:end -->

## 项目规则

<!-- 此区域不受 `agentteam init` 更新覆盖，请在此补充本项目的特有规范、业务红线、第三方依赖约定或审批联系人。 -->
