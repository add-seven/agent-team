"""状态机检查与迁移命令：check、transition。"""

from __future__ import annotations

import copy
import tomllib
from pathlib import Path
from typing import Any

from .context import (
    AppContext,
    CheckResult,
    UsageError,
    artifact_version_ref,
    get_applicable_consumers,
    get_nested,
    is_artifact_applicable,
    is_gate_applicable,
    now_iso,
    resolve_input_ref,
    set_nested,
)
from .git_utils import file_short_hash, file_short_hash_at_rev, get_config, run_git
from .toml_io import FrontMatterError, format_front_matter, parse_front_matter
from .validate_cmd import collect_work_item_artifacts, validate_artifact_file, validate_artifact_text


def _get_machine_for_type(states_cfg: dict[str, Any], wi_type: str) -> dict[str, Any]:
    for key, val in states_cfg.items():
        if isinstance(val, dict) and wi_type in val.get("applies_to", []):
            return val
    raise UsageError(f"状态机中未找到适用于类型 '{wi_type}' 的定义")


def _artifact_path(ctx: AppContext, work_dir: Path | None, artifact_id: str) -> Path | None:
    if work_dir is None:
        return None
    cfg = ctx.contracts.get("artifacts", {}).get(artifact_id, {})
    fname = cfg.get("file")
    if fname:
        return work_dir / fname
    return None


def _all_findings_in_work_item(work_dir: Path | None, contracts: dict[str, Any]) -> list[tuple[str, dict[str, Any]]]:
    """收集工作项中所有制品的 [[findings]]。"""
    if work_dir is None or not work_dir.is_dir():
        return []
    found: list[tuple[str, dict[str, Any]]] = []
    for _art_id, path in collect_work_item_artifacts(work_dir, contracts):
        try:
            header, _ = parse_front_matter(path.read_text(encoding="utf-8"))
        except FrontMatterError:
            continue
        findings = header.get("findings")
        if isinstance(findings, list):
            rel = path.relative_to(work_dir).as_posix()
            for item in findings:
                if isinstance(item, dict):
                    found.append((rel, item))
    return found


