"""项目级命令：init、upgrade、doctor、board、ledger。"""

from __future__ import annotations

import re
import shutil
import stat
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from .context import (
    AppContext,
    CheckResult,
    VALID_TIERS,
    UsageError,
    now_iso,
    parse_iso,
)
from .execution_gates import execution_gate_config
from .git_utils import (
    get_config,
    run_git,
    set_config,
)
from .toml_io import FrontMatterError, load_toml_file, parse_front_matter
from .validate_cmd import collect_work_item_artifacts, extract_sections

_AGENTS_START = "<!-- agent-team:start -->"
_AGENTS_END = "<!-- agent-team:end -->"
_LEDGER_START = "<!-- agentteam:ledger:start -->"
_LEDGER_END = "<!-- agentteam:ledger:end -->"
_ADR_INDEX_START = "<!-- agentteam:adr-index:start -->"
_ADR_INDEX_END = "<!-- agentteam:adr-index:end -->"
_ADR_FILE_RE = re.compile(r"^(\d{4})-(.+)\.md$")
_VER_RE = re.compile(r"(\d+)\.(\d+)\.(\d+)")


def _parse_semver(ver: str) -> tuple[int, int, int] | None:
    m = _VER_RE.search(ver)
    if not m:
        return None
    return int(m.group(1)), int(m.group(2)), int(m.group(3))


def _copy_kit(kit_root: Path, dest_kit: Path) -> None:
    """将框架脚本、契约、状态机、模板与 VERSION 复制到项目 .agent-team/kit/。"""
    if dest_kit.exists():
        shutil.rmtree(dest_kit)
    dest_kit.mkdir(parents=True, exist_ok=True)

    # scripts/
    src_scripts = kit_root / "scripts"
    if src_scripts.is_dir():
        shutil.copytree(
            src_scripts,
            dest_kit / "scripts",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )

    # workflows/contracts.toml & states.toml
    wf_dest = dest_kit / "workflows"
    wf_dest.mkdir(parents=True, exist_ok=True)
    for wf_name in ("contracts.toml", "states.toml"):
        src_wf = kit_root / "workflows" / wf_name
        if src_wf.is_file():
            shutil.copy2(src_wf, wf_dest / wf_name)

    # templates/work-item/ & templates/handoff/
    for sub in ("work-item", "handoff"):
        src_tpl = kit_root / "templates" / sub
        if src_tpl.is_dir():
            shutil.copytree(src_tpl, dest_kit / "templates" / sub)

    # methods/
    src_methods = kit_root / "methods"
    if src_methods.is_dir():
        shutil.copytree(src_methods, dest_kit / "methods")

    # VERSION
    src_ver = kit_root / "VERSION"
    if src_ver.is_file():
        shutil.copy2(src_ver, dest_kit / "VERSION")
    else:
        (dest_kit / "VERSION").write_text("0.1.0\n", encoding="utf-8")


def _write_if_needed(src: Path, dst: Path, force: bool, created: list[str], skipped: list[str], repo: Path) -> None:
    rel = dst.relative_to(repo).as_posix()
    if dst.exists() and not force:
        skipped.append(rel)
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, dst)
    created.append(rel)


def _merge_agents_md(src_text: str, dst: Path) -> str:
    block = f"{_AGENTS_START}\n{src_text.strip()}\n{_AGENTS_END}\n"
    if not dst.is_file():
        return block
    existing = dst.read_text(encoding="utf-8")
    if _AGENTS_START in existing and _AGENTS_END in existing:
        pattern = re.compile(re.escape(_AGENTS_START) + r".*?" + re.escape(_AGENTS_END) + r"\n?", re.DOTALL)
        return pattern.sub(block, existing, count=1)
    sep = "\n\n" if existing and not existing.endswith("\n\n") else ""
    return existing.rstrip("\n") + sep + block


