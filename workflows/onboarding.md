# 已有项目接入阶段（Onboarding）

适用于存量代码库（`team.toml` 中 `project.kind = "brownfield"`）。存量项目往往存在历史债务、缺失测试、未文档化的架构决策与既有静态扫描告警。**严禁一次性大规模重构存量代码**；接入阶段的核心策略是：**代码考古建记忆 + 补齐 CI 与环境 + 存量基线豁免（只拦新增，不卡存量）**。

---

## 1. 接入流程图

```mermaid
flowchart LR
  I["1. agentteam init<br/>--kind brownfield"] --> A["2. 代码考古<br/>(architect)"]
  I --> O["3. CI / 环境 / 存量基线<br/>(devops + security)"]
  I --> Q["4. 测试现状盘点<br/>(qa)"]
  A --> G["5. onboarding 闸门<br/>(human 对话批准)"]
  O --> G
  Q --> G
  G --> R["进入正常迭代（只拦新增问题）"]
```

---

## 2. 执行步骤

### 步骤 1：初始化（`cto`）
1. 运行 `agentteam init --kind brownfield --name <project-name>`。
2. 创建接入工作项：
   ```bash
   agentteam new req onboarding --title "已有项目接入 agent-team" --tier S --priority P0 --no-ui --branch
   ```
3. 结合仓库现状填写 `.agent-team/team.toml` 的 `[stack]`、`[commands]`、`[env]`、`[paths].sensitive`，并按实际源码目录调整 `.agent-team/role-scopes.toml` 的 `[scopes.dev].write`。

### 步骤 2：代码考古（`architect`）
派单 `architect` 只读扫描现有代码库、配置与历史提交，产出项目记忆层初始基线：
1. **`docs/memory/architecture.md`**：现状系统拓扑、核心模块职责、数据流、外部依赖、已知耦合点与禁区。
2. **补录关键 ADR（`docs/memory/adr/0001-*.md` 等）**：对存量项目中已经生效但未成文的重大技术决策（如框架选型、鉴权机制、分库策略）补录「现状 ADR」，注明“考古补录”。
3. **`docs/memory/conventions.md`**：提炼仓库实际在用的代码风格、目录约定与接口规范（以现状为准，不强推理想规范）。
4. **`docs/memory/pitfalls.md`**：记录高风险隐性坑（如全局可变状态、脆弱迁移脚本、未加索引的大表、容易误改的敏感路径）。
5. 同步给 `pm` 补齐 `docs/memory/glossary.md`（核心业务术语与代码命名映射）。

### 步骤 3：CI、一键环境与基线建立（`devops` + `security`）
1. **`devops` 负责**：
   - 补齐一键本地环境（`env.up` / `env.seed` / `env.down`）与仅含假数据的测试账号文件（严禁拷贝生产数据库快照）。
   - 接入 `.github/workflows/agent-guard.yml` 与 `ci.yml`（先确保 `lint`、`typecheck`、`test`、`build`、`sast`、`deps_audit` 可运行）。
   - 将存量无法立即修复的 lint/typecheck/测试失败写入 `.agent-team/baseline/`，配置 CI 仅对新增或改动文件阻断。
2. **`security` 负责**：
   - 运行一次全量 `agentteam secrets`、`sast` 与 `deps_audit`，将存量已知可接受告警或历史误报登记到 `.agent-team/baseline/`，并把真正的高危漏洞派生为独立 `BUG`（标记 `sensitive = true`）。

### 步骤 4：测试覆盖与已知失败盘点（`qa`）
1. 派单 `qa` 运行现有测试套件与一键环境，记录：
   - 现有测试覆盖的核心业务路径与空白区。
   - 存量已知失败用例列表（写入 `.agent-team/baseline/test-known-failures.txt`）及其复现日志。
   - 确认一键环境可正常启动并登录测试账号。

### 步骤 5：过 `onboarding` 人工闸门（`cto` → `human`）
1. 运行 `agentteam doctor` 确认返回 0。
2. CTO 运行 `agentteam gate request <ID> onboarding`，向人汇报：考古发现的高风险区、已豁免的存量基线清单及数量、派生的高危 `BUG` 列表、CI 与一键环境运行证据。
3. 人类在对话中批准后，CTO 执行 `agentteam gate record <ID> onboarding --decision approved --approver "<人名>" --quote "<原话>"`，合入 `main` 并关闭接入工作项。

---

## 3. 基线豁免目录规范（`.agent-team/baseline/`）

存量豁免统一存放在 `.agent-team/baseline/`（路径由 `team.toml` `[baseline].dir` 指定），**只允许减（逐步偿债），不允许无审批地增**。

### 3.1 密钥扫描豁免：`secrets-allow.txt`
由 `agentteam secrets` 读取（见 `CLI.md`），每行一条记录，支持 `#` 注释：
```text
# 格式：<相对仓库根目录路径>:<该行内容的 SHA-256 前 12 位>  # <原因与豁免日期>
tests/fixtures/mock-jwt.json:a1b2c3d4e5f6  # 2026-11-30 测试用假 JWT 样例，非真实密钥
```
- 只豁免具体文件和具体行哈希，**不得**按目录通配豁免真实密钥。

### 3.2 静态检查 / 安全 / 已知测试失败基线：`baseline.toml`
除 `secrets-allow.txt` 外，其余存量豁免统一记录在 `.agent-team/baseline/baseline.toml`（可由 `security` / `devops` 维护）：
```toml
version = "0.1.0"
created_at = "2026-11-30"
owner = "devops"

[[items]]
id = "BASE-001"
category = "lint"                     # lint | typecheck | test | sast | deps_audit
rule = "@typescript-eslint/no-explicit-any"
location = "src/legacy/order.ts:118"
reason = "存量遗留接口，暂不重构"
debt_id = "DEBT-0001"                 # 关联的偿债工作项（高危安全项必填 BUG ID）
expires_at = "2027-03-01"             # 到期后自动失效，强制复审
```

### 3.3 基线治理规则
- 每次改动存量文件时，遵循「童子军原则」：顺手清理该行/该函数命中的基线条目，并从 `.agent-team/baseline/` 删除。
- 任何新增基线条目必须由 `human` 在 PR 评论中明确批准，严禁 Agent 自行往 `baseline/` 追加豁免来绕过 CI。
- 到期（`expires_at` 已过）的基线条目在 `cto` 周期巡检时转化为 `DEBT` 或要求重新审批延期。
