# agentteam CLI 规格

统一入口：`python3 <kit>/scripts/agentteam.py <命令> [参数]`

- Python 3.11+，**只用标准库**（`tomllib` 解析 TOML；写 TOML 用内置的最小序列化器）。
- `<kit>` 有两处：
  - 全局框架：`~/.agents/skills/agent-team/`（软链到框架仓库）
  - 项目内副本：`<project>/.agent-team/kit/`（`init` / `upgrade` 时从全局复制，钩子和 CI 只用这一份，从而固定版本、CI 可用）
- 框架目录 = 脚本文件的上两级目录（`scripts/agentteam.py` → 框架根）。契约在 `<kit>/workflows/contracts.toml`、状态机在 `<kit>/workflows/states.toml`、模板在 `<kit>/templates/`。
- 项目根 = `--repo` 参数，默认为当前目录的 `git rev-parse --show-toplevel`。
- 退出码：`0` 成功；`1` 检查未通过；`2` 用法或配置错误。
- 输出：人类可读，中文；检查项逐条打印 `✓` / `✗` / `-`（不适用）及原因。所有命令支持 `--json` 输出机器可读结果（`init`/`scaffold` 除外可不支持）。

## 命令

### init
```
agentteam init [--kind greenfield|brownfield] [--name NAME] [--force]
```
在项目中生成：
- `.agent-team/team.toml`、`.agent-team/role-scopes.toml`（来自 `templates/project/agent-team/`，已存在则跳过，除非 `--force`）
- `.agent-team/kit/`：复制 `scripts/`、`workflows/contracts.toml`、`workflows/states.toml`、`templates/work-item/`、`templates/handoff/`、`VERSION`
- `.agent-team/baseline/`、`.agent-team/overrides/`（空目录加 `.gitkeep`）
- `AGENTS.md`（来自 `templates/project/AGENTS.md`，已存在则把框架段落追加到末尾，用 `<!-- agent-team:start -->` / `<!-- agent-team:end -->` 标记包围，重复执行时替换该段）
- `.githooks/pre-commit`、`commit-msg`、`pre-push`（可执行），并执行 `git config core.hooksPath .githooks`
- `.github/workflows/ci.yml`、`agent-guard.yml`（已存在则跳过）
- `docs/memory/` 骨架（来自 `templates/project/memory/`）、`docs/work/.gitkeep`
- 根据 `--kind` 打印下一步：greenfield → 创建 bootstrap 工作项；brownfield → 创建 onboarding 工作项

### upgrade
```
agentteam upgrade
```
用全局框架覆盖 `.agent-team/kit/`，更新 `team.toml` 的 `framework` 字段。MAJOR 版本变化时打印 `migrations/` 中对应文档路径并要求加 `--yes`。

### new
```
agentteam new <req|bug|debt|inc> <slug> --title TITLE [--tier S|M|L] [--priority P0..P3]
              [--ui | --no-ui] [--sensitive] [--severity S1..S4] [--parent ID] [--branch]
```
- 分配 ID：扫描工作区 `docs/work/` 以及所有本地分支（`git for-each-ref refs/heads` + `git ls-tree -d --name-only <branch> docs/work/`）中同类型最大编号 + 1。
- 创建 `docs/work/<ID>-<slug>/status.md`（状态为该类型初始状态）与 `ledger.md`；bug 额外创建 `bug.md`，debt 额外 `debt.md`，inc 额外 `incident.md`。
- 状态历史追加第一行（从 `—` 到初始状态，操作者 `cto`）。
- `--branch`：按 `team.toml` 的 `branch_pattern`（bug P0 用 `hotfix_pattern`）创建并切换分支，写入 `status.md` 的 `branch`。
- 输出：ID、目录、分支名。

### scaffold
```
agentteam scaffold <ID> <artifact> [--role ROLE] [--target ARTIFACT] [--gate GATE] [--adr-slug SLUG]
```
从模板创建制品并填写头部（`work_item`、`artifact`、`author_role`=producer、`status = "draft"`、`round = 1`、`inputs` = 该制品契约中 `inputs` 所列且存在的上游文件及其当前短 hash）。
- `handoff`：需要 `--role`（接手方）与 `--target`（被验收制品），生成 `handoff/<target>--<role>.md`，填 `target_version`。
- `gate`：用 `agentteam gate request`。
- `adr`：需要 `--adr-slug`，生成 `docs/memory/adr/<下一个四位编号>-<slug>.md`。
- 文件已存在则报错退出 1。

### hash
```
agentteam hash <path>...
```
打印 `<文件名>@<短hash>`，用于填写 `inputs`。文件未提交或有未提交改动时报错。

