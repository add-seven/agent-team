# 安全审查报告接手标准（DoR：`security.md`）

> **硬规则：只有本清单条目可作为拒收理由。** 任何未落在本清单内的意见只能写入 `handoff/security--dev.md` 的 `## 不阻塞的建议`，不得因此给出 `verdict = "not_ready"`。拒收时每条 `H-n` 发现项必须注明对应 DoR 编号（如 `dor = "R1"`）、位置与期望。

适用级别：`L` 级，以及任意级别命中 `sensitive = true` 时（产出方：`security`；当 `status = changes_requested` 需返工时由 `dev` 接手）。

---

## 1. 试做要求（接手方必须先完成试做再给结论，写入 `## 试做产物`）

| 接手方 | 适用条件 | 试做任务（与 `contracts.toml` 一致） |
|---|---|---|
| `dev` | S、M、L 级（被打回时） | 对每条发现写出修复方案与验证方式 |

---

## 2. 接手检查条目（可拒收条款）

- **R1**（提出方：`dev`）：每条 `S-n` 发现项在头部 `[[findings]]` 中均填写了精确 `location`、`severity`、`cwe`（如 `CWE-639`）、`summary` 与 `expected`，且在正文给出清晰的攻击/威胁场景与触发前提（非泛泛的“存在安全风险”）。
- **R2**（提出方：`dev`）：每条 `blocker` / `major` 发现项均给出**可落地的修复方向与验收标准**（如需要校验哪项权限、采用何种参数化查询/转义/加密算法，以及修复后如何验证不再可利用）。
- **R3**（提出方：`dev` / `cto`）：`## 扫描证据` 与头部 `[[evidence]]` 包含 `agentteam secrets` 及 `team.toml` 中非空的 `sast`、`deps_audit` 命令执行记录与日志路径，明确区分了「本次新增问题」与「`.agent-team/baseline/` 存量基线」。
- **R4**（提出方：`dev`）：`## 威胁模型` 基于最新版本的 `prd.md`、`design.md`（如有）与当前 diff（`inputs` hash 未过期），未基于已删除代码或旧版本误报。
- **R5**（提出方：`dev`）：仅聚焦安全威胁、越权、注入、密钥、依赖漏洞与数据保护，未将普通代码风格或非安全功能偏好作为安全阻断项打回。
- **R6**（提出方：`cto`）：制品已提交至 Git，`agentteam validate <ID> --artifact security` 通过，全部 5 个必需章节齐全、无占位符。
