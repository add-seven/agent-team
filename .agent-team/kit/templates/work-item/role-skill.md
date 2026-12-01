+++
skill = ""                     # 技能唯一短名（小写英文连字符），如 "add-api-endpoint"
owner_role = ""                # 归属角色 ID（cto | pm | architect | ui | dev | reviewer | qa | security | devops）
status = "draft"               # draft（草案，不加载）| active（经 CTO 核对且人确认后生效）| deprecated（已废弃）
scope = "project"              # project（仅本项目）| framework（跨项目通用，提升至 roles/<role>/skills/）
triggers = []                  # 何时触发本技能，如 ["新增 REST 接口", "修改鉴权中间件"]
source_work_items = []         # 提炼来源的工作项 ID，如 ["REQ-0001", "REQ-0004"]
created = ""                   # ISO 8601
updated = ""                   # ISO 8601
approved_by = ""               # 审批人（status = active 时必填）
+++

# <技能名称>

## 适用场景

<!-- 说明什么情况下应使用本技能，以及哪些相似场景**不适用**。 -->

## 前置条件

<!-- 使用本技能前必须满足的输入、工具、环境或上游制品条件。 -->

## 执行步骤

<!-- 编号列出可重复执行的步骤；每一步写清输入、动作与预期产出。 -->

1. 
2. 
3. 

## 验证标准

<!-- 如何用客观证据确认本技能执行成功（命令、退出码、产物检查点）。 -->

## 禁忌与边界

<!-- 明确本技能不能做什么；固定声明：本技能只指导本角色内部技法，不得违反 agent-team 契约、写权限范围、Git 规范与人工闸门。 -->