### validate
```
agentteam validate [<ID>...] [--all] [--artifact ARTIFACT]
```
对工作项中存在的制品逐个检查：
1. 头部可解析；通用必填字段齐全（status/ledger 用各自模式）；`artifact`、`author_role`、`status` 取值合法
2. 必需章节（`## 名称`）齐全
3. `status != draft` 时不得含占位符（contracts.toml `placeholder_patterns`）
4. `[[findings]]` 字段合法；前缀与制品匹配；deferred 必须有 link
5. `[[evidence]]` 的 `exit_code` 为整数、`log` 文件存在；`evidence_required` 的制品在 `status != draft` 时至少一条证据
6. PRD：`验收标准` 章节中至少一条 `AC-n`，且每条 AC 含 Given/When/Then（或 假设/当/那么）
7. 过期（warning）：`inputs` 中引用的版本不是上游当前版本
8. handoff：`verdict = ready` 时无未关闭 H 发现项
9. gate：`decision` 合法；approved 时 `approver`、`quote`、`decided_at` 非空；`human_channel = platform` 的闸门 approver 以 `platform:` 开头

### check
```
agentteam check <ID> [--to STATE]
```
列出当前状态可走的所有迁移及每条检查项的结果（干跑，不写入）。

### transition
```
agentteam transition <ID> <to> --by cto|human --reason TEXT [--dry-run]
                     [--blocked-reason TEXT --unblock-by ROLE]
```
- 只允许 `cto` 或 `human` 执行。
- `<to>` 为 `resume` 时回到 `blocked.resume_to`。
- 查找匹配的迁移（`from` = 当前状态或 `*`，`to`，`tiers` 包含工作项级别），逐条执行检查；任一失败退出 1 并打印失败原因。
- 通过则执行 effects，更新 `state`、`updated`，追加状态历史行：`| 时间 | 从 | 到 | 操作者 | 依据 |`。
- 预算检查（警告）：`tokens_used > tokens_limit` 或 `rounds.rework > max_rework_rounds` 时打印警告，建议升级给人。

### findings
```
agentteam findings <ID> [--open] [--severity blocker,major]
```
汇总工作项中所有制品的发现项：ID、所在制品、严重级、状态、位置、摘要、link。

### gate
```
agentteam gate request <ID> <gate>
agentteam gate record  <ID> <gate> --decision approved|rejected --approver NAME --quote TEXT
```
- `request`：生成或更新 `gates/<gate>.md`，`artifacts` 填入该闸门所审制品的当前版本，`decision = "pending"`；打印给人看的一页摘要（闸门名、被审制品与版本、接手验收结论、未关闭发现项数、人需要做什么——chat 闸门：在对话中回复"批准/驳回 + 理由"；platform 闸门：去代码托管平台亲自批准 PR / 触发部署）。
- `record`：写入决定、审批人、原话、时间。platform 闸门 approver 必须以 `platform:` 开头。被审制品版本与 request 时不一致则拒绝（需重新 request）。

### scope
```
agentteam scope --role ROLE [--staged | --range A..B | FILES...]
```
按 `.agent-team/role-scopes.toml` 检查文件是否都在该角色写范围内（`[common]` + `[scopes.<role>]`，减去 `deny`）。越界文件逐个列出，退出 1。

### commit-msg
```
agentteam commit-msg <消息文件>
```
供 `commit-msg` 钩子调用：
1. 首行符合 `<type>(<scope>)?: <summary>`，type 合法，长度 ≤72（merge / revert 自动生成的消息放行）
2. `team.toml` `git.require_trailers` 中的 trailer 齐全；`Role` 为合法角色 ID；`Work-Item` 为 `none` 或合法 ID 格式
3. 对暂存文件执行 `scope --role <Role> --staged`

### secrets
```
agentteam secrets [--staged | --range A..B | FILES...]
```
扫描密钥：已安装 gitleaks 时调用 gitleaks，否则用内置规则（AWS key、私钥头、GitHub/GitLab token、Slack token、通用 `api_key|secret|password = "..."` 高熵值、`.env` 文件本身等）。命中则列出文件与行号，退出 1。支持 `.agent-team/baseline/secrets-allow.txt` 中的豁免（每行 `路径:行内容哈希`）。

### guard
```
agentteam guard --range BASE..HEAD
```
CI 用：对范围内每个非 merge 提交执行 commit-msg 规则（含该提交改动文件的角色范围检查）；对整个范围执行 secrets；对范围内改动过的工作项执行 validate。汇总后退出。

### verify-merge / verify-release

