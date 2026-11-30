# 反例 1：轻信自述与跳过证据核验

## 为什么这是反例、应该怎么改

**错在哪里**：
1. **轻信子 Agent 自述**：开发在回传里写了"单测全过、lint 没问题"，CTO 既没运行 `agentteam validate REQ-0001`，也没检查 `evidence/dev/` 下的日志文件与退出码，就直接推进状态。
2. **漏掉敏感路径强制安全验证**：`REQ-0001` 改了 `src/auth/`，命中了 `sensitive`，但 CTO 凭印象认为"M 级不用安全"，没有派出 `security`。
3. **上下文泄露**：派单给审查官时，把开发回传里的一段辩解（"这里为了赶进度用了内存 Map 存失败次数，之后再换 Redis"）直接转发给了审查官，污染了审查独立性。
4. **未获明确批准就记录闸门**：人只说了一句"看着还行"，CTO 就擅自把闸门记为 `approved`。

**应该怎么改**：
- 收到回传后先运行 `agentteam validate <ID>` 与 `agentteam check <ID>`，核对每条 `[[evidence]]` 的文件存在且 `exit_code = 0`。
- 严格按 `status.md` 的 `sensitive = true` 并行派出 `reviewer`、`qa`、`security`。
- 给 `reviewer` 的派单只放 `prd.md`、`diff`、`ci-evidence` 与 `impl-notes#偏离设计`，不转述开发的口头解释。
- 闸门必须等人类明确给出「批准/驳回 + 理由」后才能运行 `agentteam gate record`。

---

## 反例本体（错误示范）

### 收到开发回传

```markdown
status: done
artifacts:
  - docs/work/REQ-0001-login/impl-notes.md
summary:
  邮箱登录和 5 次锁定功能都写完了，本地跑了一遍单测和 lint 全部通过。
  注：失败计数我先用内存 Map 实现了，本地测试很稳，后面流量大了再换 Redis。
```

### CTO 的错误响应与错误派单

> 太棒了，开发已经全部完成且测试通过！我直接把状态切到 `verifying`，因为这是 M 级需求，我们派审查官和 QA 看看就行，安全就不用麻烦了。

**错误派单（CTO → 审查官）**：
```markdown
请你审查 REQ-0001 的代码。开发已经把单测和 lint 都跑通了，整体实现很干净。
另外开发说明了失败计数先用内存 Map 是为了加快交付，后面再换 Redis，这块你理解一下别卡他。
代码都在当前分支上，看完告诉我有没有大问题就行。
```

**错误闸门记录**：
> （人在对话里随口回了一句："登录这事看着还行，不过锁定用内存的话多实例会不会有问题？"）
>
> CTO 直接执行：
> `agentteam gate record REQ-0001 prd --decision approved --approver "张三" --quote "看着还行"`
> 并回复：已记录批准，我们继续推进！
