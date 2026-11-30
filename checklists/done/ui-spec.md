# UI 规格产出方自检清单（DoD：`ui-spec.md` 与 Penpot 设计稿）

产出角色：`ui`。在把 `ui-spec.md` 的 `status` 改为 `in_review` 并提交回传 CTO 之前，必须逐项完成自检。

---

## 1. 下游接手标准核对（引用 DoR）

- [ ] 已逐条对照并满足 [`checklists/ready/ui-spec.md`](../ready/ui-spec.md) 的全部条目 **R1–R7**。
- [ ] 已站到下游视角预演：`dev` 能否把每个画板准确映射到组件？`qa` 能否明确每个界面状态的触发条件与视觉/文案判定点？

---

## 2. 产出方补充自检项

- [ ] **快照固化与导出完备**：已在 Penpot 创建稳定版本/快照，记录了文件 ID 与快照 ID；所有关键画板与异常状态已导出 PNG 至 `docs/work/<ID>-<slug>/design/`，且单张图片 ≤ `team.toml` `[git].max_file_kb`（默认 1024 KB）。
- [ ] **非顺利路径无遗漏**：重点复查「空态 / 加载态 / 网络错误 / 表单校验错 / 重复提交防抖 / 无权限态 / 超长文本溢出」，确保用户任何时刻都知道系统发生了什么以及下一步怎么操作。
- [ ] **复用优先于造轮子**：优先使用项目既有设计系统组件与 Token，避免引入无理由的一次性样式。
- [ ] **与 PRD/接口字段对齐**：表单字段必填标记、长度限制、错误码提示与 `prd.md`（L 级含 `design.md#接口契约`）完全一致，未私自增删业务字段。
- [ ] **脚本校验与提交合规**：头部 `inputs` 填入最新 `prd.md@<hash>`（L 级含 `design.md@<hash>`）；运行 `agentteam validate <ID> --artifact ui-spec` 退出码为 `0`；使用 `Role: ui` 提交 `ui-spec.md` 与 `design/**`。