def _check_onboarding_closeout(
    ctx: AppContext,
    status_data: dict[str, Any],
    dir_name: str,
) -> CheckResult:
    requirement = "onboarding_closeout"
    if (
        ctx.team.get("project", {}).get("kind") != "brownfield"
        or status_data.get("type") != "req"
        or status_data.get("slug") != "onboarding"
        or status_data.get("tier") != "S"
        or status_data.get("priority") != "P0"
        or status_data.get("has_ui") is not False
    ):
        return CheckResult("fail", requirement, "仅适用存量项目的 S/P0 无 UI onboarding 工作项")

    work_id = status_data["id"]
    # onboarding 不在普通分级闸门列表中，必须直接检查审批记录。
    try:
        loaded_gate = ctx.state_store.load_gate(work_id, dir_name, "onboarding")
    except FrontMatterError as exc:
        return CheckResult("fail", requirement, str(exc))
    gate = loaded_gate[0] if loaded_gate is not None else {}
    if gate.get("decision") != "approved" or gate.get("status") != "approved":
        return CheckResult("fail", requirement, "onboarding 闸门须已批准")
    approval_fields = ("approver", "quote", "decided_at")
    if (
        gate.get("artifact") != "gate"
        or gate.get("work_item") != work_id
        or gate.get("gate") != "onboarding"
        or any(not isinstance(gate.get(field), str) or not gate[field].strip() for field in approval_fields)
    ):
        return CheckResult("fail", requirement, "onboarding 闸门身份或审批依据不完整")

    git_config = ctx.team.get("git", {})
    base_branch = git_config.get("base_branch", "main")
    candidate_branch = status_data.get("branch")
    if not candidate_branch or candidate_branch == base_branch:
        return CheckResult("fail", requirement, "缺少独立的 onboarding 工作分支")

    remotes = run_git(["remote"], cwd=ctx.repo_root, check=False)
    if remotes.returncode != 0:
        return CheckResult("fail", requirement, "无法读取远端配置")
    remote_names = remotes.stdout.splitlines()
    target_ref = f"refs/heads/{base_branch}"
    if remote_names:
        remote = get_config(ctx.repo_root, f"branch.{base_branch}.remote") or "origin"
        if remote not in remote_names:
            return CheckResult("fail", requirement, "无法确认目标主干使用的远端")
        upstream = get_config(ctx.repo_root, f"branch.{base_branch}.merge")
        upstream_head = f"refs/heads/{base_branch}" if upstream is None else upstream
        if not upstream_head.startswith("refs/heads/") or upstream_head == "refs/heads/":
            return CheckResult("fail", requirement, "目标主干的上游分支配置无效")
        target_ref = f"refs/remotes/{remote}/{upstream_head.removeprefix('refs/heads/')}"

    candidate_ref = f"refs/heads/{candidate_branch}"
    candidate = run_git(["show-ref", "--verify", "--hash", candidate_ref], cwd=ctx.repo_root, check=False)
    if candidate.returncode != 0:
        # 工作分支已清理时，保留的结项标签可提供同一工作项的合并证据。
        candidate_ref = f"refs/tags/wi/{work_id}"
        candidate = run_git(["show-ref", "--verify", "--hash", candidate_ref], cwd=ctx.repo_root, check=False)
        if candidate.returncode != 0:
            return CheckResult("fail", requirement, f"工作分支和结项标签均不存在: {candidate_ref}")
    peeled = run_git(
        ["--no-replace-objects", "rev-parse", "--verify", "--end-of-options", f"{candidate.stdout.strip()}^{{commit}}"],
        cwd=ctx.repo_root, check=False,
    )
    if peeled.returncode != 0:
        return CheckResult("fail", requirement, f"候选引用未指向提交: {candidate_ref}")
    target = run_git(["show-ref", "--verify", "--hash", target_ref], cwd=ctx.repo_root, check=False)
    if target.returncode != 0:
        return CheckResult("fail", requirement, f"目标主干引用不存在: {target_ref}")
    candidate_oid = peeled.stdout.strip()
    target_oid = target.stdout.strip()
    metadata_path = f"docs/work/{dir_name}/meta.toml" if ctx.state_mode == "branch" else f"docs/work/{dir_name}/status.md"
    committed = run_git(
        ["--no-replace-objects", "show", f"{candidate_oid}:{metadata_path}"], cwd=ctx.repo_root, check=False,
    )
    if committed.returncode != 0:
        return CheckResult("fail", requirement, f"工作分支缺少已提交的 {metadata_path}")
    try:
        metadata = tomllib.loads(committed.stdout) if ctx.state_mode == "branch" else parse_front_matter(committed.stdout)[0]
    except (tomllib.TOMLDecodeError, FrontMatterError):
        return CheckResult("fail", requirement, f"工作分支的 {metadata_path} 格式无效")
    if metadata.get("has_ui") is not False or any(
        metadata.get(field) != status_data.get(field) for field in ("id", "type", "slug", "tier")
    ):
        return CheckResult("fail", requirement, "工作分支的工作项元数据与接入记录不一致")

    integrated = run_git(
        ["--no-replace-objects", "merge-base", "--is-ancestor", candidate_oid, target_oid],
        cwd=ctx.repo_root, check=False,
    )
    if integrated.returncode == 1:
        return CheckResult("fail", requirement, f"onboarding 工作分支尚未合入目标主干: {target_ref}")
    if integrated.returncode != 0:
        return CheckResult("fail", requirement, f"无法确认 onboarding 工作分支的合入历史: {target_ref}")
    return CheckResult("pass", requirement, f"{candidate_oid[:12]} 已进入 {target_ref}")


