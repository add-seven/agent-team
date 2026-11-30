# 人工闸门规范（Gates）

人工闸门是人类对关键不可逆节点与交付质量行使最终控制权的硬卡点。所有闸门定义以 `workflows/contracts.toml` 的 `[gates.*]` 与项目 `.agent-team/team.toml` 的 `[gates]` 为准。

---

## 1. 闸门总表

| 闸门 ID | 名称 | 审批通道 (`human_channel`) | 被审制品 | 适用范围 | 审批人格式 (`approver`) |
|---|---|---|---|---|---|
| `prd` | PRD 定稿 | `chat`（对话内） | `prd` | M、L 级 | `<人名>` |
| `adr` | 架构 / ADR 定稿 | `chat`（对话内） | `design`、`adr` | L 级 | `<人名>` |
| `ui` | UI 设计稿定稿 | `chat`（对话内） | `ui-spec` | M、L 级且 `has_ui = true` | `<人名>` |
| `merge` | 合并到主干 | `platform`（代码托管平台） | `review`、`test-report`、`security` | S、M、L 级及 BUG | `platform:<人名>` |
| `prod` | 生产部署 / 迁移 / 密钥与权限变更 | `platform`（CI/部署平台） | `release` | L 级（及启用了 `prod` 的 M 级/热修） | `platform:<人名>` |
| `bootstrap` | 新项目启动完成 | `chat`（对话内） | — | 新项目启动阶段 | `<人名>` |
| `onboarding` | 已有项目接入完成 | `chat`（对话内） | — | 已有项目接入阶段 | `<人名>` |

---

## 2. `chat` 通道 vs `platform` 通道

### 2.1 `chat` 通道（对话内审批）
适用于：`prd`、`adr`、`ui`、`bootstrap`、`onboarding`。
1. **发起前条件**：被审制品必须已通过 `agentteam validate <ID>` 且所有适用接手方的 `handoff/<artifact>--<role>.md` 均为 `verdict = "ready"`，并将被审制品的 `status` 置为 `approved`（或按流程待审批提交，**必须已 git commit**，以便锁定短 hash）。
2. **生成请求**：CTO 执行：
   ```bash
   agentteam gate request <ID> <gate>
   ```
   脚本生成/更新 `docs/work/<ID>-<slug>/gates/<gate>.md`（写入被审制品当前版本 hash，`decision = "pending"`），并打印一页摘要。
3. **人类决策**：人类阅读一页摘要后，在对话中回复「批准 + 理由」或「驳回 + 理由」。
4. **记录结果**：CTO 原样引用人类的话执行：
   ```bash
   agentteam gate record <ID> <gate> \
     --decision approved \
     --approver "<人名>" \
     --quote "<人类在对话中的原话>"
   ```
5. **版本防漂移**：如果人类审批前后被审制品又产生了新提交（hash 变化），`gate record` 与 `transition` 的 `gate_approved:<gate>` 都会直接报错拒绝，必须重新 `gate request` 并重新审批。

### 2.2 `platform` 通道（平台硬门槛）
适用于：`merge`、`prod`。
- **核心原则**：Agent **绝对不能**代办合并 PR 或触发生产部署，也不能持有生产/云凭证。这两道闸门依靠代码托管平台的分支保护（禁止直接 push `main`、要求 PR Approve + CI 全绿）与 CI 环境审批（Protected Environment）实现物理级强制。
- **`merge` 闸门流程**：
  1. 三方验证（`review`、`test-report`、适用时的 `security`）全部 `approved` 且无未关闭的 `blocker`/`major` 后，CTO 推进状态至 `merge_gate`。
  2. CTO 推送工作分支、创建 PR，运行 `agentteam gate request <ID> merge`，把 PR 链接与一页摘要呈交人类。
  3. 人类在 GitHub/GitLab 平台上亲自审查、点击 Approve 并以 `--no-ff` 合并 PR。
  4. 人类告知已合并（或 CTO 核实远端已合并）后，CTO 记录：
     ```bash
     agentteam gate record <ID> merge \
       --decision approved \
       --approver "platform:<人名>" \
       --quote "已在平台批准并合并 PR #<编号>"
     ```