两条命令为只读执行检查，支持 `--json`。通过时退出 0，拒绝时退出非零。项目可分别配置 `[execution_gates]` 中的 `merge_targets` 和 `production_targets`。从受保护来源启动 CLI，执行入口将可信 `team.toml` 的副本作为 `--policy` 传入，副本须位于候选工作区之外。

```bash
agentteam --repo "$candidate_checkout" verify-merge \
  --policy "$trusted_team_toml" --work-item REQ-0001 \
  --target main --target-ref refs/remotes/origin/main \
  --base "$base_sha" --head "$request_head_sha" \
  --reviewed "$reviewed_sha" --result "$result_sha"
```

- `--target-ref` 接受对应的本地分支或远端跟踪引用，解析值必须等于 `--base`。执行入口须先确认引用是平台当前值，并在写入时由平台保护规则或预期旧值校验防止并发变化。
- `--result` 必须是干净检出的完整提交 ID。它可以是包含当前基线的请求头，也可以是以当前基线和请求头为父提交且树相同的拟合并提交。受审提交必须在请求头历史内，并包含当前基线。
- `--work-item` 可重复。所有工作项都须提供 `status.md` 中的 `merge_scope`、绑定候选的独立报告，以及适用的安全证据。工作项范围采用仓库相对 glob。非零退出时由受控合并入口终止操作，人工批准仍由该入口校验。

```bash
agentteam --repo "$release_checkout" verify-release \
  --policy "$trusted_team_toml" --work-item REQ-0001 \
  --record-commit "$release_record_sha" --version "1.2.0" \
  --target "production/backend" --deployment-id "$run_id" \
  --build-receipt "$trusted_build_receipt" --approval-receipt "$trusted_approval_receipt" \
  --artifact-file backend "$immutable_bundle"
```

- `--record-commit` 是可信发布历史中的发布单版本，检出的 `release.md` 必须与该提交逐字节一致。`release_source_ref` 指向受保护历史，构建源提交必须在发布记录提交的历史内。
- 构建回执 JSON 须包含 `repository`、`source`、`build_id` 和 `artifacts`。`artifacts` 是产物名到 `sha256:<64位小写十六进制>` 的对象。审批回执包含构建回执的字段，并补充 `version`、`target`、`deployment_id`、`work_item`、`record_commit`、`release_blob`（发布单的 Git blob ID）和 `decision: "approved"`。审批由控制器对接可信平台后生成，项目提交中的同名 JSON 无法作为回执。
- 可重复传入 `--artifact-file NAME PATH`，CLI 直接计算文件摘要。也可以使用 `--actual-artifacts PATH`，传入可信解析器对实际不可变对象生成的摘要 JSON。记录需在工作区外。通过后，部署步骤消费同一份不可变文件或镜像摘要，禁止重新选择产物。

