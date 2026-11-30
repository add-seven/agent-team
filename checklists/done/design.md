# 架构设计产出方自检清单（DoD：`design.md` 与 ADR）

产出角色：`architect`。在把 `design.md` 的 `status` 改为 `in_review` 并提交回传 CTO 之前，必须逐项完成自检。

---

## 1. 下游接手标准核对（引用 DoR）

- [ ] 已逐条对照并满足 [`checklists/ready/design.md`](../ready/design.md) 的全部条目 **R1–R9**。
- [ ] 已站到下游视角预演：`dev` 能否按 `## 任务拆分` 直接编码不改契约？`devops` 能否写出部署与回滚草案？`security` 能否画出清晰的数据流与信任边界？

---

## 2. 产出方补充自检项

- [ ] **上游版本锁定**：头部 `inputs` 使用 `agentteam hash` 填入已批准 `prd.md` 的最新短 hash。
- [ ] **不可逆决策显式评估**：凡涉及数据库 Schema、对外 API 协议、核心中间件或第三方强耦合的选型，已在 `## 风险与权衡` 写明撤回代价，并通过 `agentteam scaffold <ID> adr --adr-slug <slug>` 创建了对应 ADR 草案（`docs/memory/adr/NNNN-<slug>.md`）。
- [ ] **与项目记忆一致**：已核对 `docs/memory/architecture.md`、`conventions.md`、`pitfalls.md` 及历史 ADR；若本次设计需取代既有 ADR，已明确标注冲突与替代关系。
- [ ] **失败与降级路径**：所有跨服务调用、外部 API、缓存与异步任务均定义了超时、重试/幂等与失败降级策略。
- [ ] **并行安全检查**：若建议并行开发，`## 任务拆分` 中各子任务的预计改动文件范围已核实零重叠，且公共契约/迁移已列为串行前置任务。
- [ ] **脚本校验与提交合规**：已运行 `agentteam validate <ID> --artifact design`（退出码 0），使用 `Role: architect` 提交，未修改业务源码。