def cmd_init(ctx: AppContext, args: Any) -> int:
    repo = ctx.repo_root
    kit = ctx.kit_root
    tpl_proj = kit / "templates" / "project"
    kind = args.kind or "greenfield"
    proj_name = args.name or repo.name
    force = bool(args.force)

    created: list[str] = []
    skipped: list[str] = []

    # 1. .agent-team/team.toml & role-scopes.toml
    at_dir = repo / ".agent-team"
    at_dir.mkdir(parents=True, exist_ok=True)
    for fname in ("team.toml", "role-scopes.toml"):
        src = tpl_proj / "agent-team" / fname
        dst = at_dir / fname
        if src.is_file():
            if dst.exists() and not force:
                skipped.append(dst.relative_to(repo).as_posix())
            else:
                text = src.read_text(encoding="utf-8")
                if fname == "team.toml":
                    text = re.sub(r'^framework\s*=\s*"[^"]*"', f'framework = "agent-team@{ctx.kit_version}"', text, flags=re.M)
                    text = re.sub(r'^name\s*=\s*"[^"]*"', f'name = "{proj_name}"', text, count=1, flags=re.M)
                    text = re.sub(r'^kind\s*=\s*"[^"]*"', f'kind = "{kind}"', text, count=1, flags=re.M)
                dst.write_text(text, encoding="utf-8")
                created.append(dst.relative_to(repo).as_posix())

    # 2. .agent-team/kit/
    _copy_kit(kit, at_dir / "kit")
    created.append(".agent-team/kit/")

    # 3. baseline/ & overrides/
    for sub in ("baseline", "overrides"):
        gk = at_dir / sub / ".gitkeep"
        gk.parent.mkdir(parents=True, exist_ok=True)
        if not gk.exists():
            gk.write_text("", encoding="utf-8")
            created.append(gk.relative_to(repo).as_posix())

    # 4. AGENTS.md
    agents_src = tpl_proj / "AGENTS.md"
    agents_dst = repo / "AGENTS.md"
    if agents_src.is_file():
        agents_text = agents_src.read_text(encoding="utf-8")
    else:
        agents_text = f"# Agent Team 项目规则\n\n本项目遵循 `agent-team@{ctx.kit_version}` 研发规范，配置文件位于 `.agent-team/team.toml`。\n"
    agents_dst.write_text(_merge_agents_md(agents_text, agents_dst), encoding="utf-8")
    created.append("AGENTS.md")

    # 5. .githooks/
    hooks_src = tpl_proj / "githooks"
    hooks_dst = repo / ".githooks"
    hooks_dst.mkdir(parents=True, exist_ok=True)
    for hname in ("pre-commit", "commit-msg", "pre-push"):
        src = hooks_src / hname
        dst = hooks_dst / hname
        if src.is_file():
            _write_if_needed(src, dst, force, created, skipped, repo)
            if dst.is_file():
                mode = dst.stat().st_mode
                dst.chmod(mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    try:
        set_config(repo, "core.hooksPath", ".githooks")
    except Exception:
        pass

    # 6. .github/workflows/
    ci_src = tpl_proj / "ci"
    ci_dst = repo / ".github" / "workflows"
    for cname in ("ci.yml", "agent-guard.yml"):
        src = ci_src / cname
        if src.is_file():
            _write_if_needed(src, ci_dst / cname, force, created, skipped, repo)

    # 7. docs/memory/ & docs/work/.gitkeep
    mem_src = tpl_proj / "memory"
    mem_dst = repo / "docs" / "memory"
    if mem_src.is_dir():
        for src in sorted(mem_src.rglob("*")):
            if src.is_file():
                rel_m = src.relative_to(mem_src)
                _write_if_needed(src, mem_dst / rel_m, force, created, skipped, repo)
    else:
        (mem_dst / "adr").mkdir(parents=True, exist_ok=True)
        (mem_dst / "roles").mkdir(parents=True, exist_ok=True)
        for gk in (mem_dst / "adr" / ".gitkeep", mem_dst / "roles" / ".gitkeep"):
            if not gk.exists():
                gk.write_text("", encoding="utf-8")
                created.append(gk.relative_to(repo).as_posix())

    work_gk = repo / "docs" / "work" / ".gitkeep"
    work_gk.parent.mkdir(parents=True, exist_ok=True)
    if not work_gk.exists():
        work_gk.write_text("", encoding="utf-8")
        created.append("docs/work/.gitkeep")

    # 8. 若 team.toml 启用独立状态分支，自动初始化状态分支
    try:
        t_cfg = load_toml_file(at_dir / "team.toml") if (at_dir / "team.toml").is_file() else {}
        st_cfg = t_cfg.get("state", {})
        if isinstance(st_cfg, dict) and st_cfg.get("mode") == "branch":
            from .state_store import BranchStateStore
            st_branch = str(st_cfg.get("branch", "agent-team/state") or "agent-team/state")
            st_remote = str(st_cfg.get("remote", "origin") or "origin")
            BranchStateStore(repo, branch=st_branch, remote=st_remote).ensure_initialized()
            created.append(f"git-branch:{st_branch}")
    except Exception:
        pass

    next_step = (
        "下一步（新项目启动）：创建 bootstrap 工作项，由 DevOps 搭建 CI 与一键本地环境并通过人工确认。"
        if kind == "greenfield"
        else "下一步（已有项目接入）：创建 onboarding 工作项，由架构师代码考古、DevOps 建基线并通过人工确认。"
    )

    lines = [
        f"✓ agent-team 初始化完成（项目: {proj_name}，模式: {kind}，框架版本: {ctx.kit_version}）",
        f"  已创建/更新: {len(created)} 项",
    ]
    if skipped:
        lines.append(f"  已跳过（已存在）: {', '.join(skipped)}")
    lines.append(f"  {next_step}")
    ctx.emit("\n".join(lines), {"ok": True, "created": created, "skipped": skipped, "kind": kind})
    return 0


def cmd_upgrade(ctx: AppContext, args: Any) -> int:
    team_path = ctx.repo_root / ".agent-team" / "team.toml"
    if not team_path.is_file():
        raise UsageError(f"未找到 {team_path}，请先运行 agentteam init")

    team_data = load_toml_file(team_path)
    cur_fw = str(team_data.get("framework", ""))
    new_ver = ctx.kit_version
    cur_sv = _parse_semver(cur_fw)
    new_sv = _parse_semver(new_ver)

    if cur_sv and new_sv and cur_sv[0] != new_sv[0]:
        mig_dir = ctx.kit_root / "migrations"
        mig_hint = str(mig_dir / f"v{cur_sv[0]}-to-v{new_sv[0]}.md")
        if not args.yes:
            msg = (
                f"检测到 MAJOR 版本变更（{cur_fw} -> agent-team@{new_ver}）。\n"
                f"请先阅读迁移文档: {mig_hint}\n"
                f"确认后请加 --yes 重新执行 upgrade。"
            )
            ctx.emit(f"✗ {msg}", {"ok": False, "major_change": True, "migration_doc": mig_hint})
            return 1

    _copy_kit(ctx.kit_root, ctx.repo_root / ".agent-team" / "kit")
    raw = team_path.read_text(encoding="utf-8")
    new_raw = re.sub(r'^framework\s*=\s*"[^"]*"', f'framework = "agent-team@{new_ver}"', raw, count=1, flags=re.M)
    team_path.write_text(new_raw, encoding="utf-8")

    ctx.emit(
        f"✓ 已升级 .agent-team/kit/ 并更新 framework 为 agent-team@{new_ver}",
        {"ok": True, "from": cur_fw, "to": f"agent-team@{new_ver}"},
    )
    return 0


def cmd_doctor(ctx: AppContext, args: Any) -> int:
    results: list[CheckResult] = []

    # 1. Python 版本
    py_ver = sys.version_info
    if py_ver >= (3, 11):
        results.append(CheckResult("pass", "Python 版本", f"{py_ver.major}.{py_ver.minor}.{py_ver.micro}"))
    else:
        results.append(CheckResult("fail", "Python 版本", f"需要 >= 3.11，当前 {py_ver.major}.{py_ver.minor}"))

    # 2. git 可用
    git_proc = run_git(["--version"], cwd=ctx.repo_root, check=False)
    if git_proc.returncode == 0:
        results.append(CheckResult("pass", "Git 可用", git_proc.stdout.strip()))
    else:
        results.append(CheckResult("fail", "Git 可用", "未检测到 git"))

    # 3. team.toml 检查
    team_path = ctx.repo_root / ".agent-team" / "team.toml"
    team_data: dict[str, Any] | None = None
    if not team_path.is_file():
        results.append(CheckResult("fail", "team.toml", "缺少 .agent-team/team.toml"))
    else:
        try:
            team_data = load_toml_file(team_path)
            t_errs: list[str] = []
            valid_roles = set(ctx.contracts.get("roles", {}).keys())
            enabled = team_data.get("roles", {}).get("enabled", [])
            bad_roles = [r for r in enabled if r not in valid_roles]
            if bad_roles:
                t_errs.append(f"未知角色: {', '.join(bad_roles)}")
            valid_gates = set(ctx.contracts.get("gates", {}).keys())
            for tier, glist in team_data.get("gates", {}).items():
                if tier not in VALID_TIERS:
                    t_errs.append(f"未知级别: {tier}")
                bad_g = [g for g in glist if g not in valid_gates]
                if bad_g:
                    t_errs.append(f"{tier} 级包含未知闸门: {', '.join(bad_g)}")
            for srole, slist in team_data.get("role_skills", {}).items():
                if srole not in valid_roles:
                    t_errs.append(f"role_skills 包含未知角色: {srole}")
                elif isinstance(slist, list):
                    for sitem in slist:
                        if not isinstance(sitem, str):
                            continue
                        if sitem.startswith("methods/"):
                            if not (ctx.kit_root / sitem).is_file():
                                t_errs.append(f"role_skills.{srole} 引用的方法论文件不存在: {sitem}")
                        elif sitem.startswith("docs/memory/skills/"):
                            sp = ctx.repo_root / sitem
                            if not sp.is_file():
                                t_errs.append(f"role_skills.{srole} 引用的项目技能不存在: {sitem}")
                            else:
                                try:
                                    shdr, _ = parse_front_matter(sp.read_text(encoding="utf-8"))
                                    if shdr.get("status") != "active":
                                        t_errs.append(f"role_skills.{srole} 引用了未激活技能 ({shdr.get('status')}): {sitem}")
                                    if shdr.get("owner_role") and shdr.get("owner_role") != srole:
                                        t_errs.append(f"role_skills.{srole} 引用了其他角色的技能 (owner={shdr.get('owner_role')}): {sitem}")
                                except FrontMatterError as exc:
                                    t_errs.append(f"role_skills.{srole} 技能头部解析失败 ({sitem}): {exc}")
            defined_models = set(team_data.get("models", {}).keys())
            for mrole, mcfg in team_data.get("role_models", {}).items():
                if mrole not in valid_roles:
                    t_errs.append(f"role_models 包含未知角色: {mrole}")
                elif isinstance(mcfg, dict) and defined_models:
                    for mk in ("primary", "s_tier", "fallback"):
                        mv = mcfg.get(mk)
                        if mv and mv not in defined_models:
                            t_errs.append(f"role_models.{mrole}.{mk} 引用了未定义的模型别名: {mv}")
            try:
                execution_gate_config(team_data)
            except UsageError as exc:
                t_errs.append(str(exc))
            st_cfg = team_data.get("state")
            if st_cfg is not None:
                if not isinstance(st_cfg, dict):
                    t_errs.append("state 必须是 TOML 表")
                else:
                    smode = st_cfg.get("mode", "worktree")
                    if smode not in ("branch", "worktree"):
                        t_errs.append(f"state.mode 非法: {smode!r}（仅支持 branch 或 worktree）")
                    if smode == "branch" and not str(st_cfg.get("branch", "agent-team/state")).strip():
                        t_errs.append("state.branch 不能为空")
            if t_errs:
                results.append(CheckResult("fail", "team.toml 字段", "; ".join(t_errs)))
            else:
                results.append(CheckResult("pass", "team.toml 字段"))
        except Exception as exc:
            results.append(CheckResult("fail", "team.toml 解析", str(exc)))

    # 4. framework 版本对比
    if team_data is not None:
        fw_str = str(team_data.get("framework", ""))
        fw_sv = _parse_semver(fw_str)
        kit_sv = _parse_semver(ctx.kit_version)
        if not fw_sv or not kit_sv:
            results.append(CheckResult("fail", "框架版本", f"无法解析版本: team='{fw_str}', kit='{ctx.kit_version}'"))
        elif fw_sv[0] != kit_sv[0]:
            results.append(CheckResult("fail", "框架版本", f"MAJOR 不一致: team={fw_str}, kit={ctx.kit_version}"))
        elif fw_sv != kit_sv:
            results.append(CheckResult("warn", "框架版本", f"MINOR/PATCH 不一致: team={fw_str}, kit={ctx.kit_version}"))
        else:
            results.append(CheckResult("pass", "框架版本", f"{fw_str}"))

    # 5. core.hooksPath
    hooks_path = get_config(ctx.repo_root, "core.hooksPath")
    if hooks_path == ".githooks":
        results.append(CheckResult("pass", "Git 钩子路径", ".githooks"))
    else:
        results.append(CheckResult("fail", "Git 钩子路径", f"期望 '.githooks'，当前为 '{hooks_path or '未设置'}'"))

    # 6. 契约自检
    contracts = ctx.contracts
    roles_defined = set(contracts.get("roles", {}).keys())
    artifacts_defined = set(contracts.get("artifacts", {}).keys())
    gates_defined = set(contracts.get("gates", {}).keys())

    tpl_errors: list[str] = []
    consumer_errors: list[str] = []
    for art_id, art_cfg in contracts.get("artifacts", {}).items():
        tpl_rel = art_cfg.get("template")
        if tpl_rel:
            tpl_p = ctx.kit_root / tpl_rel
            if not tpl_p.is_file():
                tpl_errors.append(f"{art_id}: 模板不存在 ({tpl_rel})")
            else:
                try:
                    _, body = parse_front_matter(tpl_p.read_text(encoding="utf-8"))
                except FrontMatterError:
                    body = tpl_p.read_text(encoding="utf-8")
                secs = extract_sections(body)
                missing = [s for s in art_cfg.get("required_sections", []) if s not in secs]
                if missing:
                    tpl_errors.append(f"{art_id}: 模板缺少章节 {', '.join(missing)}")
        for c in art_cfg.get("consumers", []):
            if c.get("role") not in roles_defined:
                consumer_errors.append(f"{art_id} consumer '{c.get('role')}' 未定义")

    if tpl_errors:
        results.append(CheckResult("fail", "契约模板自检", "; ".join(tpl_errors)))
    else:
        results.append(CheckResult("pass", "契约模板自检"))

    if consumer_errors:
        results.append(CheckResult("fail", "契约接手方自检", "; ".join(consumer_errors)))
    else:
        results.append(CheckResult("pass", "契约接手方自检"))

    # states.toml 引用检查
    state_errors: list[str] = []
    for key, val in ctx.states.items():
        if not isinstance(val, dict):
            continue
        for tr in val.get("transitions", []):
            for req in tr.get("requires", []):
                if req.startswith(("exists:", "artifact_valid:", "artifact_ready:", "artifact_approved:", "handoff_ready:", "not_stale:")):
                    aid = req.split(":", 1)[1]
                    if aid not in artifacts_defined:
                        state_errors.append(f"状态机引用了未定义制品 '{aid}'")
                elif req.startswith("evidence_covers:"):
                    aid = req.split(":", 2)[1]
                    if aid not in artifacts_defined:
                        state_errors.append(f"状态机引用了未定义制品 '{aid}'")
                elif req.startswith("gate_approved:"):
                    gid = req.split(":", 1)[1]
                    if gid not in gates_defined:
                        state_errors.append(f"状态机引用了未定义闸门 '{gid}'")

    if state_errors:
        results.append(CheckResult("fail", "状态机引用自检", "; ".join(state_errors)))
    else:
        results.append(CheckResult("pass", "状态机引用自检"))

    # 7. ADR 索引同步检查
    adr_dir = ctx.repo_root / "docs" / "memory" / "adr"
    if adr_dir.is_dir():
        adr_files = sorted(p.name for p in adr_dir.glob("*.md") if _ADR_FILE_RE.match(p.name))
        if adr_files:
            readme_p = adr_dir / "README.md"
            readme_txt = readme_p.read_text(encoding="utf-8") if readme_p.is_file() else ""
            missing_adr = [f for f in adr_files if f not in readme_txt]
            if missing_adr:
                results.append(
                    CheckResult(
                        "warn",
                        "ADR 索引同步",
                        f"以下 ADR 未出现在 docs/memory/adr/README.md（请运行 agentteam adr-index）: {', '.join(missing_adr)}",
                    )
                )
            else:
                results.append(CheckResult("pass", "ADR 索引同步", f"已收录 {len(adr_files)} 条"))

    # 8. 独立状态分支检查
    if ctx.state_mode == "branch":
        if ctx.state_store.is_initialized():
            results.append(CheckResult("pass", "独立状态分支", f"{ctx.state_branch}"))
        else:
            results.append(
                CheckResult(
                    "warn",
                    "独立状态分支",
                    f"状态分支 '{ctx.state_branch}' 尚未初始化（请运行 agentteam state init 或 agentteam state migrate）",
                )
            )
        # 检查工作树是否残留旧 status.md
        stale_status_files = [
            p.relative_to(ctx.repo_root).as_posix()
            for p in sorted(ctx.work_root().glob("*/status.md"))
        ] if ctx.work_root().is_dir() else []
        if stale_status_files:
            results.append(
                CheckResult(
                    "warn",
                    "工作树冗余状态文件",
                    f"当前为 branch 状态模式，但工作树残留旧 status.md（建议执行 agentteam state migrate --delete-worktree-copies）: {', '.join(stale_status_files[:5])}",
                )
            )

    ok = all(r.status != "fail" for r in results)
    lines = [f"agentteam doctor: {'通过' if ok else '存在错误'}"] + [r.format_line() for r in results]
    ctx.emit("\n".join(lines), {"ok": ok, "checks": [r.to_dict() for r in results]})
    return 0 if ok else 1


def cmd_board(ctx: AppContext, args: Any) -> int:
    from .board_data import build_board_snapshot
    from .board_server import serve_board, write_static_html

    if getattr(args, "projects", False):
        from .board_index import indexed_projects
        if getattr(args, "serve", False) or getattr(args, "write", False) or getattr(args, "html", None) is not None:
            raise UsageError("--projects 不可与 --serve、--write 或 --html 同用")
        rows = indexed_projects()
        lines = ["本机看板索引：仅汇总已加载项目，以下时间为各项目最近一次成功核实。"]
        for row in rows:
            counts = row["buckets"]
            lines.append(f"- {row['project_name']}：待办 {counts.get('todo', 0)}，"
                         f"进行中 {counts.get('in_progress', 0)}，已完成 {counts.get('done', 0)}；"
                         f"核实 {row['last_successful_source_check_at'] or '尚未核实'}")
        if not rows:
            lines.append("尚无索引；先打开相应项目的网页版看板。")
        ctx.emit("\n".join(lines), {"projects": rows})
        return 0

    board_cfg = ctx.team.get("board", {})

    if getattr(args, "serve", False):
        return serve_board(
            ctx,
            host=str(getattr(args, "host", "127.0.0.1") or "127.0.0.1"),
            port=int(getattr(args, "port", 8765)),
            open_browser=not bool(getattr(args, "no_open", False)),
        )

    html_arg = getattr(args, "html", None)
    if html_arg is not None:
        html_rel = html_arg or str(board_cfg.get("html_output", "docs/work/BOARD.html"))
        html_path = Path(html_rel)
        if not html_path.is_absolute():
            html_path = ctx.repo_root / html_path
        written = write_static_html(ctx, html_path)
        try:
            disp = written.relative_to(ctx.repo_root).as_posix()
        except ValueError:
            disp = str(written)
        ctx.emit(f"✓ 已导出静态 HTML 进度看板: {disp}", {"ok": True, "html_path": disp})
        return 0

    snapshot = build_board_snapshot(ctx, include_checks=False)
    action_needed = snapshot["action_needed"]
    active_by_state = snapshot["active"]
    closed_items = snapshot["closed"]
    wip_info = snapshot["wip"]
    active_count = wip_info["active"]
    in_progress_count = wip_info["in_progress"]
    wip_limit = wip_info["limit"]
    buckets = snapshot["summary"]["buckets"]

    md: list[str] = [f"# 工作项看板\n\n> 生成时间：{snapshot['generated_at']}\n"]

    md.append("## 待我处理\n")
    if not action_needed:
        md.append("（暂无需要人类处理的事项）\n")
    else:
        md.append("| ID | 标题 | 状态 | 持球 | 原因 |")
        md.append("|---|---|---|---|---|")
        for a in action_needed:
            md.append(f"| {a['id']} | {a['title']} | {a['state']} | {a['holder']} | {'; '.join(a['reasons'])} |")
        md.append("")

    md.append("## 在途工作项\n")
    if not active_by_state:
        md.append("（暂无在途工作项）\n")
    else:
        for st in sorted(active_by_state.keys()):
            md.append(f"### {st}\n")
            md.append("| ID | 标题 | 类型 | 级别 | 优先级 | 持球 | 分支 | 更新时间 | 停留时长 |")
            md.append("|---|---|---|---|---|---|---|---|---|")
            for e in active_by_state[st]:
                age_str = f"{e['age_hours']}h ⚠️" if e["stale"] else f"{e['age_hours']}h"
                md.append(
                    f"| {e['id']} | {e['title']} | {e['type']} | {e['tier']} | {e['priority']} | {e['holder']} | {e['branch']} | {e['updated']} | {age_str} |"
                )
            md.append("")

    wip_flag = " ⚠️ 超出上限" if in_progress_count > wip_limit else ""
    md.append(
        f"## WIP\n\n当前占槽在途：**{in_progress_count} / {wip_limit}**{wip_flag}"
        f"（未开始 {buckets['todo']} · 正在执行 {buckets['in_progress']} · 已完成 {buckets['done']} · 非终态合计 {active_count}）\n"
    )

    md.append("## 最近关闭\n")
    if not closed_items:
        md.append("（暂无已关闭工作项）\n")
    else:
        closed_sorted = sorted(closed_items, key=lambda x: x["updated"], reverse=True)[:10]
        md.append("| ID | 标题 | 类型 | 级别 | 状态 | 更新时间 |")
        md.append("|---|---|---|---|---|---|")
        for c in closed_sorted:
            md.append(f"| {c['id']} | {c['title']} | {c['type']} | {c['tier']} | {c['state']} | {c['updated']} |")
        md.append("")

    md_text = "\n".join(md)
    if args.write:
        out_rel = board_cfg.get("output", "docs/work/BOARD.md")
        out_path = ctx.repo_root / out_rel
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(md_text, encoding="utf-8")

    ctx.emit(md_text, snapshot)
    return 0


def _parse_history_rows(body: str) -> list[tuple[datetime | None, str, str, str, str]]:
    rows: list[tuple[datetime | None, str, str, str, str]] = []
    secs = extract_sections(body)
    hist_text = secs.get("状态历史", "")
    for line in hist_text.splitlines():
        s = line.strip()
        if not s.startswith("|") or s.startswith("|---") or "| 时间 |" in s:
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) >= 5:
            rows.append((parse_iso(cells[0]), cells[1], cells[2], cells[3], cells[4]))
    return rows


