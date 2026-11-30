> **为什么这是反例**：
> 1. **越界管代码风格**：`S-1` 与 `S-2` 讨论的是变量命名、函数长度和注释规范，这属于审查官（`reviewer`）的职责，完全不是安全漏洞。
> 2. **空泛恐吓、无 CWE 与无威胁场景**：`S-3` 没有任何攻击路径或 CWE 编号，只凭"感觉不太安全"就标成 `blocker` 并要求给所有用户加短信验证码（严重破坏体验）。
> 3. **缺少扫描证据与威胁模型**：头部无 `[[evidence]]`（违反 `evidence_required = true`），正文没有信任边界与数据流分析。
>
> **应该怎么改**：删除所有代码风格意见；执行密钥、SAST、依赖扫描并附真实日志；画出数据流与信任边界；每条 `S-n` 必须附 CWE、具体攻击路径与最小体验影响修复方案。

---

+++
work_item = "REQ-0002"
artifact = "security"
author_role = "security"
status = "changes_requested"
round = 1
inputs = ["prd.md@5a1c80f", "design.md@2e9b44d"]

[[findings]]
id = "S-1"
severity = "major"
status = "open"
location = "src/payment/refund.service.ts:12"
summary = "函数 processRefund 超过 60 行且变量名 amt 缩写不清晰"
expected = "拆分函数并使用完整英文单词 amount"
link = ""
cwe = ""

[[findings]]
id = "S-2"
severity = "blocker"
status = "open"
location = "src/orders/refund.controller.ts"
summary = "退款涉及资金，感觉直接点按钮就能退不太安全"
expected = "强制所有用户每次退款都输入短信验证码加图形验证码并人工后台审核"
link = ""
cwe = ""
+++

# REQ-0002 安全审查报告

## 结论

不通过。代码可读性一般，而且涉及资金操作感觉风险很大。

## 威胁模型

退款功能涉及钱，可能被黑客攻击。

## 发现清单

- S-1：函数太长，不利于安全审计，建议重构拆分。
- S-2：建议把退款流程改成短信验证 + 图形验证码 + 客服二次电话确认。

## 扫描证据

肉眼看了一遍，没跑扫描工具。

## 风险接受

不接受。
