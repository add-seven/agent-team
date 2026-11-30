# 返工、回退与升级流程（Rework）

本文件规定验证打回、接手拒收、轮次上限、回退上游、下游过期失效及升级人类的标准动作。

---

## 1. 结构化打回格式

无论是接手验收拒收（`handoff/<artifact>--<role>.md`）还是验证打回（`review.md` / `test-report.md` / `security.md`），**禁止泛泛评价**（如“代码不够优雅”“感觉有风险”），必须在制品头部使用 `[[findings]]` 结构化记录：

```toml
[[findings]]
id = "R-1"                      # 前缀：R=review, D=test-report, S=security, H=handoff
severity = "blocker"            # blocker | major | minor | question
status = "open"                 # open | fixed | verified | deferred | rejected
location = "src/auth/login.ts:42"
summary = "未处理 userRepository.findByEmail 返回 null，导致 500 崩溃"
expected = "用户不存在时返回 401 且不泄露账号是否存在"
link = ""                       # status = "deferred" 时必填 BUG-xxxx 或 DEBT-xxxx
dor = ""                        # 仅 handoff 必填，对应 DoR 编号如 "R2"
cwe = ""                        # 仅 security 必填，如 "CWE-639"
```

### 1.1 严重级与阻断规则
| 严重级 | 含义 | 是否阻断推进 | 关闭方式 |
|---|---|---|---|
| `blocker` | 功能失效、安全漏洞、契约违背、测试不通过、数据损坏风险 | **强制阻断** | 必须修复并由发现者 `verified`（安全项极端情况可经人签字风险接受） |
| `major` | 边界遗漏、可维护性严重缺陷、缺失关键测试 | **强制阻断** | 修复并 `verified`，或经 CTO 同意转 `deferred` 并链接新 `BUG`/`DEBT` |
| `minor` | 轻微风格/可读性优化、非关键重构建议 | 不阻断 | 可顺手修，或转 `deferred` 链接 `DEBT`，或标记 `rejected` 说明理由 |
| `question` | 疑问或未附证据的怀疑 | 不阻断（未补证据不得升为 blocker/major） | 答复后标记 `verified` 或 `rejected` |

### 1.2 编号与状态流转规则
- 编号在同一制品内单调递增，**跨轮次绝不复用**（第 1 轮到 `R-3`，第 2 轮新问题从 `R-4` 开始）。
- **状态所有权**：
  - 只有发现者角色可把发现项置为 `verified`（确认已修好）。
  - 被打回方（如 `dev`）不得直接修改 `review.md` / `test-report.md` / `security.md`（受 `role-scopes.toml` 写范围限制）；`dev` 在 `impl-notes.md` 与提交信息的 `Refs:` trailer 中逐条列出已修复的发现项 ID 与修复方式，并在下一轮验证时由发现者逐条复核并更新 `status = "verified"`（未修好则保持 `open` 并补充原因）。
  - 接手方发现的 `H-n` 同理：产出方修改制品后重新提交，由接手方复验并更新 `handoff/<artifact>--<role>.md`。

---

## 2. 返工执行流程

### 2.1 验证阶段打回（`verifying` → `implementing`）
1. `verifying` 中并行执行的 `reviewer`、`qa`、`security` 全部返回当前轮次结论后，若任一方为 `changes_requested` 或存在未关闭的 `blocker`/`major`：
2. **先做接手试做**：CTO 将未关闭发现项清单（`agentteam findings <ID> --open`）派发给 `dev`，`dev` 按对应 `checklists/ready/` 完成试做（对每条问题写一句话修复方案 / 按复现步骤复现成功）。
3. CTO 执行状态迁移（自动使 `rounds.rework + 1`）：
   ```bash
   agentteam transition <ID> implementing --by cto --reason "第 N 轮验证打回：R-1, D-2 未关闭"
   ```