已有项目可先升级项目 kit，再按 [执行门禁](../workflows/gates.md#23-执行门禁候选合并与生产产物) 配置受控入口。未配置的目标调用校验命令会失败。普通本地工作流程仍可使用现有的 `validate`、`guard` 和状态机。GitHub 工作流是可选接入方式。

### board
```
agentteam board [--write] [--json]
agentteam board --html [PATH]
agentteam board --serve [--host 127.0.0.1] [--port 8765] [--no-open]
agentteam board --projects [--json]
agentteam board-event --work-item ID --run-id RUN --execution-state running|passed|failed
```
- 收集工作区 `docs/work/*/status.md` 与所有本地 `wi/*`、`hotfix/*` 分支上的工作项制品、接手验收、闸门与发现项，同一 ID 取 `updated` 最新的一份。
- 默认输出 Markdown（`--write` 写入 `[board].output`；`--json` 输出完整 5 模块结构并兼容原有 `wip/action_needed/active/closed` 字段）：
  1. **待我处理**：`holder = human`；`gates/*.md` 中 `decision = pending`；`blocked` 超过 `blocked_escalate_hours`；`state = reported` 的 bug（待分诊）；超预算/返工熔断升级
  2. 按状态分组的在途工作项表（ID、标题、类型、级别、优先级、持球、分支、更新时间、停留时长，超过 `stale_hours` 标 ⚠️）
  3. WIP：真正占槽在途数（`in_progress`）vs `wip_limit`，以及未开始/正在执行/已完成计数
  4. 最近关闭
- `--html [PATH]`：生成零依赖、可离线打开的单文件只读 HTML 进度看板（默认路径取 `[board].html_output` 或 `docs/work/BOARD.html`），内含 5 大模块（治理总览、待我处理、三态/流水线双视图看板 + 全局待办清单、单工作项钻取详情抽屉、团队健康度量与 9 角色矩阵），并提供一键复制 `agentteam` CLI 命令。
- `--serve`：基于 Python 标准库启动本地交互式看板 Web 服务（默认仅绑定 `127.0.0.1` + 会话随机 CSRF Token + Origin 校验）。除实时自动刷新观测外，支持受契约约束的半交互式操作（审批/驳回 `chat` 闸门、确认后录入 `platform` 闸门、新建/分诊工作项、状态迁移/阻塞/解除阻塞、按需运行 `validate`/`check`）；**绝不自动 `git commit` 或 `git push`**，且对非当前 worktree 分支的工作项仅允许只读查看。
- 分支模式的网页版看板本机会建立可重建的 SQLite 索引（默认 `~/.local/state/agent-team/dashboard-v1.sqlite3`；可用 `AGENTTEAM_DASHBOARD_DB` 指定隔离路径）。无变更刷新只核对状态引用，复用索引；初次构建或来源变化才读取制品。工单更新时间与最近一次核实来源的时间分开。配置的本地接收仓不可读时，保留最后核实的快照并标记过期；没有快照时不冒充实时。交付回执单独出现不等于结项。主线不安装接收仓；本地交付模式仅使用已安装 Kit 的受信配置适配器，不支持无适配器时以工作区替代正式接收仓。
- `--projects`：读取同一索引中已加载项目的快照与最近核实时间，不扫描或发现其他仓库，不承诺未打开项目的实时进展。兼容工作树模式和静态 HTML 的行为不变。外部测试运行器可使用 `board-event` 显式接入；遗留运行器不会自动报送，不能从工单状态推断执行结果。
- 接入时，在实际测试开始前登记同一运行 ID 的 `running`，测试命令返回后按退出码登记 `passed` 或 `failed`。重复同一阶段是幂等的；结束结果不可改写，重试用新 ID。最新开始的运行优先，旧运行晚结束不会抢占。记录仅供本机看板，不代表独立 QA 签核、合入或结项；不用在运行 ID 中放入凭证或私人数据。请使用与看板相同的 `--repo` 及数据库路径。
- `hide_security_details = true` 时，带 `sensitive = true` 的 bug 标题替换为"安全问题（严重级）"，并自动脱敏相关详情、闸门摘要与发现项。

### ledger
```
agentteam ledger <ID> [--write]
```
从状态历史计算各状态停留时长，统计返工轮次、各制品发现项数（按严重级）、闸门审批记录，生成"阶段耗时"等数据块；`--write` 时替换 `ledger.md` 中 `<!-- agentteam:ledger:start -->` 与 `<!-- agentteam:ledger:end -->` 之间的内容。

### doctor
```
agentteam doctor
```
检查：Python 版本；git 可用；`.agent-team/team.toml` 可解析且字段合法（角色、闸门、级别）；`team.toml` 的 `framework` 版本与 kit `VERSION` 的 MAJOR 一致（不一致 = 错误，MINOR/PATCH 不一致 = 警告）；`core.hooksPath` 已设置为 `.githooks`；契约自检（每个制品模板存在且包含全部必需章节，consumers 的角色都存在，states.toml 中引用的制品与闸门都在契约中定义）。

### next-id
```
agentteam next-id <req|bug|debt|inc>
```

### state
```
agentteam state init
agentteam state show <ID> [--file status.md|ledger.md|gates/<gate>.md]
agentteam state set <ID> <key> <value> [--by cto|human] [--reason TEXT]
agentteam state migrate [--delete-worktree-copies] [--dry-run]
agentteam state pull [--remote origin]
agentteam state push [--remote origin]
agentteam state log [<ID>] [--limit 20]
```
管理独立 Git 状态分支（默认 `agent-team/state`，配置位于 `team.toml [state]`）：
- `mode = "branch"` 时，`status.md`、`gates/*.md`、`ledger.md` 统一通过 Git plumbing 无工作树直接读写到 `refs/heads/agent-team/state`，跨所有业务分支与 worktree 保持全局唯一真相；业务分支只保留与代码版本强绑定的制品和静态 `meta.toml`（供 `verify-merge` 校验）。
- `state set` 仅允许修改白名单元数据字段（`verifying.*`、`budget.*`、`escaped_from`、`severity`、`priority`、`tier`、`has_ui`、`sensitive`、`branch`、`title`、`merge_scope`、`links.*`），禁止绕过 `transition` 直接改 `state`。
- `state migrate` 扫描当前工作区与**全部本地分支**（含 `main`/`develop`/`wi/*`/`hotfix/*`/`codex/*` 等）取最新 `updated` 收敛写入 `agent-team/state`，生成 `meta.toml`，并将 `team.toml` 切换为 `mode = "branch"`。
- `state pull` / `push` 与远端同步状态分支；`state log` 查看状态分支提交审计历史。