def cmd_ledger(ctx: AppContext, args: Any) -> int:
    status_data, status_body, dir_name, work_dir = ctx.load_work_item_status(args.id)
    history = _parse_history_rows(status_body)

    # 计算各状态停留时长（分钟）
    durations: dict[str, float] = {}
    for idx, (dt, _frm, to_st, _by, _reason) in enumerate(history):
        if dt is None:
            continue
        if idx + 1 < len(history) and history[idx + 1][0] is not None:
            end_dt = history[idx + 1][0]
        elif to_st in ("closed", "cancelled", "rejected"):
            end_dt = dt
        else:
            end_dt = datetime.now().astimezone()
        mins = max(0.0, (end_dt - dt).total_seconds() / 60.0)
        durations[to_st] = durations.get(to_st, 0.0) + mins

    # 统计发现项
    findings_stats: dict[str, dict[str, int]] = {}
    if work_dir is not None and work_dir.is_dir():
        for _aid, path in collect_work_item_artifacts(work_dir, ctx.contracts):
            try:
                h, _ = parse_front_matter(path.read_text(encoding="utf-8"))
            except FrontMatterError:
                continue
            flist = h.get("findings")
            if isinstance(flist, list) and flist:
                rel = path.relative_to(work_dir).as_posix()
                bucket = findings_stats.setdefault(rel, {})
                for f in flist:
                    if isinstance(f, dict):
                        sev = str(f.get("severity", "unknown"))
                        bucket[sev] = bucket.get(sev, 0) + 1

    # 统计闸门审批记录（从 state_store 读取）
    gates_records: list[dict[str, str]] = []
    for gid, gh, _gb in ctx.state_store.list_gates(str(status_data.get("id", args.id)), dir_name):
        gates_records.append({
            "gate": str(gh.get("gate", gid)),
            "decision": str(gh.get("decision", "")),
            "approver": str(gh.get("approver", "")),
            "decided_at": str(gh.get("decided_at", "")),
        })

    rounds = status_data.get("rounds", {})
    budget = status_data.get("budget", {})

    block_lines: list[str] = [
        "### 自动统计摘要",
        "",
        "| 阶段 | 停留时长（分钟） |",
        "|---|---|",
    ]
    if durations:
        for st, mins in durations.items():
            block_lines.append(f"| {st} | {mins:.1f} |")
    else:
        block_lines.append("| （无记录） | 0.0 |")

    block_lines.extend([
        "",
        f"- 返工轮次：`rework={rounds.get('rework', 0)}`，`handoff={rounds.get('handoff', 0)}`，`reopen={rounds.get('reopen', 0)}`",
        f"- Token 消耗：`{budget.get('tokens_used', 0)} / {budget.get('tokens_limit', 0)}`",
        "",
        "#### 发现项统计",
    ])
    if findings_stats:
        for rel, sevs in findings_stats.items():
            parts = ", ".join(f"{k}={v}" for k, v in sorted(sevs.items()))
            block_lines.append(f"- `{rel}`: {parts}")
    else:
        block_lines.append("- 无发现项")

    block_lines.append("")
    block_lines.append("#### 闸门审批")
    if gates_records:
        for g in gates_records:
            block_lines.append(f"- `{g['gate']}`: {g['decision']}（审批人: {g['approver'] or '—'}，时间: {g['decided_at'] or '—'}）")
    else:
        block_lines.append("- 无闸门记录")

    block_text = "\n".join(block_lines)

    if args.write:
        wid = str(status_data.get("id", args.id))
        raw = ctx.state_store.load_ledger(wid, dir_name)
        if raw is None:
            raise UsageError(f"未找到台账文件: ledger.md (工作项 {wid})")
        wrapped = f"{_LEDGER_START}\n{block_text}\n{_LEDGER_END}"
        if _LEDGER_START in raw and _LEDGER_END in raw:
            pat = re.compile(re.escape(_LEDGER_START) + r".*?" + re.escape(_LEDGER_END), re.DOTALL)
            new_raw = pat.sub(wrapped, raw, count=1)
        else:
            new_raw = raw.rstrip("\n") + "\n\n" + wrapped + "\n"
        ctx.state_store.save_ledger(
            wid,
            dir_name,
            new_raw,
            f"state({wid}): update ledger\n\nWork-Item: {wid}\nRole: cto",
        )

    payload = {
        "work_item": status_data.get("id", args.id),
        "durations_minutes": {k: round(v, 1) for k, v in durations.items()},
        "rounds": rounds,
        "budget": budget,
        "findings": findings_stats,
        "gates": gates_records,
    }
    ctx.emit(block_text, payload)
    return 0


