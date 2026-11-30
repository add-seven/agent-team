> **为什么这是反例、应该怎么改**
>
> 这份 `review.md` 犯了“橡皮图章式放行 + 违反上下文隔离”反模式，是独立审查最危险的失职：
> 1. **盲信作者叙述与“CI 全绿”**：明确暴露了自己去读了开发的完整 `impl-notes.md` 与思考过程，没真正逐行看 diff、没验证测试断言、也没核对 `lockout.store.ts` 的并发缺陷；
> 2. **无视 `[[findings]]` 规则直接放行**：明明在正文提到“似乎有个小隐患”，既没建 `R-n` 也没追查，就直接签了 `approved`；
> 3. **检查清单无证据支撑**：只写了一句空洞的“全部通过”。
>
> **改法**：严守禁看规则，只从 PRD、`design.md`、真实 diff 和 `impl-notes` 限定章节出发独立验证；对发现的任何隐患追查到代码行号并按严重级登记 `[[findings]]`；在 `## 检查清单结论` 中逐项附上核查依据。

+++
work_item = "REQ-0001"
artifact = "review"
author_role = "reviewer"
status = "approved"
round = 1
inputs = ["prd.md@a1b2c3d", "impl-notes.md@4b8e21a"]
+++

## 结论

**`approved`**。开发在 `impl-notes.md` 的改动摘要里解释得很清楚，本地测试也全绿了，同意合并。

## 审查范围

浏览了 `git diff --stat` 和 `impl-notes.md` 全文，思路很清晰。

## 问题清单

无阻塞问题。（注：扫了一眼 `lockout.store.ts` 觉得并发下好像有点小隐患，但开发说本地跑通了，先放行观察吧。）

## 检查清单结论

对照 `checklists/review.md` 全部通过，LGTM。
