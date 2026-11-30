# 收件箱分诊流程（Triage）

本文件规定 CTO 如何处理来自人类对话或外部看板收件箱的新输入：判断工作项类型、定级、区分严重级与优先级、分配 ID、创建工作项目录与分支。

---

## 1. 触发时机

- 人类在对话中直接提出新需求、报告缺陷、登记技术债或通报线上事故。
- CTO 会话开场扫描看板收件箱，发现尚未分配工作项 ID 的新条目。
- 已有工作项在审查/测试/安全环节产生 `status = "deferred"` 的发现项，需派生新的 `BUG` 或 `DEBT` 并填入 `link`。

---

## 2. 第一步：判断工作项类型

| 类型 | 前缀 | 判定标准 | 初始状态 | 对应主制品 |
|---|---|---|---|---|
| 需求 | `REQ` | 新增功能、改动现有行为、优化体验 | `triaged` | `prd.md`（M/L）或直接进入 `implementing`（S） |
| 缺陷 | `BUG` | 实际行为与已批准需求/预期不符；合并或上线后暴露的问题；`deferred` 的功能性发现项 | `reported` | `bug.md` |
| 技术债 | `DEBT` | 架构临时方案、`deferred` 的 `minor` 审查/代码质量发现项、测试补齐、依赖升级 | `triaged` | `debt.md` |
| 线上事故 | `INC` | 生产环境服务不可用、数据损坏、安全泄露等需立即止损的事件 | `open` | `incident.md` |

**重要区分**：
- **正在进行中的工作项**在 `verifying` 阶段发现的问题，不创建 `BUG`，而是作为该工作项制品内的**发现项**（`R-n` / `D-n` / `S-n` / `H-n`）在当前工作项内闭环。
- 只有**已合并/已上线**后发现的问题，或被标记为 `deferred` 延后处理的发现项，才创建独立的 `BUG` 或 `DEBT`。

---

## 3. 第二步：定级与属性判定

CTO 按 `workflows/tiering.md` 判定以下字段：

1. **`tier`（`S` | `M` | `L`）**：所有类型（含 `bug` / `debt` / `inc`）均须定级，决定所需角色、制品与闸门。
2. **`has_ui`（`true` | `false`）**：是否涉及用户界面、交互状态或前端视觉改动。
3. **`sensitive`（`true` | `false`）**：对照 `.agent-team/team.toml` 的 `[paths].sensitive`，预计改动是否触及鉴权、迁移、支付、CI/CD、基础设施、密钥或权限路径。命中则 `sensitive = true` 且 `tier` 至少为 `M`。
4. **信息是否充分**：
   - 对于 `REQ`：若一句话需求存在明显方向歧义（连 S/M/L 都无法判断），CTO 先向人提出 ≤3 个封闭式澄清问题（附默认推荐项），再建工作项。
   - 对于 `BUG`：若缺少复现步骤或环境信息，先建 `BUG`（状态 `reported`），再经 `agentteam transition <ID> needs_info --by cto --reason "..."` 转给人补充。

---

## 4. 第三步：严重级（Severity）与优先级（Priority）

严重级与优先级是两个独立维度，**不得混用**：

### 4.1 严重级（仅 `BUG` 必填，由报告人或 `qa` 判定）

| 严重级 | 定义 | 示例 |
|---|---|---|
| `S1` | 致命：核心流程完全不可用、数据丢失/损坏、严重安全漏洞（越权/泄露） | 无法登录、重复扣款、任意用户越权访问他人数据 |
| `S2` | 严重：主要功能异常但存在临时绕过方案，或影响大量用户的核心体验 | 订单导出失败但页面可查看；移动端下单按钮错位无法点击 |
| `S3` | 一般：次要功能异常、边界条件错误，影响范围有限 | 筛选条件清空后分页未重置为第 1 页 |
| `S4` | 轻微：文案错别字、轻微视觉偏差、日志噪声，不影响功能使用 | 提示语标点错误、图标偏移 2px |

