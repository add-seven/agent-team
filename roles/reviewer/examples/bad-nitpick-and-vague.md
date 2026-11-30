> **为什么这是反例、应该怎么改**
>
> 这份 `review.md` 犯了“挑刺式模糊审查”反模式，会被开发与 CTO 直接质疑：
> 1. **把个人风格偏好升级为 `blocker`/`major`**：命名喜好和循环写法根本不影响正确性，却用来阻塞合并；
> 2. **没有具体位置、故障机理与期望改法**：写“整体感觉不够优雅”“错误处理可以更好”，开发完全不知道改哪一行、改成什么样才算通过；
> 3. **漏掉了真正的并发竞态 Bug**：只顾着挑代码风格，完全没审 `lockout.store.ts` 的并发安全与测试断言有效性；
> 4. **检查清单敷衍**：没逐项核对 `checklists/review.md`。
>
> **改法**：删掉纯审美偏好或降级为不阻塞的 `minor`；逐行审核心逻辑、边界、并发与测试断言，对每条实质问题提供 `file:line` + 触发场景 + 明确期望改法；逐项填写 `## 检查清单结论`。

+++
work_item = "REQ-0001"
artifact = "review"
author_role = "reviewer"
status = "changes_requested"
round = 1
inputs = ["prd.md@a1b2c3d", "impl-notes.md@4b8e21a"]

[[findings]]
id = "R-1"
severity = "blocker"
status = "open"
location = "src/auth/login.service.ts"
summary = "代码整体看着不够优雅，函数名和变量命名不太符合我平时的习惯"
expected = "重构一下让代码更简洁优雅"
link = ""

[[findings]]
id = "R-2"
severity = "major"
status = "open"
location = "src/pages/login/LoginPage.tsx"
summary = "前端组件里用了多个 useState，个人觉得用 useReducer 更好看"
expected = "改成 useReducer"
link = ""
+++

## 结论

`changes_requested`。代码风格还需要打磨一下。

## 审查范围

看了一遍这次登录功能的提交。

## 问题清单

- **R-1 (blocker)**：`login.service.ts` 整体感觉有点啰嗦，错误处理和命名都不太优雅，建议再梳理一下。
- **R-2 (major)**：`LoginPage.tsx` 里的状态管理我个人更喜欢 `useReducer`，麻烦改一下。

## 检查清单结论

大部分没问题，先把上面两点改了再说。
