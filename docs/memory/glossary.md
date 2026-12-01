# 领域术语表

<!-- 本文件由产品经理（pm）维护，确保需求、设计、代码命名与测试报告对同一业务概念使用统一语言。 -->

| 术语（中文） | 英文 / 代码命名 | 精确定义 | 依据 |
|---|---|---|---|
| 存量接入 | `brownfield` / `onboarding` | 已有仓库采用 agent-team 的起始阶段。先盘点架构、CI、测试和安全基线，再由人审批接入。`REQ-0001` 追踪本仓库接入。 | [存量接入流程](../../workflows/onboarding.md) |
| 工作项 | `REQ` / `BUG` / `DEBT` / `INC` | 分别记录需求、缺陷、技术债与事故。每类用独立四位序号，工作项目录为 `docs/work/<ID>-<slug>/`。级别 `S`、`M`、`L` 决定适用流程，`priority` 记录处理优先级。 | [框架约定](../../CONVENTIONS.md) |
| 角色 / 持球人 | `Role` / `holder` | `Role` 标识提交者承担的角色，并用于核验写范围。`holder` 记录当前应推动工作项的角色。 | [框架约定](../../CONVENTIONS.md) |
| 制品与证据 | `artifact` / `inputs` / `evidence` | 制品是供交接或审批的文档。`inputs` 记录上游已提交的制品版本。执行证据包含命令、整数退出码和日志路径。 | [框架约定](../../CONVENTIONS.md) |
| 验收标准 | `AC-n` | PRD 中编号的可验证标准，用 Given / When / Then 描述前提、动作和预期结果。 | [框架约定](../../CONVENTIONS.md) |
| 下游接手验收 | DoR / `handoff` | 下游角色按接手标准试做，并在 `handoff/<artifact>--<role>.md` 中记录 `ready` 或 `not_ready`。 | [框架说明](../../README.md)，[接手记录](../../CONVENTIONS.md) |
| 工作分支与状态分支 | `wi/<ID>-<slug>` / `agent-team/state` | 工作分支保存改动、制品、证据和静态 `meta.toml`。独立状态分支保存权威状态、闸门记录与台账。 | [Git 分支模型](../../workflows/git.md#1-分支模型) |
| 固定版本 Kit | `.agent-team/kit/` | 本项目保留的指定版本框架脚本、契约、状态机和模板副本，供项目命令、钩子与 CI 使用。 | [Git 与版本规范](../../workflows/git.md) |
| 提交守卫 | `agent-guard` | CI 中核验提交规范、角色写范围及密钥扫描的检查。钩子在本地执行相应提交检查。 | [框架说明](../../README.md)，[Git 与版本规范](../../workflows/git.md) |
| 人工闸门 | `chat` / `platform` | `chat` 由人在对话中明确批准或驳回，包含 `onboarding`。`platform` 由人在代码托管平台或发布平台亲自审批，包含 `merge` 与 `prod`。 | [人工闸门规范](../../workflows/gates.md) |
| 执行门禁 | `verify-merge` / `verify-release` | 受控入口在合并或部署前运行的校验。入口需按项目配置核验实际候选或产物，并在检查失败时阻断执行。 | [执行门禁](../../workflows/gates.md) |
| 存量基线与豁免 | `.agent-team/baseline/` | 接入时盘点已有问题以区分本轮新增问题。登记豁免须获人工批准，并注明原因及后续处理依据。 | [基线豁免规范](../../workflows/onboarding.md#3-基线豁免目录规范agent-teambaseline) |
