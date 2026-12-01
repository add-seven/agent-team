# REQ-0001 本地环境与 CI 基线

## 本地运行

- 框架基线 `4fb6c9a`，项目 Kit `0.5.0`。Python 3.11.15 与 Git 2.50.1 可用。用 3.11 执行 `doctor` 退出 0，并核对本地钩子、契约和状态分支。[运行日志](runtime.log)
- 开箱验证命令为 `python3 -B -m unittest discover -s tests`。CLI 使用标准库，可直接运行。项目没有需单独部署的应用服务、数据库或登录账号，`env.up`、`env.seed`、`env.down`、测试地址和测试账号不适用。
- CI 调度当前配置的 unittest。安装、lint、类型检查、SAST 和依赖审计未配置，CI 输出会逐项显示跳过。DevOps 未登记基线豁免。

## CI 接线与本地演练

- 将 `ci.yml` 改为缺少项目配置即失败。临时目录运行原样 CI 步骤，缺配置与单例测试失败均退出 1，通过用例退出 0。三个 Guard 运行步骤及 CI 调度 Shell 语法均通过。[执行日志](workflow-probe.log)
- `guard` 用 GitHub 提供的目标分支变量构造提交范围。独立状态分支是本项目的状态来源，获取失败时工作流停止。隔离本地远端分别模拟状态引用缺失和存在，原样 fetch 步骤退出 128 和 0。获取后 `validate --all` 实际检查了状态和台账。[执行日志](workflow-probe.log)
- 原样检出 `main@4fb6c9a` 未带初始化文件。完整的新检出需要跟踪项目配置、角色范围、固定 Kit、两个工作流及工作项标识。Git 钩子还依赖克隆后本地的 `core.hooksPath`。分支模式另需同步 `agent-team/state`。叠加候选文件的本地演练中，缺状态引用时 `validate --all` 虽返回 0，却未检查状态或台账，证实 Guard 应在获取失败时停止。[干净检出演练](clean-checkout.log)

## 首次 PR 的阻塞与验证边界

- 本地远端跟踪基线 `origin/main@fa912a9` 到初始候选 `4fb6c9a` 的 Guard 退出 1。既有 `4f56305`、`a73b633` 的 `Role: cto` 在新角色范围下越界，该范围的密钥扫描通过。空的本地 `main..HEAD` 当时退出 0，仅用于确认调用接线。处理此阻塞需要单独确定既有提交的接入方案。[Guard 基线日志](guard.log)
- GitHub 提交范围的检查使用候选检出里的工作流、Kit 与角色配置，返回结果不能证明这些检查本身受到平台保护。需要 GitHub Actions 实跑并核对受保护分支必需检查。实际远端的状态引用、Actions 运行和平台保护均未在本轮核验。