4. `dev` 逐条修复并在工作分支上**追加新提交**（严禁 `amend` 或 `rebase` 已审查的提交），提交信息须带 `Round: <N+1>` 与 `Refs: review.md#R-1, test-report.md#D-2`，更新 `impl-notes.md`（`round` 递增、补充最新自测日志）。
5. CTO 运行 `agentteam validate <ID>` 通过后，执行 `agentteam transition <ID> verifying --by cto --reason "第 N 轮返工修复完成"`（自动重置 `[verifying]` 状态）。
6. 仅需重新派单上一轮未通过或受改动影响的验证角色进行复验（已通过且改动不涉及其关注面的可由 CTO 判定是否复验；涉及源码改动时 `reviewer` 与 `qa` 必须复验）。

### 2.2 接手验收拒收（DoR 返工）
1. 接手方按对应 `checklists/ready/<artifact>.md` 试做后，若发现未满足条款，在 `handoff/<artifact>--<role>.md` 中写 `verdict = "not_ready"`，并在 `[[findings]]` 中记录 `H-n`（必填 `dor` 编号 + `location` + `expected`）。
2. **防挑刺规则**：只有对应 `checklists/ready/` 中列出的条目可作为拒收理由；其余意见只能写在 `## 不阻塞的建议` 中。若对条文理解有分歧，由 CTO 裁决；仍分歧则升级人类。
3. CTO 将 `status.md` 的 `rounds.handoff` 加 1，把拒收清单派回产出方修订。修订提交后，被拒收的接手方基于新 hash 重新验收。

---

## 3. 轮次上限与熔断

由 `workflows/contracts.toml` `[common]` 与项目 `team.toml` `[budget]` 规定：
- **接手验收上限**：`max_handoff_rounds = 2`（同一制品最多被拒收 2 轮）。
- **验证返工上限**：`max_rework_rounds = 3`（同一工作项/同一问题最多返工 3 轮）。

**触及上限时自动熔断**：
- `agentteam transition` 检测到 `rounds.rework > max_rework_rounds` 时会输出警告。
- CTO **必须暂停继续派单返工**，将状态置为 `blocked`（`--blocked-reason "返工轮次达上限" --unblock-by human`），向人类升级汇报：
  1. 问题焦点与历轮打回摘要（各轮 `findings` 演变）。
  2. 双方分歧点（例如 `dev` 与 `reviewer` 对方案的争执，或需求本身存在隐藏矛盾）。
  3. 2–3 个备选方案与 CTO 推荐方案（如：回退上游改需求、人工直接拍板方案 A/B、拆小范围或取消）。

---

## 4. 回退上游与下游过期失效

当 `designing`、`implementing` 或 `verifying` 阶段发现根因不在当前阶段（例如需求自相矛盾、接口契约不可实现、UI 漏了核心状态）时，**严禁在下游凑合绕过**，必须回退上游：

| 当前状态 | 根因所在 | 回退命令（M/L 级） |
|---|---|---|
| `designing` | 需求缺口/矛盾 | `agentteam transition <ID> defining --by cto --reason "回退 PM 澄清：<说明>"` |
| `implementing` | 接口契约/架构设计问题 | `agentteam transition <ID> designing --by cto --reason "回退架构师调整契约：<说明>"` |
| `implementing` | 需求缺口/矛盾 | `agentteam transition <ID> defining --by cto --reason "回退 PM 修改需求：<说明>"` |
| `verifying` | 需求或设计问题 | 先回 `implementing`，再按上表回 `designing` 或 `defining` |

### 4.1 下游制品过期机制（Stale Detection）
1. 上游制品（如 `prd.md`）被修改并产生新提交后，其短 hash 发生变化。
2. 所有在头部 `inputs` 中引用了旧 hash 的下游制品（如 `design.md`、`ui-spec.md`、`impl-notes.md`、`gates/prd.md`）会被 `agentteam validate` 与 `transition` 的 `not_stale:<artifact>` / `gate_approved:<gate>` 自动判为**过期**。
3. 过期处理流程：
   - 修改后的上游制品必须重过接手验收与对应闸门（`prd` / `adr` / `ui`）。
   - 下游角色收到新 hash 后重新审视并更新各自制品的 `inputs` 与受影响章节（`round + 1`），无实质变更也必须显式更新 `inputs` 并提交确认。
   - **禁止**手工篡改 `inputs` 里的 hash 来糊弄检查而不做对应内容核对。
