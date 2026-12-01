+++
work_item = ""
artifact = "release"
author_role = "devops"
status = "draft"               # draft | in_review | approved | changes_requested
round = 1
inputs = []

# 启用生产产物门禁时填写：
# [deployment]
# repository = ""
# source = ""      # 受保护历史中的完整 Git 提交 ID
# build_id = ""    # 可信构建运行 ID
# version = ""
# target = ""      # 包含环境与服务或其他部署目标标识
#
# [[release_artifacts]]
# name = ""
# digest = ""      # sha256:<64 位小写十六进制>

# 预发演练与回滚验证证据（禁止包含任何生产凭证明文）：
# [[evidence]]
# cmd = "docker compose up -d --wait"
# exit_code = 0
# log = "evidence/devops/staging-check.log"
+++

## 发布范围

<!-- 列出本次发布包含的工作项、目标分支/提交/Tag、变更组件与受影响服务。 -->

## 前置条件

<!-- 核对合并闸门、CI 全绿、review/test-report/security 全部通过、预发环境验证与回滚演练完成情况。 -->

## 发布步骤

<!-- 写出可重复、无歧义的发布操作清单（通过 CI/CD 流水线触发，禁止手工登机改线上文件）；注明由人类在平台触发生产审批的步骤。 -->

## 数据迁移

<!-- 说明数据库/配置迁移脚本路径、执行顺序（先迁移后发版或 expand-contract）、预估耗时、锁表风险与验证 SQL；无迁移请明确写「无数据迁移」。 -->

## 回滚方案

<!-- 给出可执行的回滚步骤、回滚触发条件、数据迁移的回退或前向兼容策略，以及预发环境回滚演练记录。 -->

## 环境变量变更

<!-- 只列出新增/修改/删除的环境变量「名称」、用途、所属环境与配置位置，严禁写入任何密钥或凭证明文；无变更请写「无」。 -->

| 变量名 | 变更类型 | 适用环境 | 用途说明（不含明文值） |
|---|---|---|---|

## 上线后验证

<!-- 列出发布完成后必须执行的冒烟测试、健康检查接口、核心业务指标核对项与验收判据。 -->

## 监控与告警

<!-- 列出需要重点观察的日志、指标仪表盘、错误率/延迟告警阈值及值守窗口时长。 -->
