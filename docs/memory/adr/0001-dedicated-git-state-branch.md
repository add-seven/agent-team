+++
work_item = "REQ-0001"
artifact = "adr"
author_role = "architect"
status = "draft"
round = 1
inputs = []
adr_id = "0001"
title = "独立 Git 状态分支"
superseded_by = ""
+++

## 背景

考古补录。`592f23a`（v0.4.0）引入独立状态分支，`4fb6c9a`（v0.5.0 接入基线）采用其实现。工作项在不同业务分支或 Git worktree 上推进，合并后也可能继续归档或等待发布。将状态文件跟随业务分支会产生副本差异，结项还可能需要额外提交及 PR。本条补录记录已实现机制，供 onboarding 审阅。

## 决策

默认以 `agent-team/state` 作为状态、闸门记录与台账的事实源。业务分支随代码保留静态 `meta.toml`、制品与证据。状态通过 `agentteam transition`、`gate`、`ledger` 等命令追加记录，通过 `state pull` / `push` 显式同步远端。

## 备选方案

| 方案 | 收益 | 代价与适用范围 |
| --- | --- | --- |
| 独立 Git 状态分支（历史采用） | 同一 Git 仓库的 worktree 共用状态引用。合并后可继续归档、发布和关闭。 | 状态和代码需分别同步与核对。远端分叉要人工核对。 |
| 状态随业务工作树（历史兼容） | 状态和项目文件同分支，可按单一引用查历史。 | 分支或工作树会形成状态副本，跨分支汇总和合并后结项成本更高。可作为旧项目兼容方式。 |

## 后果

- `BranchStateStore` 通过 Git plumbing 构造状态提交和带旧值比较的引用更新。支持文件锁的平台在同一 Git 公共目录内串行状态提交。
- 状态分支与业务分支需要分别核对引用。若退回工作树模式，先保存状态分支历史、核对每个工作项及闸门记录，再恢复并校验对应工作树状态。只修改 `state.mode` 会切换读取来源。
- 实现证据见 `scripts/lib/state_store.py` 与 [分支规范](../../../workflows/git.md)。回归入口见 `tests/test_state_branch.py`。