def evaluate_requirement(
    ctx: AppContext,
    work_dir: Path | None,
    status_data: dict[str, Any],
    req: str,
    dir_name: str = "",
) -> CheckResult:
    """按 states.toml DSL 评估单条检查项。"""
    contracts = ctx.contracts
    team = ctx.team
    common = contracts.get("common", {})
    closed_set = set(common.get("finding_closed", ["verified", "deferred", "rejected"]))
    work_id = str(status_data.get("id", ""))
    eff_dir_name = dir_name or (work_dir.name if work_dir is not None else "")

    if req == "onboarding_closeout":
        return _check_onboarding_closeout(ctx, status_data, eff_dir_name)

    if req.startswith("exists:"):
        art_id = req.split(":", 1)[1]
        if not is_artifact_applicable(art_id, status_data, contracts):
            return CheckResult("skip", req, "不适用")
        if art_id == "ledger" and ctx.state_mode == "branch":
            if ctx.state_store.load_ledger(work_id, eff_dir_name) is not None:
                return CheckResult("pass", req)
            return CheckResult("fail", req, "状态分支中缺少 ledger.md")
        p = _artifact_path(ctx, work_dir, art_id)
        if p and p.is_file():
            return CheckResult("pass", req)
        return CheckResult("fail", req, f"缺少制品文件 {art_id}")

    if req.startswith("artifact_valid:"):
        art_id = req.split(":", 1)[1]
        if not is_artifact_applicable(art_id, status_data, contracts):
            return CheckResult("skip", req, "不适用")
        if art_id == "ledger" and ctx.state_mode == "branch":
            raw_lg = ctx.state_store.load_ledger(work_id, eff_dir_name)
            if raw_lg is None:
                return CheckResult("fail", req, "状态分支中缺少 ledger.md")
            res, ok = validate_artifact_text(ctx, work_dir, "ledger", "ledger.md", raw_lg)
            if ok:
                return CheckResult("pass", req)
            fails = [f"{r.label}({r.detail})" for r in res if r.status == "fail"]
            return CheckResult("fail", req, "; ".join(fails))
        p = _artifact_path(ctx, work_dir, art_id)
        if not p or not p.is_file():
            return CheckResult("fail", req, f"制品文件不存在: {art_id}")
        res, ok = validate_artifact_file(ctx, work_dir, art_id, p)
        if ok:
            return CheckResult("pass", req)
        fails = [f"{r.label}({r.detail})" for r in res if r.status == "fail"]
        return CheckResult("fail", req, "; ".join(fails))

    if req.startswith("artifact_ready:"):
        art_id = req.split(":", 1)[1]
        if not is_artifact_applicable(art_id, status_data, contracts):
            return CheckResult("skip", req, "不适用")
        p = _artifact_path(ctx, work_dir, art_id)
        if not p or not p.is_file():
            return CheckResult("fail", req, f"制品文件不存在: {art_id}")
        try:
            header, _ = parse_front_matter(p.read_text(encoding="utf-8"))
        except FrontMatterError as exc:
            return CheckResult("fail", req, str(exc))
        st = header.get("status")
        if st not in ("in_review", "approved"):
            return CheckResult("fail", req, f"status 为 '{st}'，要求 in_review 或 approved")
        art_cfg = contracts.get("artifacts", {}).get(art_id, {})
        if art_cfg.get("evidence_required"):
            evs = header.get("evidence")
            if not isinstance(evs, list) or not evs:
                return CheckResult("fail", req, "缺少证据")
            for idx, ev in enumerate(evs, start=1):
                if not isinstance(ev, dict):
                    return CheckResult("fail", req, f"第 {idx} 条证据格式错误")
                if ev.get("exit_code") != 0 or isinstance(ev.get("exit_code"), bool):
                    return CheckResult("fail", req, f"第 {idx} 条证据退出码非 0: {ev.get('exit_code')}")
                log = str(ev.get("log", "")).strip()
                if not log or (not (work_dir / log).is_file() and not (ctx.repo_root / log).is_file()):
                    return CheckResult("fail", req, f"第 {idx} 条证据日志不存在: {log}")
        return CheckResult("pass", req)

    if req.startswith("artifact_approved:"):
        art_id = req.split(":", 1)[1]
        if not is_artifact_applicable(art_id, status_data, contracts):
            return CheckResult("skip", req, "不适用")
        p = _artifact_path(ctx, work_dir, art_id)
        if not p or not p.is_file():
            return CheckResult("fail", req, f"制品文件不存在: {art_id}")
        try:
            header, _ = parse_front_matter(p.read_text(encoding="utf-8"))
        except FrontMatterError as exc:
            return CheckResult("fail", req, str(exc))
        if header.get("status") != "approved":
            return CheckResult("fail", req, f"status 为 '{header.get('status')}'，要求 approved")
        return CheckResult("pass", req)

    if req.startswith("handoff_ready:"):
        art_id = req.split(":", 1)[1]
        if not is_artifact_applicable(art_id, status_data, contracts):
            return CheckResult("skip", req, "不适用")
        consumers = get_applicable_consumers(art_id, status_data, contracts, team)
        if not consumers:
            return CheckResult("skip", req, "无适用接手方")
        p = _artifact_path(ctx, work_dir, art_id)
        if not p or not p.is_file():
            return CheckResult("fail", req, f"制品文件不存在: {art_id}")
        cur_ver = artifact_version_ref(ctx.repo_root, work_dir, p)
        if not cur_ver:
            return CheckResult("fail", req, f"制品 {p.name} 尚未提交到 git")
        errors: list[str] = []
        for c in consumers:
            role = c["role"]
            hp = work_dir / "handoff" / f"{art_id}--{role}.md"
            if not hp.is_file():
                errors.append(f"缺少接手记录 handoff/{art_id}--{role}.md")
                continue
            try:
                hh, _ = parse_front_matter(hp.read_text(encoding="utf-8"))
            except FrontMatterError as exc:
                errors.append(f"{hp.name} 头部错误: {exc}")
                continue
            if hh.get("verdict") != "ready":
                errors.append(f"{role} 结论为 '{hh.get('verdict')}'")
            if hh.get("target_version") != cur_ver:
                errors.append(f"{role} 验收版本 '{hh.get('target_version')}' != 当前版本 '{cur_ver}'")
            findings = hh.get("findings", [])
            if isinstance(findings, list):
                open_h = [f.get("id", "?") for f in findings if isinstance(f, dict) and f.get("status") not in closed_set]
                if open_h:
                    errors.append(f"{role} 存在未关闭发现项: {', '.join(open_h)}")
        if errors:
            return CheckResult("fail", req, "; ".join(errors))
        return CheckResult("pass", req)

    if req.startswith("gate_approved:"):
        gate_id = req.split(":", 1)[1]
        if not is_gate_applicable(gate_id, status_data, contracts, team):
            return CheckResult("skip", req, "不适用")
        try:
            loaded_gate = ctx.state_store.load_gate(work_id, eff_dir_name, gate_id)
        except FrontMatterError as exc:
            return CheckResult("fail", req, str(exc))
        if loaded_gate is None:
            return CheckResult("fail", req, f"缺少闸门记录 gates/{gate_id}.md")
        gh, _ = loaded_gate
        if gh.get("decision") != "approved":
            return CheckResult("fail", req, f"闸门决定为 '{gh.get('decision')}'，要求 approved")
        approver = str(gh.get("approver", "")).strip()
        if not approver or not str(gh.get("quote", "")).strip() or not str(gh.get("decided_at", "")).strip():
            return CheckResult("fail", req, "闸门缺少 approver / quote / decided_at")
        gate_cfg = contracts.get("gates", {}).get(gate_id, {})
        if gate_cfg.get("human_channel") == "platform" and not approver.startswith("platform:"):
            return CheckResult("fail", req, "platform 闸门 approver 必须以 'platform:' 开头")
        # 检查被审批制品版本未变
        recorded_arts = gh.get("artifacts", [])
        if not isinstance(recorded_arts, list):
            return CheckResult("fail", req, "gates 文件 artifacts 字段格式错误")
        for ref_str in recorded_arts:
            if "@" not in str(ref_str):
                return CheckResult("fail", req, f"artifacts 条目格式错误: {ref_str}")
            ref_name, rec_hash = str(ref_str).rsplit("@", 1)
            checked_ok = False
            if work_dir is not None:
                try:
                    _, _, abs_path = resolve_input_ref(ctx.repo_root, work_dir, ref_str)
                except ValueError as exc:
                    return CheckResult("fail", req, str(exc))
                if abs_path.exists():
                    rel_repo = abs_path.resolve().relative_to(ctx.repo_root.resolve()).as_posix()
                    cur_hash = file_short_hash(ctx.repo_root, rel_repo)
                    if cur_hash != rec_hash:
                        return CheckResult("fail", req, f"被审批制品 {ref_name} 版本已变（审批 {rec_hash}，当前 {cur_hash}）")
                    checked_ok = True
            if not checked_ok and ctx.state_mode == "branch":
                rel_repo = ref_name if "/" in ref_name else f"docs/work/{eff_dir_name}/{ref_name}"
                revs: list[str] = []
                wb = str(status_data.get("branch", "")).strip()
                bb = str(team.get("git", {}).get("base_branch", "main")).strip()
                if wb:
                    revs.append(wb)
                if bb and bb not in revs:
                    revs.append(bb)
                for rev in revs:
                    cur_hash = file_short_hash_at_rev(ctx.repo_root, rev, rel_repo)
                    if cur_hash:
                        if cur_hash != rec_hash:
                            return CheckResult("fail", req, f"被审批制品 {ref_name} 版本已变（审批 {rec_hash}，当前 {cur_hash}）")
                        checked_ok = True
                        break
            if not checked_ok:
                return CheckResult("fail", req, f"被审批制品不存在: {ref_name}")
        return CheckResult("pass", req)

    if req.startswith("not_stale:"):
        art_id = req.split(":", 1)[1]
        if not is_artifact_applicable(art_id, status_data, contracts):
            return CheckResult("skip", req, "不适用")
        p = _artifact_path(ctx, work_dir, art_id)
        if not p or not p.is_file():
            return CheckResult("fail", req, f"制品文件不存在: {art_id}")
        try:
            header, _ = parse_front_matter(p.read_text(encoding="utf-8"))
        except FrontMatterError as exc:
            return CheckResult("fail", req, str(exc))
        inputs = header.get("inputs", [])
        stale: list[str] = []
        for ref_str in inputs:
            try:
                ref_name, rec_hash, abs_path = resolve_input_ref(ctx.repo_root, work_dir, ref_str)
            except ValueError as exc:
                stale.append(str(exc))
                continue
            if not abs_path.exists():
                stale.append(f"上游不存在: {ref_name}")
                continue
            rel_repo = abs_path.resolve().relative_to(ctx.repo_root.resolve()).as_posix()
            cur_hash = file_short_hash(ctx.repo_root, rel_repo)
            if cur_hash != rec_hash:
                stale.append(f"{ref_name} 已过期（引用 {rec_hash}，当前 {cur_hash}）")
        if stale:
            return CheckResult("fail", req, "; ".join(stale))
        return CheckResult("pass", req)

    if req.startswith("findings_closed:"):
        sevs = {s.strip() for s in req.split(":", 1)[1].split(",") if s.strip()}
        unclosed: list[str] = []
        for rel, f in _all_findings_in_work_item(work_dir, contracts):
            if str(f.get("severity", "")) in sevs and str(f.get("status", "")) not in closed_set:
                unclosed.append(f"{rel}#{f.get('id', '?')}({f.get('severity')}/{f.get('status')})")
        if unclosed:
            return CheckResult("fail", req, f"存在未关闭发现项: {', '.join(unclosed)}")
        return CheckResult("pass", req)

    if req == "findings_linked":
        unlinked: list[str] = []
        for rel, f in _all_findings_in_work_item(work_dir, contracts):
            if str(f.get("status", "")) == "deferred" and not str(f.get("link", "")).strip():
                unlinked.append(f"{rel}#{f.get('id', '?')}")
        if unlinked:
            return CheckResult("fail", req, f"deferred 发现项缺少 link: {', '.join(unlinked)}")
        return CheckResult("pass", req)

    if req.startswith("evidence_covers:"):
        parts = req.split(":", 2)
        art_id = parts[1]
        cmd_keys = [c.strip() for c in parts[2].split(",") if c.strip()]
        if not is_artifact_applicable(art_id, status_data, contracts):
            return CheckResult("skip", req, "不适用")
        commands_cfg = team.get("commands", {})
        required_cmds: list[tuple[str, str]] = []
        for ck in cmd_keys:
            cmd_val = str(commands_cfg.get(ck, "")).strip()
            if cmd_val:
                required_cmds.append((ck, cmd_val))
        if not required_cmds:
            return CheckResult("skip", req, "team.toml 中对应命令均为空")
        p = _artifact_path(ctx, work_dir, art_id)
        if not p or not p.is_file():
            return CheckResult("fail", req, f"制品文件不存在: {art_id}")
        try:
            header, _ = parse_front_matter(p.read_text(encoding="utf-8"))
        except FrontMatterError as exc:
            return CheckResult("fail", req, str(exc))
        evs = header.get("evidence", [])
        if not isinstance(evs, list):
            evs = []
        missing: list[str] = []
        for ck, cmd_val in required_cmds:
            matched = False
            for ev in evs:
                if not isinstance(ev, dict):
                    continue
                ev_cmd = str(ev.get("cmd", "")).strip()
                ev_ec = ev.get("exit_code")
                ev_log = str(ev.get("log", "")).strip()
                log_ok = bool(ev_log) and ((work_dir / ev_log).is_file() or (ctx.repo_root / ev_log).is_file())
                if (ev_cmd == cmd_val or cmd_val in ev_cmd) and ev_ec == 0 and not isinstance(ev_ec, bool) and log_ok:
                    matched = True
                    break
            if not matched:
                missing.append(f"{ck}({cmd_val})")
        if missing:
            return CheckResult("fail", req, f"缺少通过的证据: {', '.join(missing)}")
        return CheckResult("pass", req)

    if req == "verifying_done":
        verifying = status_data.get("verifying", {})
        if not isinstance(verifying, dict):
            return CheckResult("fail", req, "status.md 缺少 [verifying] 表")
        errors = []
        for art_id, cfg in contracts.get("artifacts", {}).items():
            vkey = cfg.get("verifying_key")
            if not vkey:
                continue
            val = verifying.get(vkey, "")
            applicable = is_artifact_applicable(art_id, status_data, contracts)
            if applicable:
                if val != "approved":
                    errors.append(f"{vkey} 为 '{val}'（期望 approved）")
            else:
                if val not in ("na", "approved"):
                    errors.append(f"{vkey} 不适用但值为 '{val}'（期望 na）")
        if errors:
            return CheckResult("fail", req, "; ".join(errors))
        return CheckResult("pass", req)

    if req.startswith("field:"):
        dotted = req.split(":", 1)[1]
        val = get_nested(status_data, dotted)
        if val is None or val == "" or val == []:
            return CheckResult("fail", req, f"字段 '{dotted}' 为空")
        return CheckResult("pass", req)

    if req == "bug_regression":
        if work_dir is None:
            return CheckResult("fail", req, "当前工作树缺少 bug.md")
        p = work_dir / "bug.md"
        if not p.is_file():
            return CheckResult("fail", req, "bug.md 不存在")
        try:
            bh, _ = parse_front_matter(p.read_text(encoding="utf-8"))
        except FrontMatterError as exc:
            return CheckResult("fail", req, str(exc))
        before = bh.get("regression_before_exit")
        after = bh.get("regression_after_exit")
        if isinstance(before, bool) or not isinstance(before, int) or before == 0:
            return CheckResult("fail", req, f"regression_before_exit 必须为非 0 整数（当前 {before!r}）")
        if isinstance(after, bool) or not isinstance(after, int) or after != 0:
            return CheckResult("fail", req, f"regression_after_exit 必须为 0（当前 {after!r}）")
        return CheckResult("pass", req)

    return CheckResult("fail", req, f"未知检查项: {req}")


