+++
work_item = ""
role = ""                      # 被派单角色 ID（pm | architect | ui | dev | reviewer | qa | security | devops）
mode = "new"                   # new | rework
round = 1                      # 本阶段第几轮，从 1 开始
inputs = []                    # 带提交短 hash 的输入制品，如 ["prd.md@a1b2c3d"]
outputs = []                   # 本次必须产出的文件路径
write_scope = []               # 本次允许写入的路径 glob（与 .agent-team/role-scopes.toml 一致）
done_when = []                 # 完成判据清单（逐条可验证）
budget_tokens = 200000         # 本次派单 token 预算上限
forbidden = []                 # 禁止阅读或禁止执行的内容（取自 workflows/contracts.toml）
role_file = ""                 # 角色卡路径，如 "roles/dev/role.md"
model = ""                     # 本次派单建议模型（取自 team.toml [role_models] 与 [models]）
checklists = []                # 必须执行的自检/检查清单路径
allowed_skills = []            # 允许加载的方法论协议（如 "methods/tdd.md"）或外部 Skill 白名单（来自 team.toml [role_skills]）
+++

## 派单说明

<!-- CTO 填写本次任务目标、背景摘要、当前工作项分支名；若 mode = rework，列出本轮须修复的发现项 ID（如 R-1、D-2）及来源制品。 -->

## 必须遵守的规则摘要

1. **角色与方法论加载**：开始前先完整阅读 `role_file`、对应 `standards.md`、框架 `lessons.md`、项目 `docs/memory/roles/<role>.md`（如存在）、`.agent-team/overrides/<role>.md`（如存在）以及 `allowed_skills` 所列协议/Skill。**优先级规则**：外部/方法论 Skill 只指导思考与动手技法；凡涉及目录、制品格式、Git 分支/提交、状态流转与写范围，一律以 `agent-team` 契约为准，严禁加载 `allowed_skills` 之外的全局编排类 Skill。
2. **输入与禁看边界**：只读取 `inputs` 与本角色契约允许的文件；严格遵守 `forbidden`，不得越界读取禁看内容或擅自修改上游契约。
3. **写范围与提交**：只修改 `write_scope` 内文件；未提交的制品不得作为下游输入。交付前自行提交，提交信息遵循 `<type>(<scope>): <summary ≤72>`，必填 `Work-Item:` 与 `Role:` trailer，禁止 `git add -A`、`--no-verify`、force push 或改写已审查提交；**禁止执行 `git push`**（仅 CTO 推送）。
4. **证据驱动与自检**：所有命令执行结果与日志写入 `docs/work/<ID>/evidence/<role>/`，在制品头部 `[[evidence]]` 记录命令、整数 `exit_code` 与日志路径；提交前按 `checklists` 完成自检并运行 `agentteam validate <ID>`（完整命令：`python3 .agent-team/kit/scripts/agentteam.py validate <ID>`）。
5. **状态与阻塞**：禁止修改 `status.md` 状态或状态历史（仅 CTO 通过 `agentteam transition` 更新）；遇阻塞、缺信息或超出写范围/预算，立即停止并在回传中标明 `blocked` 或 `needs_clarification`。

## 回传要求

<!-- 完成后严格按照 `templates/handoff/return.md` 格式回传给 CTO，总长度不得超过 15 行；不要在回传中粘贴大段代码或制品全文。 -->
