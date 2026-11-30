# 代码审查报告接手标准（DoR：`review.md`）

> **硬规则：只有本清单条目可作为拒收理由。** 任何未落在本清单内的意见只能写入 `handoff/review--dev.md` 的 `## 不阻塞的建议`，不得因此给出 `verdict = "not_ready"`。拒收时每条 `H-n` 发现项必须注明对应 DoR 编号（如 `dor = "R2"`）、位置与期望。

适用级别：`S`、`M`、`L`（产出方：`reviewer`；当 `status = changes_requested` 需返工时由 `dev` 接手）。

---

## 1. 试做要求（接手方必须先完成试做再给结论，写入 `## 试做产物`）

| 接手方 | 适用条件 | 试做任务（与 `contracts.toml` 一致） |
|---|---|---|
| `dev` | S、M、L 级（被打回时） | 对每条问题写一句话修复方案 |

---

## 2. 接手检查条目（可拒收条款）

- **R1**（提出方：`dev`）：头部 `[[findings]]` 中每条需要修复的 `R-n` 问题均明确给出精确的 `location`（`文件路径:行号` 或函数名）、`severity`、`summary`（具体缺陷事实，非主观空话）与 `expected`（明确的修复目标）。
- **R2**（提出方：`dev`）：所有 `blocker` 与 `major` 级别发现项均附有客观依据（代码逻辑缺陷、违背的 `AC-n` / `design.md` 契约 / `conventions.md` 条款、或失败证据），不把个人风格偏好或未证实的猜测标为 `blocker` / `major`（无证据的怀疑只能标为 `question`）。
- **R3**（提出方：`dev`）：`## 审查范围` 明确标注本次审查对应的 commit range 与文件列表，且 `inputs` 引用的 `impl-notes.md` hash 为最新版本（未针对旧代码打回）。
- **R4**（提出方：`dev` / `cto`）：`## 检查清单结论` 对 `checklists/review.md` 逐项给出了 `pass` / `fail` / `na` 结论；所有 `fail` 项均在 `[[findings]]` 中有对应的 `R-n` 记录。
- **R5**（提出方：`dev`）：若为第 2 轮及以上复审，上一轮已修复的问题状态已明确更新（`verified` 或说明仍未通过的原因），新增问题编号从上一轮最大编号继续递增，未复用旧 ID。
- **R6**（提出方：`cto`）：制品已提交至 Git，`agentteam validate <ID> --artifact review` 通过，全部 4 个必需章节齐全、无占位符。
