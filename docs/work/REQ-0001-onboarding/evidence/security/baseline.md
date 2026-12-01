# REQ-0001 接入安全扫描基线

| 检查 | 文件范围与结果 | 证据 |
|---|---|---|
| `agentteam secrets` | Git 已追踪工作树文件，列入 174 个路径。退出码 1，命中 1 个存量测试占位样本。 | [全量扫描](secrets-tracked.log) |
| `agentteam secrets <文件…>` | 初始化目录 `.agent-team/`、`.githooks/`、`.github/` 与 `AGENTS.md`，列入 56 个路径，包含 Git 未追踪的非忽略文件。退出码 0，零命中。 | [初始化扫描](secrets-init.log) |
| 测试夹具复核 | `tests/test_security_and_project.py:73` 位于扫描器自测，文件与业务基线 `4fb6c9a` 字节一致。AST 确认该处为 AWS 访问密钥格式的占位样本，覆盖该夹具的测试退出码 0。 | [复核日志](fixture.log) |

使用固定 Kit 的内置扫描规则。扫描范围内未发现经确认的真实凭据。原有测试夹具的命中和扫描退出码已保留，本轮无新增豁免。范围限于生产此证据时的工作树文件。

`commands.sast` 与 `commands.deps_audit` 均为空。SAST 未执行，源码静态安全分析仍未覆盖。工作树未识别到常见 Python 或 JavaScript 项目依赖清单或锁文件，第三方 GitHub Actions 与运行时组件的供应链审核未执行。
