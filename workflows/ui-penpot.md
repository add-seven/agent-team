# UI 与 Penpot 设计稿流程

当项目 `.agent-team/team.toml` 中 `[ui].tool = "penpot"` 且工作项 `has_ui = true`（M/L 级）时，UI 设计以 Penpot 设计稿为视觉权威，以仓库内的快照 ID、导出图与 `ui-spec.md` 作为可审计、可追溯的工程契约。

---

## 1. 权限边界

- **外部系统写权限**：依据 `contracts.toml` 与 `.agent-team/role-scopes.toml`，**仅 `ui` 角色**拥有 `penpot:write` 权限（通过 Penpot MCP 创建和修改画板、组件、样式）。
- **其他角色权限**：`pm`、`architect`、`dev`、`qa`、`cto` 仅可只读查看 Penpot 链接或直接查阅仓库内导出的静态图与 `ui-spec.md`，**严禁**修改 Penpot 设计稿。
- **仓库写权限**：`ui` 仅可写 `docs/work/*/ui-spec.md`、`docs/work/*/design/**` 以及通用证据/接手目录。

---

## 2. 端到端产出流程

```mermaid
flowchart LR
  P["已批 prd.md<br/>(+ L 级 design.md#接口契约)"] --> U1["1. ui 在 Penpot 产出设计稿<br/>覆盖全部 AC 与交互状态"]
  U1 --> U2["2. 锁定快照 ID<br/>导出关键画板 PNG 到 design/"]
  U2 --> U3["3. 编写 ui-spec.md 索引<br/>提交并跑 validate"]
  U3 --> D["4. dev + qa 接手验收 (DoR)<br/>试做组件映射与界面验收点"]
  D -->|"not_ready"| U1
  D -->|"全 ready"| G["5. ui 人工闸门 (chat)<br/>human 批准定稿"]
  G --> IMP["6. dev / qa 基于快照 hash 实现与验收"]
```

### 步骤 1：在 Penpot 中完成设计
- 输入：`prd.md@<hash>`（L 级加 `design.md#接口契约`）及项目设计系统。
- 必须覆盖每条涉及界面的 `AC-n`，且为每个页面/关键交互完整设计 **5 类状态**：默认态（有数据）、空态（Empty）、加载态（Loading）、错误态（Error，含网络失败与校验失败）、无权限态（Forbidden，如适用）。
- 明确标注响应式断点（如桌面/移动端布局差异）与无障碍要点（对比度、焦点顺序、表单错误播报）。

### 步骤 2：锁定快照与导出图片入库
由于 Penpot 活动设计稿不在 Git 仓库中，为防止下游开发期间设计稿漂移，**提交接手验收与过 `ui` 闸门前必须固化快照**：
1. 在 Penpot 中创建版本/快照，记录：
   - **Penpot 文件 ID**（File ID）
   - **版本/快照 ID**（Snapshot / Version ID）与只读查看链接
2. 通过 Penpot 导出关键画板（含主流程与各异常状态）为 PNG 图片，存入：
   `docs/work/<ID>-<slug>/design/<page>-<state>.png`
   （例：`design/login-default.png`、`design/login-error.png`、`design/login-loading.png`）
3. 导出图片单张大小控制在 `team.toml` `[git].max_file_kb`（默认 1024 KB）以内，分辨率以文字清晰可读为准。

### 步骤 3：编写 `ui-spec.md` 索引
`ui-spec.md` 是仓库内权威索引，头部使用 `+++` TOML，正文必须包含 `contracts.toml` 规定的全部 7 个章节（名称逐字一致）：
- `## 设计稿快照`：Penpot 项目链接、文件 ID、快照 ID、导出时间、导出文件清单。
- `## 页面清单`：页面路径/路由、对应画板名、导出图相对路径（如 `design/login-default.png`）。
- `## AC 映射`：表格映射 `AC-n` → 画板/页面 → 关键交互说明（每条界面 AC 必有落点）。
- `## 状态矩阵`：每个页面/模块的「默认 / 空态 / 加载 / 错误 / 无权限」表现与触发条件。
- `## 组件映射`：复用现有设计系统组件清单 vs 需新增组件说明。
- `## 文案`：所有界面标题、按钮、占位符、校验报错与空态提示的精确文案（禁止出现“提示错误”类模糊描述）。
- `## 响应式与无障碍`：断点规则、键盘可达性、焦点与对比度要求。

### 步骤 4：下游接手验收与 `ui` 闸门
1. `ui` 提交 `ui-spec.md` 与 `design/*.png` 后，CTO 运行 `agentteam validate <ID>`。
2. 并行派单 `dev` 与 `qa` 按 `checklists/ready/ui-spec.md` 执行接手试做：
   - `dev` 试做：写出每个画板用哪些现有组件、需新增哪些组件。
   - `qa` 试做：列出每个界面状态如何触发、如何判定通过。
3. 两者均 `verdict = "ready"` 后，CTO 将 `ui-spec.md` 置为 `approved` 并执行 `agentteam gate request <ID> ui`，呈交人类在对话中批准。

---

## 3. 下游引用与改稿重过闸门规则

1. **下游只认快照，不认活动稿**：`dev` 实现与 `qa` 验收一律以 `ui-spec.md@<hash>` 中记录的快照 ID 与 `design/*.png` 为准；Penpot 中未经新快照固化的临时改动对下游无效。
2. **改稿必须重过 `ui` 闸门**：
   - 若在实现或验证阶段需要修改设计稿（无论是人类新想法还是技术可行性调整），必须由 `ui` 在 Penpot 修改 → 生成**新快照 ID** → 重新导出受影响的 `design/*.png` → 更新 `ui-spec.md`（`round + 1`）并提交。
   - 新提交会使原 `gates/ui.md` 失效（被审制品 hash 变化），且使下游 `impl-notes.md` 标记为过期（`stale`）。
   - CTO 必须重新执行 `ui-spec` 接手验收（受影响方复验）与 `agentteam gate request <ID> ui` → 人类重新批准，之后 `dev` 与 `qa` 再基于新版本继续推进。
3. **非 Penpot 项目**：若项目 `team.toml` 中 `[ui].tool = "figma"`，流程完全一致（记录 Figma File Key + Version ID + 导出 PNG）；若 `[ui].tool = "none"`，则以线框图/文字交互说明 + 状态矩阵写入 `ui-spec.md`。
