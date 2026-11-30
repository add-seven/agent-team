# 记忆层与经验回流规范（Memory & Lessons）

`docs/work/` 记录单次工作项的**过程**，`docs/memory/` 沉淀项目的**长期记忆**，框架 `roles/<role>/lessons.md` 沉淀跨项目的**通用经验**。本文件规定工作项关闭时的记忆提升流程、经验回流机制、容量上限（每角色 ≤30 条）与角色区分度测试方法。

---

## 1. 三级记忆结构

| 层级 | 位置 | 作用范围 | 维护者 | 典型内容 |
|---|---|---|---|---|
| 工作项过程层 | `<project>/docs/work/<ID>-<slug>/` | 单次工作项 | 各执行角色 | PRD、设计、代码说明、审查/测试/安全报告、发现项 |
| 项目记忆层 | `<project>/docs/memory/` | 整个项目 | `cto`（关闭时提升）、`architect`、`pm` | `adr/`、`architecture.md`、`glossary.md`、`conventions.md`、`pitfalls.md`、`roles/<role>.md` |
| 框架经验层 | `<kit>/roles/<role>/lessons.md` | 跨所有项目 | 框架维护者（经基准回归后发 PATCH/MINOR 版） | 通用反模式、常见盲区、对抗检查经验 |

---

## 2. 工作项关闭时的记忆提升流程（`released` → `closed`）

每个工作项在 `released` 进入 `closed` 前，CTO 必须执行一次「记忆提升」检查，决定哪些内容值得写入 `docs/memory/`：

1. **架构决策（`docs/memory/adr/`）**：
   - 检查本工作项是否产生新 ADR 或取代旧 ADR；确认已过 `adr` 闸门的 ADR 状态已更新为接受，并在被取代的旧 ADR 中标注 `superseded_by`。
2. **业务术语（`docs/memory/glossary.md`）**：
   - 从 `prd.md` 提取新引入的核心业务名词、状态枚举与精确定义（由 `cto` 或派 `pm` 补充），消除同词异义。
3. **项目约定（`docs/memory/conventions.md`）**：
   - 若本工作项确立了新的工程模式（如统一错误码结构、新的前端表单校验方案），写入约定文档。
4. **项目坑位（`docs/memory/pitfalls.md`）**：
   - 凡导致返工 ≥2 轮、触发线上事故、或因环境/第三方库怪癖踩过的坑，按「现象 → 根因 → 正确做法 → 来源工作项 ID」格式记入 `pitfalls.md`。
5. **项目级角色经验（`docs/memory/roles/<role>.md`）**：
   - 按下文 §3 从返工、缺陷逃逸与人工推翻中提炼角色级教训。

> **克制原则**：不把一次性细节或显而易见的常识塞进 `memory/`，每条记录都必须能直接指导未来至少一次相似任务。

---

## 3. 经验回流流程（Lessons Feedback Loop）

### 3.1 触发来源（三类信号）
1. **缺陷逃逸**：`BUG` 关闭时填写了 `escaped_from = "<role>"`（漏在哪个环节）。
2. **高频或严重返工**：某类 `R-n` / `D-n` / `S-n` / `H-n` 问题在多个工作项重复出现，或单次返工达到 3 轮上限。
3. **人工推翻**：人类在闸门驳回或冲突裁决中推翻了某角色的结论。

### 3.2 回流去向判断
```mermaid
flowchart LR
  S["缺陷逃逸 / 重复返工 / 人工推翻"] --> Q1{"属于下游接手阶段<br/>就该拦住的缺口？"}
  Q1 -->|"是"| D1["修订 checklists/ready/<artifact>.md"]
  Q1 -->|"否"| Q2{"属于特定项目的<br/>业务/技术栈特征？"}
  Q2 -->|"是"| D2["写入 <project>/docs/memory/roles/<role>.md<br/>或 pitfalls.md"]
  Q2 -->|"否（通用盲区）"| D3["提报提升到框架<br/>roles/<role>/lessons.md<br/>跑基准回归后升版本"]
```

### 3.3 经验条目书写格式
每条经验必须具体可执行（禁止空泛口号如“写代码要仔细”）：
```markdown
- **[L-07]**（来源：BUG-0014，2026-11-30）**触发场景**：编写含软删除字段 `deleted_at` 的唯一索引查询。**教训**：查重与更新前必须同时过滤 `deleted_at IS NULL`，并在唯一索引上使用部分索引（partial unique index），否则已删除记录会阻断重建。
```

---

## 4. 容量上限与淘汰机制（每角色 ≤30 条）

无论项目级 `docs/memory/roles/<role>.md` 还是框架级 `roles/<role>/lessons.md`，**每个角色严格限制 ≤30 条**，防止提示词膨胀稀释注意力。

当某角色经验达到 30 条需要新增第 31 条时，按以下顺序腾出空间：
1. **合并进标准/清单**：若某条经验已稳定生效且属于普适规则，将其并入该角色的 `standards.md` 或对应 `checklists/*.md`，然后从 `lessons.md` 删除。
2. **工具自动化替代**：若该问题已通过 lint 规则、SAST 规则、类型约束或 `agentteam validate` 彻底杜绝，则删除对应人工记忆条目。
3. **合并同类项**：将 2–3 条针对同一根因的细碎经验抽象合并为 1 条结构化原则。
4. **淘汰过时项**：删除已废弃技术栈或超过半年未再触发的低价值条目。

