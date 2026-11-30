# 运行节奏与 CTO 会话流程（Cadence）

本文件规定在制品上限（WIP）、P0 抢占、阻塞与超时升级、技术债偿还节奏，以及 CTO 每次会话的开场与收尾标准操作程序。

> 所有阈值配置位于项目 `.agent-team/team.toml` 的 `[tracking]` 段。

---

## 1. WIP 限额（在制品控制）

- **全局 WIP 上限**：默认 `wip_limit = 3`（不含 `triaged` 待启动队列与 `closed` / `cancelled` / `on_hold` 状态）。
- **单实例限制**：每个活跃的 `dev` 实例同一时刻只能负责 **1 个**工作项（或 L 级并行中的 1 个子任务）。
- **准入原则**：已达 `wip_limit` 时，新分诊的 `P1`–`P3` 工作项停留在 `triaged`，优先推进最接近 `closed` 的在途项（从右向左拉动：`releasing` → `merge_gate` → `verifying` → `implementing` → `designing` → `defining`）。

---

## 2. P0 抢占规则

当出现 `priority = "P0"` 的线上事故（`INC`）或致命缺陷（`BUG`）且当前已达 `wip_limit` 时：
1. CTO 立即选定当前优先级最低、且尚未进入 `merge_gate`/`releasing` 的在途工作项（优先选处于 `defining` 或 `implementing` 初期的 `P2`/`P3` 项）。
2. 将被抢占项切至暂停状态，保留现场：
   ```bash
   agentteam transition <LOW-ID> on_hold --by cto --reason "为 P0 热修 <P0-ID> 让出 WIP 槽位"
   ```
3. 启动 P0 工作项；待 P0 合入并关闭后，通过 `agentteam transition <LOW-ID> resume --by cto --reason "P0 已关闭，恢复原工作项"` 回到原状态继续推进。

---

## 3. 阻塞与超时升级

由 `team.toml` `[tracking]` 控制两个时间阈值：

| 指标 | 默认配置 | 触发条件 | 强制动作 |
|---|---|---|---|
| **阻塞升级** | `blocked_escalate_hours = 24` | 工作项处于 `blocked` 状态超过 24 小时 | `agentteam board` 自动将其置顶到「**待我处理**」区；CTO 在会话开场第一条即向 `human` 汇报阻塞原因、解除人（`unblock_by`）与备选解阻方案 |
| **停留超时** | `stale_hours = 72` | 任意非终态工作项距离 `updated` 超过 72 小时无推进 | `agentteam board` 在该项旁标 `⚠️`；CTO 核查是卡在等待审批、返工僵局还是已无必要，向人建议“催办 / 拆小 / 转 `on_hold` / `cancelled`” |

---

## 4. 技术债偿还节奏

- 由 `team.toml` `[tracking].debt_every_n_items = 4` 控制：**每关闭 4 个需求（`REQ`），必须安排 1 个 `DEBT` 工作项进入 WIP 槽位**。
- 优先级排序原则：
  1. 临近到期的 `.agent-team/baseline/` 存量豁免项；
  2. 高利息技术债（每次改需求都被拖慢、或引发过多次 `BUG` 的模块）；
  3. 架构临时方案与 `deferred` 审查/安全发现项。
- CTO 在关闭第 4 个 `REQ` 时，于收尾报告中自动从 `DEBT` 队列推荐 1 个偿债项供人确认。

---

## 5. CTO 会话开场 SOP（每次对话开始执行）

CTO 启动新会话或接手工作时，按固定顺序执行以下 5 步，**先看全局状态再动手**：

1. **环境健康检查**（首次会话或怀疑配置变更时）：
   ```bash
   agentteam doctor
   ```
2. **刷新并读取看板**：
   ```bash
   agentteam board
   ```
   重点关注「待我处理」区（`holder = human`、待批 `gates/*.md`、超 24h 的 `blocked`、待分诊的 `reported` 缺陷）与标 `⚠️` 的超时项。
3. **处理已批闸门与人类新指令**：
   - 若人类刚在对话或平台上批准了某个闸门，优先执行 `agentteam gate record` 与 `agentteam transition` 释放卡点。
4. **分诊收件箱**：
   - 检查对话中或外部看板收件箱的新条目，按 `workflows/triage.md` 判类型、定级、建工作项。
5. **选定本次会话推进目标**：
   - 按「P0 优先 → 临近关闭优先 → 高优在途项」选出 1–2 个本次重点推进的工作项，向人类简短同步当前态势与本次计划后开始派单。

---

## 6. CTO 会话收尾 SOP（每次会话结束前执行）

在结束当前会话或交班给下一次会话前，CTO 必须完成：

1. **确保所有已产出制品均已提交**：检查 `git status`，不得留有未提交的制品变更在工作区漂移（正在进行的半成品代码可留在当前工作分支或明确告知状态）。
2. **更新 `status.md` 下一步说明**：确认所有活跃工作项的 `state`、`holder`、`[verifying]`、`[budget].tokens_used` 已如实更新；若需人工介入，已生成 `gates/<gate>.md` 或置为 `blocked`。
3. **同步看板镜像**：
   ```bash
   agentteam board --write
   ```
   （如项目配置了外部看板同步脚本，一并执行单向同步。）
4. **输出简明收尾简报（≤10 行）**：
   - 本次推进了哪些工作项（从什么状态到什么状态）。
   - 当前哪些项在等待人类处理（附具体动作：对话批闸门 / 平台点 PR / 补充信息）。
   - 下一次会话建议从哪一项继续。