- **`prod` 闸门流程**：
  1. `devops` 完成 `release.md`（含预发演练回滚证据），CTO 运行 `agentteam gate request <ID> prod` 并提交一页摘要。
  2. 人类在 CI/CD 平台的生产环境审批界面亲自点击批准并触发部署/迁移。
  3. 上线后验证通过，CTO 执行 `agentteam gate record <ID> prod --decision approved --approver "platform:<人名>" --quote "已在 CI 平台批准生产部署 Run #<编号>"`。

---

## 3. `gates/<gate>.md` 一页摘要写法

`gates/<gate>.md` 头部采用 `+++` TOML（见 `CONVENTIONS.md` §3.4），正文必须包含 `contracts.toml` 规定的 5 个章节，且**整页控制在 1 屏（≤40 行）以内**，让人 60 秒内可做决定：

```markdown
+++
work_item = "REQ-0001"
artifact = "gate"
author_role = "cto"
gate = "prd"
decision = "pending"
approver = ""
quote = ""
decided_at = ""
artifacts = ["prd.md@a1b2c3d"]
status = "in_review"
round = 1
inputs = ["prd.md@a1b2c3d"]
+++

## 结论摘要
- 申请审批：`REQ-0001` 邮箱密码登录（M 级，`has_ui = true`，`sensitive = true`）。
- 建议结论：**建议批准**。全部 3 个下游接手方（`qa`、`ui`、`dev`）试做通过，无未关闭发现项。
- 本次需要你做的动作：在对话中回复「批准/驳回 + 理由」。

## 关键决策
- 支持邮箱+密码登录，错误 5 次锁定 15 分钟（AC-1 ~ AC-6）。
- **非目标**：本期不做第三方 OAuth 与短信登录。
- 命中敏感路径 `**/auth/**`，已自动标记 `sensitive = true`，验证阶段将由 `security` 介入。

## 风险
- 锁定策略依赖 Redis 计数，Redis 不可用时默认拒绝登录（安全优先，已在 AC-6 写明）。

## 证据
- 被审制品：`docs/work/REQ-0001-login/prd.md@a1b2c3d`
- 接手验收：`handoff/prd--qa.md`（ready）、`handoff/prd--ui.md`（ready）、`handoff/prd--dev.md`（ready）
- 校验命令：`agentteam validate REQ-0001`（退出码 0）

## 审批记录
- 第 1 轮：待审批
```

---

## 4. 闸门驳回处理

当人类驳回闸门时：
1. CTO 立即执行 `agentteam gate record <ID> <gate> --decision rejected --approver "<人名>" --quote "<驳回理由>"`。
2. 根据驳回原因派回对应产出方修改（`round + 1`），修改后重新运行 `validate` 与接手验收（DoR）。
3. 重新生成 `agentteam gate request <ID> <gate>`（`round` 递增），在「审批记录」中保留历次驳回与修改摘要，再呈交人类。

---

## 5. 防止审批疲劳的硬约束

1. **严格分级**：S 级只有 `merge` 1 道闸门；无 UI 不走 `ui` 闸门；非 L 级不走 `adr` 与 `prod` 闸门。
2. **先自检与试做，再打扰人**：凡 `validate` 未过、接手方未全 `ready`、或存在未关闭 `blocker`/`major` 发现项的，**严禁**发起 `gate request`。
3. **只呈一页摘要，不甩万字全文**：CTO 必须提炼关键决策、非目标、风险与推荐结论，并附制品路径与 commit hash 供人类按需深挖。
4. **打包而非碎片打扰**：同一工作项的 `adr` 与 `ui` 闸门若同期就绪，CTO 可在一次对话中并列呈交两份摘要，由人类一次回复分别表态（但仍分别执行两次 `gate record`）。
5. **明确操作指令**：每份 `gate-request` 末尾必须写明当前通道（对话回复还是去平台点按钮），以及若驳回需要指出哪条决策需要调整。