---

## 5. 角色区分度测试方法（Distinctiveness Test）

本框架的多个角色运行在同模型之上，通过上下文隔离、不同使命与对抗式检查清单来制造视角张力。若角色区分度退化，会出现“审查官、安全、QA 说的话大同小异”的共同盲区。

### 5.1 执行时机
- 修改角色卡（`role.md`）、检查清单（`checklists/`）或 `lessons.md` 准备发布新框架版本前。
- 项目中连续出现多次跨角色漏检（`escaped_from` 集中爆发）时。

### 5.2 测试步骤
1. **选取样本**：挑选 1 个中等复杂度、同时包含业务逻辑、权限判断与边界条件的代表性 PR（或 `benchmarks/` 中的基准需求实现提交），人为确认其中包含至少 3 类已知问题：代码结构/边界问题（偏 `reviewer`）、安全漏洞（偏 `security`）、用户场景/状态缺陷（偏 `qa`）。
2. **隔离并行运行**：按 `contracts.toml` 规定的严格输入与禁看边界，分别独立派发 `reviewer`、`security`、`qa` 产出各自的验证报告。
3. **计算问题重合度**：
   - 将三方报告中的有效发现项按根因去重归类，统计：
     - **专属发现率**：每角色独有（另两方未发现）的有效问题数 / 该角色总有效问题数。
     - **三方重合率**：被两个及以上角色重复报出的同一类问题数 / 总唯一问题数。
4. **判定与调优**：
   - **健康标准**：每角色专属发现率 ≥ 50%，且三方均命中了各自核心关注域的预设问题（`reviewer` 抓可维护性与逻辑边界、`security` 抓越权/注入/泄露、`qa` 抓 AC 状态与用户路径）。
   - **退化信号**：若三方重合率 > 40%，或 `security` 在挑代码命名、`reviewer` 漏掉设计偏离、`qa` 出现代码级术语（说明隔离失效），必须立即修订对应角色的 `role.md`（强化使命与张力）与 `checklists/`，并重新跑区分度测试直至达标。

---

## 6. 角色自固化技能（Role Skills）

除了单条教训（`lessons.md`）与判定线（`standards.md`），每个角色还可以将自己在真实项目中反复使用的**多步骤可执行做法**固化为专属技能。

### 6.1 与 `lessons.md` / `standards.md` 的边界

| 载体 | 放什么 | 形态 |
|---|---|---|
| `lessons.md` / `docs/memory/roles/<role>.md` | 单条防错提醒（“别忘检查 X”） | 1–2 句话 |
| `standards.md` | 质量判定线、分级标准、正反判例 | 规则 + 表格 |
| **角色技能**（`skills/<slug>.md`） | 完整可复用 SOP / 技法（触发条件 + 步骤 + 验证点） | 独立文档 |

### 6.2 两层存放

- **项目级**：`<project>/docs/memory/skills/<role>/<slug>.md`（强绑定本项目技术栈、目录习惯或业务领域）。
- **框架级**：`<framework>/roles/<role>/skills/<slug>.md`（跨项目通用；由项目级提升而来，随框架发版）。

### 6.3 固化与审批流程（防止把坏习惯固化成规则）

1. **触发条件**：同一类多步骤操作在 ≥2 个工作项中重复出现，或一次复杂排错/交付后形成明确可复用流程。
2. **角色起草（`draft`）**：角色在自己名下目录 `docs/memory/skills/<role>/<slug>.md` 按模板 `templates/work-item/role-skill.md` 起草，头部保持 `status = "draft"`，并在回传 `summary` 或制品 `遗留事项` 中告知 CTO。
   - 写权限已在 `role-scopes.toml` `[common]` 中放开 `docs/memory/skills/{role}/**`；角色只能写自己的子目录，不能改其他角色的技能。
   - **`draft` 状态绝不会被派单加载**。
3. **CTO 核对 + 人工确认（`draft` → `active`）**：在工作项关闭复盘（或定期评审）时，CTO 核查 3 点：
   - 是否确有复用证据（`source_work_items`）；
   - 是否与 `agent-team` 契约、写权限范围、Git 规范或人工闸门冲突；
   - 是否和已有技能重复、内容是否精炼。
   经人确认后，由 CTO 将头部改为 `status = "active"`、填写 `approved_by`，并把路径加入 `.agent-team/team.toml` 的 `[role_skills].<role>`。
4. **验证生效**：运行 `agentteam doctor`，确认 `[role_skills]` 中引用的技能文件存在、`status = "active"` 且 `owner_role` 与挂载角色一致。
5. **跨项目提升**：若某项目级技能在多个项目都适用，经人确认后提升到框架 `<framework>/roles/<role>/skills/<slug>.md`，将 `scope` 改为 `framework`，跑基准回归后发框架版本。

### 6.4 容量上限与淘汰

- 每角色项目级技能 **≤15 个**，框架级技能 **≤10 个**；单次派单给角色的常挂技能建议 **≤4 个**（其余按触发条件在派单时按需挂载）。
- 技术栈变更或连续多个周期未触发的技能，由 CTO 改为 `status = "deprecated"` 并从 `team.toml [role_skills]` 移除。
