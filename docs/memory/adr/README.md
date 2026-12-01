# 架构决策记录（ADR）索引

## 规则

1. **命名规范**：文件统一放在 `docs/memory/adr/` 下，命名为 `NNNN-<slug>.md`（四位递增编号 + 小写英文连字符，如 `0001-use-postgres.md`）。
2. **创建方式**：使用命令 `agentteam scaffold <ID> adr --adr-slug <slug>`（完整调用：`python3 .agent-team/kit/scripts/agentteam.py scaffold <ID> adr --adr-slug <slug>`）从 `templates/work-item/adr.md` 生成。
3. **不可修改原则**：已通过 `adr` 人工闸门并批准的 ADR **严禁修改正文结论**；如后续需要推翻或替代旧决策，必须新建一条 ADR，并在旧 ADR 头部的 `superseded_by` 字段填入新 ADR 编号，同时更新下方索引表。
4. **沉淀时机**：L 级工作项通过 `adr` 闸门后即可入库，工作项关闭时由 CTO 核对索引完整性。

## 索引

<!-- agentteam:adr-index:start -->
| 编号 | 标题 | 状态 | 关联工作项 | 替代者（superseded_by） | 文件 |
|---|---|---|---|---|---|
| 0001 | 独立 Git 状态分支 | draft | REQ-0001 | — | [0001-dedicated-git-state-branch.md](./0001-dedicated-git-state-branch.md) |
<!-- agentteam:adr-index:end -->
