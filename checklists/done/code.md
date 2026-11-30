# 开发实现产出方自检清单（DoD：代码与 `impl-notes.md`）

产出角色：`dev`。在把 `impl-notes.md` 的 `status` 改为 `in_review` 并回传 CTO 进入 `verifying` 之前，必须逐项完成自检。

---

## 1. 下游接手标准核对（引用 DoR）

- [ ] 已逐条对照并满足 [`checklists/ready/code.md`](../ready/code.md) 的全部条目 **R1–R7**。
- [ ] 已确认 `qa` 仅按 `team.toml` `[env]` 命令即可顺利拉起应用并进入被测路径，无需手工改本地配置。

---

## 2. 产出方补充自检项

- [ ] **契约与写范围合规**：
  - 未私自修改 `design.md` 定义的接口契约或数据模型；
  - 未修改 `.agent-team/role-scopes.toml` 允许范围以外的文件；
  - 若改动意外命中 `team.toml` `[paths].sensitive` 且工作项未标记 `sensitive = true`，已立即停止并上报 `cto`。
- [ ] **最小清晰改动**：未夹带与当前工作项无关的格式重排、顺手重构或调试打印（`console.log` / `print` / 注释掉的死代码）。
- [ ] **单测覆盖真实断言**：为新增/修改逻辑编写了单元测试，覆盖正常路径、边界值与错误处理；断言验证真实行为而非仅跑通不报错。
- [ ] **返工闭环核对**（第 2 轮及以上）：已逐条核对上一轮所有未关闭的 `R-n` / `D-n` / `S-n` 发现项，在 `impl-notes.md` 与提交信息 `Refs:` 中一一列出修复点；未 `amend` 或 `rebase` 已被审查的提交。
- [ ] **密钥与安全卫生**：未硬编码密钥/Token/真实账号，已确认 `agentteam secrets --staged` 通过。
- [ ] **全量命令与日志落盘**：`team.toml` `[commands]` 中非空的 `lint`、`typecheck`、`test`（及适用时的 `build`）均真实运行且退出码为 `0`，日志已保存到 `docs/work/<ID>-<slug>/evidence/dev/` 并在 `impl-notes.md` 头部 `[[evidence]]` 注册。
- [ ] **脚本校验与提交合规**：运行 `agentteam validate <ID> --artifact impl-notes` 退出码为 `0`；工作区干净（`git status` 无未提交文件），所有提交均带 `Work-Item` 与 `Role: dev`。