def _find_matching_transitions(
    states_cfg: dict[str, Any],
    wi_type: str,
    wi_tier: str,
    current_state: str,
    target_state: str | None = None,
) -> list[dict[str, Any]]:
    machine = _get_machine_for_type(states_cfg, wi_type)
    candidates: list[dict[str, Any]] = []

    for tr in machine.get("transitions", []):
        if tr.get("from") not in (current_state, "*"):
            continue
        tr_tiers = tr.get("tiers")
        if tr_tiers and wi_tier not in tr_tiers:
            continue
        if target_state is not None and tr.get("to") != target_state:
            continue
        candidates.append(tr)

    side = states_cfg.get("side", {})
    for tr in side.get("transitions", []):
        if tr.get("from") not in (current_state, "*"):
            continue
        if target_state is not None and tr.get("to") != target_state:
            continue
        # 避免已经在同状态时重复匹配通配符
        if tr.get("from") == "*" and tr.get("to") == current_state:
            continue
        candidates.append(tr)

    return candidates


def _apply_effects(
    ctx: AppContext,
    status_data: dict[str, Any],
    effects: list[str],
    from_state: str,
    to_state: str,
    now: str,
) -> None:
    for eff in effects:
        if eff.startswith("holder="):
            status_data["holder"] = eff.split("=", 1)[1]
        elif eff.startswith("inc:"):
            dotted = eff.split(":", 1)[1]
            cur = get_nested(status_data, dotted, 0)
            set_nested(status_data, dotted, int(cur) + 1)
        elif eff == "reset_verifying":
            verifying = status_data.setdefault("verifying", {})
            for art_id, cfg in ctx.contracts.get("artifacts", {}).items():
                vkey = cfg.get("verifying_key")
                if not vkey:
                    continue
                if is_artifact_applicable(art_id, status_data, ctx.contracts):
                    verifying[vkey] = "pending"
                else:
                    verifying[vkey] = "na"
        elif eff == "remember_resume":
            blk = status_data.setdefault("blocked", {})
            if not blk.get("resume_to"):
                blk["resume_to"] = from_state
            if to_state == "blocked":
                blk["since"] = now
        elif eff == "clear_blocked":
            blk = status_data.setdefault("blocked", {})
            blk["reason"] = ""
            blk["unblock_by"] = ""
            blk["since"] = ""
            blk["resume_to"] = ""
        elif eff.startswith("set:"):
            expr = eff.split(":", 1)[1]
            dotted, raw_val = expr.split("=", 1)
            val: Any = raw_val
            if raw_val == "true":
                val = True
            elif raw_val == "false":
                val = False
            elif raw_val.isdigit():
                val = int(raw_val)
            set_nested(status_data, dotted, val)


