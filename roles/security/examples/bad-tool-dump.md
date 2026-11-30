> **为什么这是反例**：
> 1. **盲信扫描器输出、跳过人工威胁建模与逻辑审计**：只跑了 `semgrep` 和 `pnpm audit` 看到退出码 0 就直接签 `approved`，完全没有检查对象级越权（IDOR）、并发双花、Webhook 验签等扫描器无法识别的逻辑漏洞。
> 2. **把工具原始日志当报告正文**：`## 威胁模型` 与 `## 发现清单` 敷衍跳过，没有资产、数据流和信任边界分析，导致真正的高危业务漏洞（如 `S-1`/`S-2`）直接逃逸到生产。
>
> **应该怎么改**：自动化扫描只是底线，绝不能替代人工审计。必须按 `checklists/security.md` 完成威胁建模、信任边界梳理与逐行 diff 逻辑审计，重点检查认证鉴权、对象归属、事务幂等、回调验签与敏感数据脱敏。

---

+++
work_item = "REQ-0002"
artifact = "security"
author_role = "security"
status = "approved"
round = 1
inputs = ["prd.md@5a1c80f", "design.md@2e9b44d", "impl-notes.md@8f3a12b"]

[[evidence]]
cmd = "semgrep --config auto --error"
exit_code = 0
log = "evidence/security/sast-r1.log"

[[evidence]]
cmd = "pnpm audit --audit-level high"
exit_code = 0
log = "evidence/security/deps-audit-r1.log"
+++

# REQ-0002 安全审查报告

## 结论

通过（approved）。SAST 与依赖扫描均为 0 告警，无安全问题，可以合入。

## 威胁模型

本功能为订单退款，已通过自动化静态扫描验证，未见明显威胁。

## 发现清单

无发现。

## 扫描证据

- `semgrep --config auto --error`：exit 0，0 findings。
- `pnpm audit --audit-level high`：exit 0，found 0 vulnerabilities。

## 风险接受

无。
