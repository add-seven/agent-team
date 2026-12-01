"""工作项相关命令：next-id、new、scaffold、hash、findings、gate。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .context import (
    AppContext,
    VALID_PRIORITIES,
    VALID_SEVERITIES,
    VALID_TIERS,
    VALID_TYPES,
    UsageError,
    artifact_version_ref,
    get_applicable_consumers,
    is_artifact_applicable,
    now_iso,
    resolve_input_ref,
)
from .git_utils import (
    file_is_dirty,
    file_short_hash,
    file_short_hash_at_rev,
    list_local_branches,
    list_tree_dirs,
    run_git,
)
from .state_branch_cmd import write_meta_toml
from .state_cmd import _get_machine_for_type, append_history_row
from .toml_io import FrontMatterError, format_front_matter, parse_front_matter
from .validate_cmd import collect_work_item_artifacts

_TYPE_PREFIX = {"req": "REQ", "bug": "BUG", "debt": "DEBT", "inc": "INC"}
_SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]*$")


def allocate_next_id(ctx: AppContext, wi_type: str) -> str:
    """扫描状态分支、工作区与所有本地分支 docs/work/，返回同类型下一个四位 ID。"""
    if wi_type not in _TYPE_PREFIX:
        raise UsageError(f"非法工作项类型 '{wi_type}'，可选: {', '.join(VALID_TYPES)}")
    prefix = _TYPE_PREFIX[wi_type]
    pat = re.compile(rf"^{prefix}-(\d{{4}})(?:-|$)")
    max_num = 0

    for item in ctx.state_store.list_items():
        m = pat.match(str(item.get("id", "")))
        if m:
            max_num = max(max_num, int(m.group(1)))

    work_root = ctx.work_root()
    if work_root.is_dir():
        for p in work_root.iterdir():
            if p.is_dir():
                m = pat.match(p.name)
                if m:
                    max_num = max(max_num, int(m.group(1)))

    for branch in list_local_branches(ctx.repo_root):
        if branch == ctx.state_branch:
            continue
        for dirname in list_tree_dirs(ctx.repo_root, branch, "docs/work"):
            m = pat.match(dirname)
            if m:
                max_num = max(max_num, int(m.group(1)))

    return f"{prefix}-{max_num + 1:04d}"


def cmd_next_id(ctx: AppContext, args: Any) -> int:
    next_id = allocate_next_id(ctx, args.type)
    ctx.emit(next_id, {"type": args.type, "next_id": next_id})
    return 0


def _default_body_for_artifact(contracts: dict[str, Any], artifact_id: str) -> str:
    art_cfg = contracts.get("artifacts", {}).get(artifact_id, {})
    sections = art_cfg.get("required_sections", [])
    if artifact_id == "ledger":
        parts = ["\n<!-- agentteam:ledger:start -->\n<!-- agentteam:ledger:end -->\n"]
        for s in sections:
            parts.append(f"\n## {s}\n\n（待补充）\n")
        return "".join(parts)
    parts = []
    for s in sections:
        parts.append(f"\n## {s}\n\n<填写>\n")
    return "".join(parts) if parts else "\n"


def _load_template_body(ctx: AppContext, artifact_id: str) -> tuple[dict[str, Any], str]:
    art_cfg = ctx.contracts.get("artifacts", {}).get(artifact_id, {})
    tpl_rel = art_cfg.get("template")
    if tpl_rel:
        tpl_path = ctx.kit_root / tpl_rel
        if tpl_path.is_file():
            text = tpl_path.read_text(encoding="utf-8")
            try:
                return parse_front_matter(text)
            except FrontMatterError:
                return {}, text
    return {}, _default_body_for_artifact(ctx.contracts, artifact_id)


def _create_work_item_artifact(
    ctx: AppContext,
    work_dir: Path,
    work_id: str,
    artifact_id: str,
    status_data: dict[str, Any],
    dest_path: Path,
    extra_header: dict[str, Any] | None = None,
    author_override: str | None = None,
) -> None:
    art_cfg = ctx.contracts["artifacts"][artifact_id]
    tpl_header, body = _load_template_body(ctx, artifact_id)

    inputs_list: list[str] = []
    for up_id in art_cfg.get("inputs", []):
        up_cfg = ctx.contracts.get("artifacts", {}).get(up_id, {})
        up_file = up_cfg.get("file")
        if up_file:
            up_path = work_dir / up_file
            if up_path.is_file():
                ref = artifact_version_ref(ctx.repo_root, work_dir, up_path)
                if ref:
                    inputs_list.append(ref)

    header: dict[str, Any] = {}
    if art_cfg.get("header_mode") == "ledger":
        header = {
            "work_item": work_id,
            "artifact": "ledger",
            "author_role": "cto",
        }
    else:
        header = {
            "work_item": work_id,
            "artifact": artifact_id,
            "author_role": author_override or art_cfg.get("producer", "cto"),
            "status": "draft",
            "round": 1,
            "inputs": inputs_list,
        }
        # 保留模板中的扩展字段（如 bug 的 regression_before_exit 等）
        for k, v in tpl_header.items():
            if k not in header:
                header[k] = v

    if extra_header:
        header.update(extra_header)

    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_text(format_front_matter(header, body), encoding="utf-8")


def cmd_new(ctx: AppContext, args: Any) -> int:
    wi_type = args.type
    if wi_type not in VALID_TYPES:
        raise UsageError(f"非法类型: {wi_type}")
    slug = args.slug
    if not _SLUG_RE.match(slug):
        raise UsageError(f"slug 仅允许小写英文、数字和连字符: '{slug}'")
    tier = args.tier or "M"
    if tier not in VALID_TIERS:
        raise UsageError(f"非法级别: {tier}")
    priority = args.priority or "P1"
    if priority not in VALID_PRIORITIES:
        raise UsageError(f"非法优先级: {priority}")
    severity = args.severity or ""
    if severity and severity not in VALID_SEVERITIES:
        raise UsageError(f"非法严重级: {severity}")

    work_id = allocate_next_id(ctx, wi_type)
    work_dir = ctx.work_root() / f"{work_id}-{slug}"
    if work_dir.exists():
        raise UsageError(f"目录已存在: {work_dir}")
    work_dir.mkdir(parents=True, exist_ok=True)

    machine = _get_machine_for_type(ctx.states, wi_type)
    initial_state = machine["initial"]
    now = now_iso()

    branch_name = ""
    if args.branch:
        git_cfg = ctx.team.get("git", {})
        if wi_type == "bug" and priority == "P0":
            pattern = git_cfg.get("hotfix_pattern", "hotfix/{id}-{slug}")
        else:
            pattern = git_cfg.get("branch_pattern", "wi/{id}-{slug}")
        branch_name = pattern.format(id=work_id, slug=slug)
        run_git(["checkout", "-b", branch_name], cwd=ctx.repo_root, check=True)

    has_ui = bool(args.ui)
    sensitive = bool(args.sensitive)
    tokens_limit = int(ctx.team.get("budget", {}).get("max_tokens_per_item", 2000000))

    status_data: dict[str, Any] = {
        "id": work_id,
        "type": wi_type,
        "title": args.title,
        "slug": slug,
        "tier": tier,
        "priority": priority,
        "state": initial_state,
        "holder": "cto",
        "branch": branch_name,
        "has_ui": has_ui,
        "sensitive": sensitive,
        "merge_scope": [],
        "created": now,
        "updated": now,
        "severity": severity,
        "escaped_from": "",
        "verifying": {
            "review": "pending",
            "qa": "pending",
            "security": "pending" if (tier == "L" or sensitive) else "na",
        },
        "rounds": {
            "rework": 0,
            "handoff": 0,
            "reopen": 0,
        },
        "blocked": {
            "reason": "",
            "unblock_by": "",
            "since": "",
            "resume_to": "",
        },
        "links": {
            "bugs": [],
            "debts": [],
            "adrs": [],
            "parent": args.parent or "",
        },
        "budget": {
            "tokens_used": 0,
            "tokens_limit": tokens_limit,
        },
    }

    status_body = "\n## 状态历史\n\n| 时间 | 从 | 到 | 操作者 | 依据 |\n|---|---|---|---|---|\n"
    status_body = append_history_row(status_body, now, "—", initial_state, "cto", "创建工作项")
    status_text = format_front_matter(status_data, status_body)

    _, ledger_body = _load_template_body(ctx, "ledger")
    ledger_header = {"work_item": work_id, "artifact": "ledger", "author_role": "cto"}
    ledger_text = format_front_matter(ledger_header, ledger_body)

    dir_name = work_dir.name
    if ctx.state_mode == "branch":
        ctx.state_store.create_work_item_state(
            work_id,
            dir_name,
            status_text,
            ledger_text,
            f"state({work_id}): create work item\n\nWork-Item: {work_id}\nRole: cto",
        )
        write_meta_toml(work_dir, status_data)
        created_files = ["meta.toml", f"{ctx.state_branch}:work/{dir_name}/status.md", f"{ctx.state_branch}:work/{dir_name}/ledger.md"]
    else:
        (work_dir / "status.md").write_text(status_text, encoding="utf-8")
        (work_dir / "ledger.md").write_text(ledger_text, encoding="utf-8")
        created_files = ["status.md", "ledger.md"]

    # 按类型额外创建主制品
    extra_map = {"bug": "bug", "debt": "debt", "inc": "incident"}
    if wi_type in extra_map:
        art_id = extra_map[wi_type]
        fname = ctx.contracts["artifacts"][art_id]["file"]
        _create_work_item_artifact(ctx, work_dir, work_id, art_id, status_data, work_dir / fname)
        created_files.append(fname)

    rel_dir = work_dir.relative_to(ctx.repo_root).as_posix()
    lines = [
        f"✓ 已创建工作项 {work_id}",
        f"  目录: {rel_dir}",
        f"  分支: {branch_name or '（未创建）'}",
        f"  文件: {', '.join(created_files)}",
    ]
    ctx.emit(
        "\n".join(lines),
        {"id": work_id, "dir": rel_dir, "branch": branch_name, "files": created_files},
    )
    return 0


def cmd_scaffold(ctx: AppContext, args: Any) -> int:
    status_data, _, dir_name, wdir = ctx.load_work_item_status(args.id)
    work_dir = wdir if wdir is not None else (ctx.work_root() / dir_name)
    work_dir.mkdir(parents=True, exist_ok=True)
    work_id = status_data.get("id", args.id)
    artifact_id = args.artifact

    if artifact_id == "gate":
        raise UsageError("创建闸门记录请使用: agentteam gate request <ID> <gate>")
    if artifact_id not in ctx.contracts.get("artifacts", {}):
        raise UsageError(f"未知制品类型: '{artifact_id}'")

    if artifact_id == "handoff":
        if not args.role or not args.target:
            raise UsageError("scaffold handoff 需要同时指定 --role 与 --target")
        if args.role not in ctx.valid_roles():
            raise UsageError(f"非法角色 ID: '{args.role}'")
        target_cfg = ctx.contracts.get("artifacts", {}).get(args.target)
        if not target_cfg or not target_cfg.get("file"):
            raise UsageError(f"非法的被验收制品: '{args.target}'")
        target_path = work_dir / target_cfg["file"]
        if not target_path.is_file():
            raise UsageError(f"被验收制品不存在: {target_path}")
        ver_ref = artifact_version_ref(ctx.repo_root, work_dir, target_path)
        if not ver_ref:
            raise UsageError(f"被验收制品 {target_path.name} 尚未提交到 git，无法获取版本号")

        dest = work_dir / "handoff" / f"{args.target}--{args.role}.md"
        if dest.exists():
            ctx.emit(f"✗ 文件已存在: {dest.relative_to(ctx.repo_root).as_posix()}", {"ok": False})
            return 1
        _create_work_item_artifact(
            ctx,
            work_dir,
            work_id,
            "handoff",
            status_data,
            dest,
            extra_header={
                "target": args.target,
                "target_version": ver_ref,
                "verdict": "not_ready",
                "inputs": [ver_ref],
            },
            author_override=args.role,
        )
    elif artifact_id == "adr":
        if not args.adr_slug:
            raise UsageError("scaffold adr 需要指定 --adr-slug")
        if not _SLUG_RE.match(args.adr_slug):
            raise UsageError(f"adr-slug 仅允许小写英文、数字和连字符: '{args.adr_slug}'")
        adr_dir = ctx.repo_root / "docs" / "memory" / "adr"
        adr_dir.mkdir(parents=True, exist_ok=True)
        max_num = 0
        for p in adr_dir.glob("*.md"):
            m = re.match(r"^(\d{4})-", p.name)
            if m:
                max_num = max(max_num, int(m.group(1)))
        dest = adr_dir / f"{max_num + 1:04d}-{args.adr_slug}.md"
        if dest.exists():
            ctx.emit(f"✗ 文件已存在: {dest.relative_to(ctx.repo_root).as_posix()}", {"ok": False})
            return 1
        _create_work_item_artifact(ctx, work_dir, work_id, "adr", status_data, dest)
        from .project_cmd import sync_adr_index
        sync_adr_index(ctx.repo_root, ctx.kit_root)
    else:
        fname = ctx.contracts["artifacts"][artifact_id].get("file")
        if not fname:
            raise UsageError(f"制品 '{artifact_id}' 不支持直接 scaffold")
        dest = work_dir / fname
        if dest.exists():
            ctx.emit(f"✗ 文件已存在: {dest.relative_to(ctx.repo_root).as_posix()}", {"ok": False})
            return 1
        _create_work_item_artifact(ctx, work_dir, work_id, artifact_id, status_data, dest)

    rel = dest.relative_to(ctx.repo_root).as_posix()
    ctx.emit(f"✓ 已生成 {rel}", {"ok": True, "path": rel})
    return 0


def cmd_hash(ctx: AppContext, args: Any) -> int:
    outputs: list[str] = []
    errors: list[str] = []
    repo_res = ctx.repo_root.resolve()
    work_root = (repo_res / "docs" / "work").resolve()

    for raw in args.paths:
        p = Path(raw)
        abs_p = p.resolve() if p.is_absolute() else (Path.cwd() / p).resolve()
        if not abs_p.is_file():
            # 也尝试相对 repo 根
            alt = (repo_res / raw).resolve()
            if alt.is_file():
                abs_p = alt
            else:
                errors.append(f"文件不存在: {raw}")
                continue
        try:
            rel_repo = abs_p.relative_to(repo_res).as_posix()
        except ValueError:
            errors.append(f"文件不在仓库内: {raw}")
            continue
        if file_is_dirty(ctx.repo_root, rel_repo):
            errors.append(f"文件有未提交改动或未追踪: {rel_repo}")
            continue
        h = file_short_hash(ctx.repo_root, rel_repo)
        if not h:
            errors.append(f"文件尚未提交: {rel_repo}")
            continue

        # 工作项内顶层制品输出 <文件名>@<hash>，其余（如 ADR）输出相对仓库根路径@<hash>
        display_name = rel_repo
        try:
            rel_w = abs_p.relative_to(work_root).as_posix()
            if len(rel_w.split("/")) == 2:
                display_name = abs_p.name
        except ValueError:
            pass
        outputs.append(f"{display_name}@{h}")

    if errors:
        ctx.emit("\n".join(f"✗ {e}" for e in errors), {"ok": False, "errors": errors})
        return 1

    ctx.emit("\n".join(outputs), {"ok": True, "hashes": outputs})
    return 0


def cmd_findings(ctx: AppContext, args: Any) -> int:
    work_dir = ctx.find_work_dir(args.id)
    closed_set = set(ctx.contracts.get("common", {}).get("finding_closed", ["verified", "deferred", "rejected"]))
    sev_filter = {s.strip() for s in args.severity.split(",") if s.strip()} if args.severity else None

    rows: list[dict[str, Any]] = []
    for _art_id, path in collect_work_item_artifacts(work_dir, ctx.contracts):
        try:
            header, _ = parse_front_matter(path.read_text(encoding="utf-8"))
        except FrontMatterError:
            continue
        findings = header.get("findings")
        if not isinstance(findings, list):
            continue
        rel = path.relative_to(work_dir).as_posix()
        for f in findings:
            if not isinstance(f, dict):
                continue
            status = str(f.get("status", ""))
            sev = str(f.get("severity", ""))
            if args.open and status in closed_set:
                continue
            if sev_filter and sev not in sev_filter:
                continue
            rows.append({
                "id": str(f.get("id", "")),
                "artifact": rel,
                "severity": sev,
                "status": status,
                "location": str(f.get("location", "")),
                "summary": str(f.get("summary", "")),
                "link": str(f.get("link", "")),
            })

    if not rows:
        ctx.emit("无匹配的发现项。", {"work_item": args.id, "findings": []})
        return 0

    lines = ["| ID | 制品 | 严重级 | 状态 | 位置 | 摘要 | 链接 |", "|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(
            f"| {r['id']} | {r['artifact']} | {r['severity']} | {r['status']} | {r['location']} | {r['summary']} | {r['link']} |"
        )
    ctx.emit("\n".join(lines), {"work_item": args.id, "findings": rows})
    return 0


def _resolve_artifact_hash_for_gate(
    ctx: AppContext,
    work_dir: Path | None,
    dir_name: str,
    status_data: dict[str, Any],
    ref_str: str,
) -> tuple[bool, str]:
    """核对闸门记录的制品版本是否未发生变化；branch 模式下工作树缺少目录时回退到工作分支或 base_branch 校验。"""
    if "@" not in ref_str:
        return False, f"inputs 条目格式错误（缺少 @hash）: {ref_str}"
    ref_name, rec_hash = ref_str.rsplit("@", 1)

    if work_dir is not None:
        try:
            _, _, abs_path = resolve_input_ref(ctx.repo_root, work_dir, ref_str)
        except ValueError as exc:
            return False, str(exc)
        if abs_path.exists():
            rel_repo = abs_path.resolve().relative_to(ctx.repo_root.resolve()).as_posix()
            if file_is_dirty(ctx.repo_root, rel_repo):
                return False, f"被审制品 {ref_name} 有未提交改动，请提交后重新运行 gate request"
            cur_hash = file_short_hash(ctx.repo_root, rel_repo)
            if cur_hash != rec_hash:
                return False, f"被审制品 {ref_name} 版本已变化（request 时 {rec_hash}，当前 {cur_hash}），拒绝记录，请重新运行 gate request"
            return True, ""

    if ctx.state_mode == "branch":
        rel_repo = ref_name if "/" in ref_name else f"docs/work/{dir_name}/{ref_name}"
        candidate_revs: list[str] = []
        wi_branch = str(status_data.get("branch", "")).strip()
        base_branch = str(ctx.team.get("git", {}).get("base_branch", "main")).strip()
        if wi_branch:
            candidate_revs.append(wi_branch)
        if base_branch and base_branch not in candidate_revs:
            candidate_revs.append(base_branch)
        for rev in candidate_revs:
            cur_hash = file_short_hash_at_rev(ctx.repo_root, rev, rel_repo)
            if cur_hash:
                if cur_hash != rec_hash:
                    return False, f"被审制品 {ref_name} 在分支 {rev} 版本已变化（request 时 {rec_hash}，当前 {cur_hash}），拒绝记录，请重新运行 gate request"
                return True, ""

    return False, f"被审制品不存在: {ref_name}"


def cmd_gate(ctx: AppContext, args: Any) -> int:
    status_data, _, dir_name, wdir = ctx.load_work_item_status(args.id)
    work_dir = wdir
    work_id = status_data.get("id", args.id)
    gate_id = args.gate
    gate_cfg = ctx.contracts.get("gates", {}).get(gate_id)
    if not gate_cfg:
        raise UsageError(f"未知闸门: '{gate_id}'")

    if args.gate_action == "request":
        # 收集被审批制品的当前版本
        art_refs: list[str] = []
        for art_id in gate_cfg.get("artifacts", []):
            if not is_artifact_applicable(art_id, status_data, ctx.contracts):
                continue
            art_cfg = ctx.contracts["artifacts"][art_id]
            if art_id == "adr":
                for adr_rel in status_data.get("links", {}).get("adrs", []):
                    adr_p = ctx.repo_root / adr_rel
                    if not adr_p.is_file():
                        ctx.emit(f"✗ ADR 文件不存在: {adr_rel}", {"ok": False})
                        return 1
                    ref = artifact_version_ref(ctx.repo_root, work_dir or (ctx.work_root() / dir_name), adr_p)
                    if not ref:
                        ctx.emit(f"✗ ADR 尚未提交到 git: {adr_rel}", {"ok": False})
                        return 1
                    art_refs.append(ref)
            elif art_cfg.get("file"):
                if work_dir is None:
                    ctx.emit(f"✗ 当前工作树缺少工作项目录 docs/work/{dir_name}/，无法校验被审制品 {art_cfg['file']}", {"ok": False})
                    return 1
                p = work_dir / art_cfg["file"]
                if not p.is_file():
                    ctx.emit(f"✗ 被审制品不存在: {art_cfg['file']}", {"ok": False})
                    return 1
                if file_is_dirty(ctx.repo_root, p.resolve().relative_to(ctx.repo_root.resolve()).as_posix()):
                    ctx.emit(f"✗ 被审制品有未提交改动: {art_cfg['file']}", {"ok": False})
                    return 1
                ref = artifact_version_ref(ctx.repo_root, work_dir, p)
                if not ref:
                    ctx.emit(f"✗ 被审制品尚未提交到 git: {art_cfg['file']}", {"ok": False})
                    return 1
                art_refs.append(ref)

        rnd = 1
        existing_gate = None
        try:
            existing_gate = ctx.state_store.load_gate(work_id, dir_name, gate_id)
        except FrontMatterError:
            existing_gate = None
        if existing_gate is not None:
            old_h, body = existing_gate
            rnd = int(old_h.get("round", 0)) + 1
        else:
            _, body = _load_template_body(ctx, "gate")

        header = {
            "work_item": work_id,
            "artifact": "gate",
            "author_role": "cto",
            "gate": gate_id,
            "decision": "pending",
            "approver": "",
            "quote": "",
            "decided_at": "",
            "artifacts": art_refs,
            "status": "in_review",
            "round": rnd,
            "inputs": list(art_refs),
        }
        saved_loc = ctx.state_store.save_gate(
            work_id,
            dir_name,
            gate_id,
            header,
            body,
            f"state({work_id}): request gate {gate_id} (round {rnd})\n\nWork-Item: {work_id}\nRole: cto",
        )

        # 汇总接手结论与未关闭发现项数
        handoff_summary: list[str] = []
        open_findings = 0
        if work_dir is not None and work_dir.is_dir():
            for art_id in gate_cfg.get("artifacts", []):
                if not is_artifact_applicable(art_id, status_data, ctx.contracts):
                    continue
                for c in get_applicable_consumers(art_id, status_data, ctx.contracts, ctx.team):
                    hp = work_dir / "handoff" / f"{art_id}--{c['role']}.md"
                    if hp.is_file():
                        try:
                            hh, _ = parse_front_matter(hp.read_text(encoding="utf-8"))
                            handoff_summary.append(f"{art_id}->{c['role']}: {hh.get('verdict', '?')}")
                        except FrontMatterError:
                            handoff_summary.append(f"{art_id}->{c['role']}: 解析失败")
                    else:
                        handoff_summary.append(f"{art_id}->{c['role']}: 缺失")

            closed_set = set(ctx.contracts.get("common", {}).get("finding_closed", ["verified", "deferred", "rejected"]))
            for _aid, p in collect_work_item_artifacts(work_dir, ctx.contracts):
                try:
                    h, _ = parse_front_matter(p.read_text(encoding="utf-8"))
                except FrontMatterError:
                    continue
                for f in h.get("findings", []) if isinstance(h.get("findings"), list) else []:
                    if isinstance(f, dict) and f.get("status") not in closed_set:
                        open_findings += 1

        channel = gate_cfg.get("human_channel", "chat")
        action_hint = (
            "请在对话中回复：批准/驳回 + 理由"
            if channel == "chat"
            else "请前往代码托管平台 / CI 环境亲自批准 PR 或触发部署"
        )

        lines = [
            f"=== 闸门审批请求：{gate_cfg.get('name', gate_id)} ({gate_id}) ===",
            f"工作项: {work_id} ({status_data.get('title', '')})",
            f"轮次: {rnd}",
            f"被审制品: {', '.join(art_refs) if art_refs else '无'}",
            f"接手验收: {', '.join(handoff_summary) if handoff_summary else '无'}",
            f"未关闭发现项: {open_findings}",
            f"通道: {channel} — {action_hint}",
            f"记录文件: {saved_loc}",
        ]
        ctx.emit(
            "\n".join(lines),
            {
                "ok": True,
                "gate": gate_id,
                "round": rnd,
                "artifacts": art_refs,
                "handoffs": handoff_summary,
                "open_findings": open_findings,
                "human_channel": channel,
                "path": saved_loc,
            },
        )
        return 0

    if args.gate_action == "record":
        loaded_gate = ctx.state_store.load_gate(work_id, dir_name, gate_id)
        if loaded_gate is None:
            ctx.emit(f"✗ 闸门请求记录不存在: gates/{gate_id}.md，请先运行 gate request", {"ok": False})
            return 1
        if args.decision not in ("approved", "rejected"):
            raise UsageError("decision 必须为 approved 或 rejected")
        channel = gate_cfg.get("human_channel", "chat")
        if channel == "platform" and not args.approver.startswith("platform:"):
            msg = "platform 闸门的 --approver 必须以 'platform:' 开头"
            ctx.emit(f"✗ {msg}", {"ok": False, "error": msg})
            return 1

        header, body = loaded_gate
        recorded_arts = header.get("artifacts", [])
        for ref_str in recorded_arts:
            ok_h, err_h = _resolve_artifact_hash_for_gate(ctx, work_dir, dir_name, status_data, ref_str)
            if not ok_h:
                ctx.emit(f"✗ {err_h}", {"ok": False, "error": err_h})
                return 1

        now = now_iso()
        header["decision"] = args.decision
        header["approver"] = args.approver
        header["quote"] = args.quote
        header["decided_at"] = now
        header["status"] = "approved" if args.decision == "approved" else "changes_requested"

        record_line = f"\n- [{now}] Round {header.get('round', 1)} | {args.decision} | {args.approver} | {args.quote}\n"
        if "## 审批记录" in body:
            body = body.rstrip() + "\n" + record_line.lstrip("\n")
        else:
            body = body.rstrip() + "\n\n## 审批记录\n" + record_line.lstrip("\n")

        saved_loc = ctx.state_store.save_gate(
            work_id,
            dir_name,
            gate_id,
            header,
            body,
            f"state({work_id}): record gate {gate_id}={args.decision}\n\nWork-Item: {work_id}\nRole: human",
        )
        ctx.emit(
            f"✓ 已记录闸门 {gate_id} 决定: {args.decision}（审批人: {args.approver}，位置: {saved_loc}）",
            {"ok": True, "gate": gate_id, "decision": args.decision, "approver": args.approver, "decided_at": now, "path": saved_loc},
        )
        return 0

    raise UsageError(f"未知 gate 子命令: {args.gate_action}")