def append_history_row(body: str, now: str, from_state: str, to_state: str, by: str, reason: str) -> str:
    """向 status.md 正文的 ## 状态历史 表格追加一行。"""
    safe_reason = reason.replace("|", "\\|").replace("\n", " ").strip()
    row = f"| {now} | {from_state} | {to_state} | {by} | {safe_reason} |"
    lines = body.splitlines()
    if "## 状态历史" not in [ln.strip() for ln in lines]:
        if body and not body.endswith("\n"):
            body += "\n"
        return body + "\n## 状态历史\n\n| 时间 | 从 | 到 | 操作者 | 依据 |\n|---|---|---|---|---|\n" + row + "\n"

    # 找到表格最后一行后追加
    sec_idx = next(i for i, ln in enumerate(lines) if ln.strip() == "## 状态历史")
    insert_at = len(lines)
    for i in range(sec_idx + 1, len(lines)):
        if lines[i].startswith("## "):
            insert_at = i
            break
    # 去掉插入点前的空行再追加
    while insert_at > sec_idx + 1 and lines[insert_at - 1].strip() == "":
        insert_at -= 1
    lines.insert(insert_at, row)
    return "\n".join(lines) + "\n"


def cmd_check(ctx: AppContext, args: Any) -> int:
    status_data, _, dir_name, work_dir = ctx.load_work_item_status(args.id)
    wi_type = status_data.get("type", "req")
    wi_tier = status_data.get("tier", "M")
    cur_state = status_data.get("state", "")

    target_filter = "@resume" if args.to == "resume" else args.to
    transitions = _find_matching_transitions(ctx.states, wi_type, wi_tier, cur_state, target_state=target_filter)
    if not transitions:
        msg = f"{status_data.get('id', args.id)} 当前状态 '{cur_state}' 没有匹配的可用迁移"
        ctx.emit(msg, {"work_item": args.id, "state": cur_state, "transitions": []})
        return 1 if args.to else 0

    lines: list[str] = [f"{status_data.get('id', args.id)} ({wi_type}/{wi_tier}) 当前状态: {cur_state}"]
    json_trs: list[dict[str, Any]] = []
    any_target_failed = False

    for tr in transitions:
        to_disp = tr["to"]
        if to_disp == "@resume":
            resume_to = get_nested(status_data, "blocked.resume_to", "")
            to_disp = f"resume -> {resume_to or '(未设置)'}"
        checks = [evaluate_requirement(ctx, work_dir, status_data, r, dir_name=dir_name) for r in tr.get("requires", [])]
        ok = all(c.status != "fail" for c in checks)
        if args.to and not ok:
            any_target_failed = True
        lines.append(f"\n-> {to_disp} [{'可执行' if ok else '未满足'}]")
        if not checks:
            lines.append("  ✓ 无前置检查")
        for c in checks:
            lines.append(c.format_line())
        json_trs.append({
            "from": cur_state,
            "to": tr["to"],
            "ok": ok,
            "checks": [c.to_dict() for c in checks],
        })

    ctx.emit("\n".join(lines), {"work_item": args.id, "state": cur_state, "transitions": json_trs})
    return 1 if any_target_failed else 0