### 4.2 优先级（所有类型必填，由 `cto` 建议、`human` 确认）

| 优先级 | 定义 | 调度策略 |
|---|---|---|
| `P0` | 立即处理（阻断生产或核心主干） | 触发抢占机制（见 `workflows/cadence.md`），立即暂停低优项；`BUG` 走 `hotfix/` 分支 |
| `P1` | 本周期优先处理 | 优先进入 WIP 槽位 |
| `P2` | 正常排期 | 按 FIFO 或依赖顺序进入 WIP |
| `P3` | 低优/有空再做 | 放在队列末尾，可合并到技术债节奏中处理 |

> 常见区别：一个影响首页主图错别字的 `S4` 缺陷，若临近发布会可定为 `P0`；一个仅在极罕见旧浏览器触发的 `S2` 缺陷，若用户占比 <0.1% 可定为 `P2`。

---

## 5. 第四步：分配 ID、创建目录与分支

严禁手工猜测编号或手工建目录，统一使用 `agentteam new`：

```bash
# 示例 1：创建 M 级带 UI 的需求并建分支
agentteam new req login --title "邮箱密码登录" --tier M --priority P1 --ui --branch

# 示例 2：创建命中敏感路径的 S1/P0 热修缺陷（自动使用 hotfix/BUG-xxxx-slug 分支）
agentteam new bug token-expiry --title "登录 Token 过期未拦截" --tier M --priority P0 --severity S1 --no-ui --sensitive --branch

# 示例 3：从发现项派生技术债
agentteam new debt refactor-cache --title "清理登录缓存临时降级代码" --tier S --priority P2 --no-ui --parent REQ-0001
```

`agentteam new` 会自动完成：
1. 扫描工作区 `docs/work/` 及所有本地分支上的 `docs/work/`，按类型取最大四位编号 + 1（如 `REQ-0001`、`BUG-0001`）。
2. 创建 `docs/work/<ID>-<slug>/status.md`、`ledger.md`（以及对应类型的 `bug.md` / `debt.md` / `incident.md`）。
3. 在 `status.md` 的「状态历史」表写入首行（`—` → 初始状态）。
4. 指定 `--branch` 时，从 `team.toml` 的 `git.base_branch`（默认 `main`）创建分支 `wi/<ID>-<slug>`（`bug` 且 `P0` 用 `hotfix/<ID>-<slug>`），并回写 `status.md` 的 `branch` 字段。

---

## 6. 第五步：提交初始化记录并推进

1. CTO 核对刚生成的 `status.md`（确认 `tier`、`priority`、`has_ui`、`sensitive`、`budget.tokens_limit` 正确）。
2. 提交工作项初始化记录（注意 `Role: cto`）：
   ```bash
   git add docs/work/REQ-0001-login/
   git commit -m "chore(work): 初始化 REQ-0001 邮箱密码登录

   Work-Item: REQ-0001
   Role: cto
   Stage: triage"
   ```
3. 检查 WIP 限额（`agentteam board`）：
   - 若活跃项未超 `team.toml` 的 `[tracking].wip_limit`（默认 3），按对应流程推进到下一状态：
     - S 级需求：`agentteam transition REQ-0001 implementing --by cto --reason "S 级需求分诊完成，直接派单开发"`
     - M/L 级需求：`agentteam transition REQ-0001 defining --by cto --reason "M 级需求分诊完成，派单 PM 编写 PRD"`
     - 缺陷：先由 `qa` 完善 `bug.md` 后，执行 `agentteam transition BUG-0001 triaged --by cto --reason "严重级 S1、优先级 P0，确认分诊"`
   - 若已达 WIP 上限（非 P0），保持在 `triaged` 等待槽位空出，或将低优项切至 `on_hold`。
4. 更新看板镜像：`agentteam board --write`。