def _extract_adr_title(header: dict[str, Any], body: str, slug: str) -> str:
    if header.get("title"):
        return str(header["title"]).strip()
    for line in body.splitlines():
        s = line.strip()
        if s.startswith("# "):
            return s[2:].strip()
    return slug


def sync_adr_index(repo_root: Path, kit_root: Path | None = None) -> list[dict[str, str]]:
    """扫描 docs/memory/adr/NNNN-*.md 并自动更新 docs/memory/adr/README.md 索引表。"""
    adr_dir = repo_root / "docs" / "memory" / "adr"
    adr_dir.mkdir(parents=True, exist_ok=True)
    readme_p = adr_dir / "README.md"

    rows: list[dict[str, str]] = []
    for p in sorted(adr_dir.glob("*.md")):
        m = _ADR_FILE_RE.match(p.name)
        if not m:
            continue
        num, slug = m.group(1), m.group(2)
        raw = p.read_text(encoding="utf-8")
        try:
            header, body = parse_front_matter(raw)
        except FrontMatterError:
            header, body = {}, raw
        title = _extract_adr_title(header, body, slug).replace("|", "\\|")
        status = str(header.get("status", "draft") or "draft")
        work_item = str(header.get("work_item", "") or "—")
        superseded_by = str(header.get("superseded_by", "") or "—")
        rows.append(
            {
                "num": num,
                "title": title,
                "status": status,
                "work_item": work_item,
                "superseded_by": superseded_by,
                "file": p.name,
            }
        )

    table_lines = [
        _ADR_INDEX_START,
        "| 编号 | 标题 | 状态 | 关联工作项 | 替代者（superseded_by） | 文件 |",
        "|---|---|---|---|---|---|",
    ]
    for r in rows:
        table_lines.append(
            f"| {r['num']} | {r['title']} | {r['status']} | {r['work_item']} | {r['superseded_by']} | [{r['file']}](./{r['file']}) |"
        )
    table_lines.append(_ADR_INDEX_END)
    block = "\n".join(table_lines) + "\n"

    if readme_p.is_file():
        existing = readme_p.read_text(encoding="utf-8")
        if _ADR_INDEX_START in existing and _ADR_INDEX_END in existing:
            pat = re.compile(re.escape(_ADR_INDEX_START) + r".*?" + re.escape(_ADR_INDEX_END) + r"\n?", re.DOTALL)
            new_text = pat.sub(block, existing, count=1)
        elif re.search(r"^##\s+索引\b", existing, flags=re.M):
            idx_m = re.search(r"^##\s+索引\b.*$", existing, flags=re.M)
            assert idx_m is not None
            new_text = existing[: idx_m.end()].rstrip("\n") + "\n\n" + block
        else:
            new_text = existing.rstrip("\n") + "\n\n## 索引\n\n" + block
    else:
        tpl = (kit_root / "templates" / "project" / "memory" / "adr" / "README.md") if kit_root else None
        if tpl and tpl.is_file():
            base = tpl.read_text(encoding="utf-8")
            pat = re.compile(re.escape(_ADR_INDEX_START) + r".*?" + re.escape(_ADR_INDEX_END) + r"\n?", re.DOTALL)
            new_text = pat.sub(block, base, count=1) if _ADR_INDEX_START in base else base.rstrip("\n") + "\n\n" + block
        else:
            new_text = "# 架构决策记录（ADR）索引\n\n## 索引\n\n" + block

    readme_p.write_text(new_text, encoding="utf-8")
    return rows


def cmd_adr_index(ctx: AppContext, args: Any) -> int:
    rows = sync_adr_index(ctx.repo_root, ctx.kit_root)
    rel = "docs/memory/adr/README.md"
    ctx.emit(f"✓ 已同步 ADR 索引（共 {len(rows)} 条）: {rel}", {"ok": True, "count": len(rows), "adrs": rows})
    return 0