def cmd_transition(ctx: AppContext, args: Any) -> int:
    if args.by not in ("cto", "human"):
        raise UsageError(f"只允许 cto 或 human 执行状态迁移，当前 --by={args.by}")

    status_data, body, dir_name, work_dir = ctx.load_work_item_status(args.id)
    wi_type = status_data.get("type", "req")
    wi_tier = status_data.get("tier", "M")
    cur_state = status_data.get("state", "")

    # 拷贝用于预检查与写入，确保检查失败时不修改原状态
    next_status = copy.deepcopy(status_data)

    if args.to == "blocked":
        if args.blocked_reason:
            set_nested(next_status, "blocked.reason", args.blocked_reason)
        if args.unblock_by:
            set_nested(next_status, "blocked.unblock_by", args.unblock_by)

    match_to = "@resume" if args.to == "resume" else args.to
    transitions = _find_matching_transitions(ctx.states, wi_type, wi_tier, cur_state, target_state=match_to)
    if not transitions:
        msg = f"不允许的迁移: {cur_state} -> {args.to}（类型 {wi_type}，级别 {wi_tier}）"
        ctx.emit(f"✗ {msg}", {"ok": False, "error": msg})
        return 1

    tr = transitions[0]
    actual_to = args.to
    if tr["to"] == "@resume":
        resume_to = str(get_nested(next_status, "blocked.resume_to", "")).strip()
        if not resume_to:
            msg = "blocked.resume_to 为空，无法恢复到原状态"
            ctx.emit(f"✗ {msg}", {"ok": False, "error": msg})
            return 1
        actual_to = resume_to

    checks = [evaluate_requirement(ctx, work_dir, next_status, r, dir_name=dir_name) for r in tr.get("requires", [])]
    ok = all(c.status != "fail" for c in checks)

    lines: list[str] = [f"{next_status.get('id', args.id)}: {cur_state} -> {actual_to}"]
    for c in checks:
        lines.append(c.format_line())

    if not ok:
        lines.append("✗ 前置检查未通过，未写入 status.md")
        ctx.emit("\n".join(lines), {"ok": False, "from": cur_state, "to": actual_to, "checks": [c.to_dict() for c in checks]})
        return 1

    now = now_iso()
    _apply_effects(ctx, next_status, tr.get("effects", []), cur_state, actual_to, now)
    next_status["state"] = actual_to
    next_status["updated"] = now

    warnings: list[str] = []
    tokens_used = int(get_nested(next_status, "budget.tokens_used", 0) or 0)
    tokens_limit = int(get_nested(next_status, "budget.tokens_limit", 0) or 0)
    if tokens_limit > 0 and tokens_used > tokens_limit:
        warnings.append(f"预算告警: tokens_used ({tokens_used}) 超过 tokens_limit ({tokens_limit})，建议升级给人决定")
    rework = int(get_nested(next_status, "rounds.rework", 0) or 0)
    max_rework = int(
        ctx.team.get("budget", {}).get(
            "max_rework_rounds",
            ctx.contracts.get("common", {}).get("max_rework_rounds", 3),
        )
    )
    if rework > max_rework:
        warnings.append(f"返工告警: rounds.rework ({rework}) 超过上限 ({max_rework})，建议升级给人决定")

    if not args.dry_run:
        new_body = append_history_row(body, now, cur_state, actual_to, args.by, args.reason)
        wid = str(next_status.get("id", args.id))
        commit_msg = (
            f"state({wid}): transition {cur_state} -> {actual_to}\n\n"
            f"{args.reason}\n\nWork-Item: {wid}\nRole: {args.by}"
        )
        saved_loc = ctx.state_store.save_status(wid, dir_name, next_status, new_body, commit_msg)
        from .board_index import record_committed_transition
        record_committed_transition(ctx, wid, actual_to, now)
        lines.append(f"✓ 状态已更新为 {actual_to} ({saved_loc})")
    else:
        lines.append(f"✓ [dry-run] 检查通过，可迁移至 {actual_to}")

    for w in warnings:
        lines.append(f"! {w}")

    ctx.emit(
        "\n".join(lines),
        {
            "ok": True,
            "dry_run": bool(args.dry_run),
            "from": cur_state,
            "to": actual_to,
            "holder": next_status.get("holder"),
            "checks": [c.to_dict() for c in checks],
            "warnings": warnings,
        },
    )
    return 0
