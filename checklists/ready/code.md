# 代码与实现说明接手标准（DoR：`impl-notes.md` 与代码改动）

> **硬规则：只有本清单条目可作为拒收理由。** 任何未落在本清单内的意见只能写入 `handoff/impl-notes--<role>.md` 的 `## 不阻塞的建议`，不得因此给出 `verdict = "not_ready"`。拒收时每条 `H-n` 发现项必须注明对应 DoR 编号（如 `dor = "R2"`）、位置与期望。

适用级别：`S`、`M`、`L` 及所有类型（产出方：`dev`）。

---

## 1. 试做要求（验证角色接手前核对）

| 接手方 | 适用条件 | 试做任务 |
|---|---|---|
| `qa` | S、M、L 级 | 按 `team.toml` `[env]` 命令启动本地环境、导入种子数据并成功到达被测页面/接口（**不看源码与 diff**） |
| `reviewer` | S、M、L 级 | 核对 diff 文件范围、CI 证据日志完整度与 `impl-notes.md#偏离设计` 说明 |

---

## 2. 接手检查条目（可拒收条款）

- **R1**（提出方：`reviewer`）：`impl-notes.md` 的 `## 自测证据` 及头部 `[[evidence]]` 已包含 `.agent-team/team.toml` `[commands]` 中所有非空的 `lint`、`typecheck`、`test` 命令运行记录，退出码均为 `0`，且对应日志文件实际存在于 `evidence/dev/`。
- **R2**（提出方：`reviewer`）：`## AC 实现映射` 将每一条适用 `AC-n`（S 级为需求要点，BUG 为复现与修复点）映射到具体代码文件/函数与自动化测试文件，无遗漏。
- **R3**（提出方：`reviewer`）：未擅自修改已批准的 `design.md#接口契约`；任何细微实现层面的调整均已在 `## 偏离设计` 中如实说明原因（无偏离则显式写「无」）。
- **R4**（提出方：`qa`）：按 `team.toml` `[env]` 中的 `up` / `seed` 命令可一键拉起应用并访问 `url`（或健康检查端点），页面/接口可正常进入，无启动崩溃、迁移报错或缺失种子测试账号的问题。
- **R5**（提出方：`reviewer`）：分支提交规范合规（`agentteam scope --role dev` 与 `commit-msg` 均无越界），工作区无未提交改动，且 `impl-notes.md` 的 `inputs` 引用的上游制品 hash 均为最新版本（未过期）。
- **R6**（提出方：`reviewer` / `qa`）：若为 `BUG` 工作项，已提供修复前回归测试失败（退出码非 0）与修复后通过（退出码 0）的双份日志路径。
- **R7**（提出方：`reviewer`）：`## 遗留事项` 清晰列出已知非阻断项或待派生 `DEBT`（无则写「无」），`agentteam validate <ID> --artifact impl-notes` 通过，全部 5 个必需章节齐全、无占位符。
