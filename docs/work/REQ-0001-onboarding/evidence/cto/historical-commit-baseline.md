# REQ-0001 历史提交接入基线确认

2026-12-01，用户在本次接入对话中回复「确认」，同意保留以下两笔提交，并将它们作为一次性接入基线登记。两笔提交均早于本仓库启用 `agent-team` 写范围规则。

| 提交 SHA | 主题 | 本次基线范围 |
|---|---|---|
| `4f563057771a652423381ae3843f50efa211c2d5` | `test(git): add isolated local dual-branch trial` | 历史 `Role: cto` 的文件写范围检查 |
| `a73b633dd075bc912fe1f9121b5112905816766f` | `feat(workflow): decouple work item closeout from production release` | 历史 `Role: cto` 的文件写范围检查 |

新提交和历史提交的改写版本均须按现行规则检查。全范围密钥扫描、制品校验与人工闸门仍照常执行。

## 验证与后续

- 本地 `guard --range main..HEAD` 退出 0。按本地远端追踪引用运行 `guard --range origin/main..HEAD` 退出 1，失败项正是表中两笔提交的写范围检查。[Guard 日志](historical-guard.log)
- 当前 Kit 的 `guard` 逐笔检查非合并提交，尚无历史角色范围基线入口。依据 [接入流程 §3.3](../../../../../workflows/onboarding.md#33-基线治理规则)，启用基线条目须由 `human` 在 PR 评论中批准。本记录保存对话确认和精确范围，供该 PR 使用。
- 正式接入继续处于 `blocked`。剩余初始化文件待 `human` 提交，随后才能完成完整候选的 CI 与接入审批。
