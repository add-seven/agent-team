# 项目级角色技能库（Role Skills）

本目录存放各角色从真实工作项中提炼出的**可复用 SOP / 专业技法**，按归属角色分子目录存放：

```
docs/memory/skills/
├── pm/
├── architect/
├── ui/
├── dev/
├── reviewer/
├── qa/
├── security/
├── devops/
└── cto/
```

## 规则

1. **命名与模板**：文件名为 `<skill-slug>.md`，模板见 `.agent-team/kit/templates/work-item/role-skill.md`。
2. **权限**：每个角色只能写入自己名下子目录 `docs/memory/skills/<role>/`，且新建技能头部默认 `status = "draft"`。
3. **生效流程**：`draft` 技能不会被派单加载。工作项关闭复盘时，由 CTO 核对（确认不违反契约与写权限、确有复用价值）并经人确认后，将 `status` 改为 `active`、`approved_by` 填人名，并登记到 `.agent-team/team.toml` 的 `[role_skills]`。
4. **与 `lessons.md` 的区别**：单条提醒记在 `docs/memory/roles/<role>.md`；包含明确触发条件、多步骤操作与验证标准的完整做法才固化为技能。
5. **容量上限**：每个角色项目级技能 ≤ 15 个；过时技能将 `status` 改为 `deprecated` 并从 `team.toml [role_skills]` 移除。
