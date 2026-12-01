+++
work_item = "REQ-0001"
artifact = "test-report"
author_role = "qa"
status = "approved"
round = 1
inputs = []

[[evidence]]
cmd = "python3 -B -m unittest discover -s tests"
exit_code = 0
log = "evidence/qa/unittest-r1.log"

[[evidence]]
cmd = "python3 -B .agent-team/kit/scripts/agentteam.py doctor"
exit_code = 0
log = "evidence/qa/doctor-r1.log"

[[evidence]]
cmd = "python3 -B .agent-team/kit/scripts/agentteam.py board"
exit_code = 0
log = "evidence/qa/board-r1.log"
+++

## 结论

本地接入测试基线通过。QA 重新执行现有测试套件，46 项全部通过，耗时 195.806 秒，已知失败 0 项。两项独立 CLI 冒烟检查均通过，本轮无缺陷发现项。

## 测试环境

- 测试起点为 `wi/REQ-0001-onboarding` 分支的 `4fb6c9a`，CLI 冒烟使用当前工作树中的接入配置与固定版本 Kit。
- Darwin 27.2.0 arm64，Python 3.13.0，Git 2.50.1。
- Python 与 Git 可用后可在仓库根目录直接运行配置的测试命令。本轮未配置服务启动、数据灌种、服务地址或测试账号，应用服务与登录验点对本轮本地 CLI 接入不适用。

## AC 追溯矩阵

按 S 级接入工作项的测试要点追溯。

| 接入要点 | 用例与实际结果 | 结果 | 证据 |
|---|---|---|---|
| 现有测试可运行 | 从工作树根目录执行配置的测试命令，返回 0，46 项通过 | 通过 | [单测日志](evidence/qa/unittest-r1.log) |
| 本地接入自检可运行 | 执行 `doctor`，Python、Git、配置版本、钩子路径、契约/状态机及状态分支检查均通过 | 通过 | [自检日志](evidence/qa/doctor-r1.log) |
| 已登记事项可查询 | 执行 `board`，返回 0，输出显示 `REQ-0001` 的标题、初始状态与工作分支 | 通过 | [看板日志](evidence/qa/board-r1.log) |

## 缺陷清单

无发现项。本轮现有测试基线已知失败 0 项，未提出豁免。

## 未覆盖说明

- 套件日志只提供运行总数与结果，本轮黑盒盘点未确认用例级覆盖率。
- 浏览器交互、托管 CI 与远端分支保护未在本轮本地 QA 验证中执行。
