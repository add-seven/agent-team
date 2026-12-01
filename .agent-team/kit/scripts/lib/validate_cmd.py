"""制品校验逻辑（validate 命令，同时供 check/transition/guard 复用）。"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .context import (
    AppContext,
    CheckResult,
    VALID_TIERS,
    VALID_TYPES,
    UsageError,
    resolve_input_ref,
)
from .git_utils import file_short_hash
from .toml_io import FrontMatterError, parse_front_matter

_H2_RE = re.compile(r"^##\s+(.+?)\s*$")
_FENCE_RE = re.compile(r"^\s*(`{3,}|~{3,})")
_AC_RE = re.compile(r"\bAC-\d+\b")


def extract_sections(body: str) -> dict[str, str]:
    """提取 Markdown 正文中的二级标题（## 名称）及其内容，忽略代码块内的标题。"""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    in_fence = False

    for line in body.splitlines():
        if _FENCE_RE.match(line):
            in_fence = not in_fence
            if current is not None:
                sections[current].append(line)
            continue
        if not in_fence:
            m = _H2_RE.match(line)
            if m:
                current = m.group(1).strip()
                sections.setdefault(current, [])
                continue
        if current is not None:
            sections[current].append(line)

    return {k: "\n".join(v) for k, v in sections.items()}


def _check_prd_acs(ac_text: str) -> list[str]:
    """检查 PRD 验收标准章节中的 AC-n 与 Given/When/Then（或 假设/当/那么）。"""
    errors: list[str] = []
    matches = list(_AC_RE.finditer(ac_text))
    if not matches:
        return ["验收标准章节中未找到任何 AC-n 条目"]

    for idx, m in enumerate(matches):
        ac_id = m.group(0)
        start = m.start()
        end = matches[idx + 1].start() if idx + 1 < len(matches) else len(ac_text)
        block = ac_text[start:end]
        low = block.lower()
        has_en = ("given" in low) and ("when" in low) and ("then" in low)
        has_zh = ("假设" in block) and ("当" in block) and ("那么" in block)
        if not (has_en or has_zh):
            errors.append(f"{ac_id} 缺少 Given/When/Then（或 假设/当/那么）")
    return errors


def _check_placeholders(body: str, patterns: list[str]) -> list[str]:
    """检查正文中的未解决占位符，跳过 '## 待定问题' 标题行。"""
    hits: list[str] = []
    for lineno, line in enumerate(body.splitlines(), start=1):
        stripped = line.strip()
        if stripped == "## 待定问题":
            continue
        for pat in patterns:
            if pat and pat in line:
                hits.append(f"第 {lineno} 行包含占位符 '{pat}'")
    return hits


def validate_artifact_text(
    ctx: AppContext,
    work_dir: Path | None,
    artifact_id: str,
    rel_label: str,
    text: str,
) -> tuple[list[CheckResult], bool]:
    """校验单个制品文本内容（支持 worktree 文件与状态分支内存文本）。"""
    results: list[CheckResult] = []
    contracts = ctx.contracts
    common = contracts.get("common", {})
    art_cfg = contracts.get("artifacts", {}).get(artifact_id)

    if not art_cfg:
        results.append(CheckResult("fail", f"{rel_label}: 制品类型", f"契约中未定义制品 '{artifact_id}'"))
        return results, False

    try:
        header, body = parse_front_matter(text)
    except FrontMatterError as exc:
        results.append(CheckResult("fail", f"{rel_label}: TOML 头部", str(exc)))
        return results, False

    header_mode = art_cfg.get("header_mode", "standard")
    valid_roles = ctx.valid_roles()
    valid_statuses = set(common.get("artifact_status", ["draft", "in_review", "approved", "changes_requested"]))
    art_status = str(header.get("status", ""))

    # 1. 头部字段检查
    header_errors: list[str] = []
    if header_mode == "status":
        for req_k in ("id", "type", "title", "slug", "tier", "priority", "state", "holder"):
            if req_k not in header:
                header_errors.append(f"缺少字段 '{req_k}'")
        if header.get("type") not in VALID_TYPES:
            header_errors.append(f"type 非法: {header.get('type')}")
        if header.get("tier") not in VALID_TIERS:
            header_errors.append(f"tier 非法: {header.get('tier')}")
    elif header_mode == "ledger":
        if "work_item" not in header and "id" not in header:
            header_errors.append("缺少字段 'work_item'")
    else:
        for req_k in common.get("header_required", []):
            if req_k not in header:
                header_errors.append(f"缺少必填字段 '{req_k}'")
        if "artifact" in header and header["artifact"] != artifact_id:
            header_errors.append(f"artifact 字段为 '{header['artifact']}'，期望 '{artifact_id}'")
        if "author_role" in header and header["author_role"] not in valid_roles:
            header_errors.append(f"author_role 非法: '{header['author_role']}'")
        if "status" in header and header["status"] not in valid_statuses:
            header_errors.append(f"status 非法: '{header['status']}'")
        if "round" in header:
            rnd = header["round"]
            if isinstance(rnd, bool) or not isinstance(rnd, int) or rnd < 1:
                header_errors.append(f"round 必须为正整数: {rnd!r}")
        if "inputs" in header and not isinstance(header["inputs"], list):
            header_errors.append("inputs 必须为字符串数组")

    if header_errors:
        results.append(CheckResult("fail", f"{rel_label}: 头部字段", "; ".join(header_errors)))
    else:
        results.append(CheckResult("pass", f"{rel_label}: 头部字段"))

    # 2. 必需章节检查
    sections = extract_sections(body)
    req_sections = art_cfg.get("required_sections", [])
    missing_sections = [s for s in req_sections if s not in sections]
    if missing_sections:
        results.append(
            CheckResult("fail", f"{rel_label}: 必需章节", f"缺少章节: {', '.join(missing_sections)}")
        )
    elif req_sections:
        results.append(CheckResult("pass", f"{rel_label}: 必需章节"))

    # 3. 占位符检查（status != draft）
    if header_mode == "standard" and art_status != "draft":
        patterns = common.get("placeholder_patterns", [])
        ph_hits = _check_placeholders(body, patterns)
        if ph_hits:
            results.append(CheckResult("fail", f"{rel_label}: 占位符", "; ".join(ph_hits[:5])))
        else:
            results.append(CheckResult("pass", f"{rel_label}: 占位符"))

    # 4. 发现项检查
    findings = header.get("findings")
    if findings is not None:
        f_errors: list[str] = []
        expected_prefix = art_cfg.get("findings")
        valid_sevs = set(common.get("finding_severity", []))
        valid_f_status = set(common.get("finding_status", []))
        if not isinstance(findings, list):
            f_errors.append("findings 必须为数组表")
        else:
            if not expected_prefix and len(findings) > 0:
                f_errors.append(f"制品 '{artifact_id}' 不支持 findings")
            for idx, item in enumerate(findings, start=1):
                if not isinstance(item, dict):
                    f_errors.append(f"第 {idx} 条 finding 格式错误")
                    continue
                fid = str(item.get("id", ""))
                sev = str(item.get("severity", ""))
                fst = str(item.get("status", ""))
                summary = str(item.get("summary", "")).strip()
                if not fid:
                    f_errors.append(f"第 {idx} 条 finding 缺少 id")
                elif expected_prefix and not re.match(rf"^{re.escape(expected_prefix)}-\d+$", fid):
                    f_errors.append(f"finding id '{fid}' 与前缀 '{expected_prefix}-n' 不匹配")
                if sev not in valid_sevs:
                    f_errors.append(f"finding '{fid or idx}' severity 非法: '{sev}'")
                if fst not in valid_f_status:
                    f_errors.append(f"finding '{fid or idx}' status 非法: '{fst}'")
                if not summary:
                    f_errors.append(f"finding '{fid or idx}' 缺少 summary")
                if fst == "deferred" and not str(item.get("link", "")).strip():
                    f_errors.append(f"finding '{fid or idx}' 状态为 deferred 但缺少 link")
        if f_errors:
            results.append(CheckResult("fail", f"{rel_label}: 发现项", "; ".join(f_errors)))
        else:
            results.append(CheckResult("pass", f"{rel_label}: 发现项"))

    # 5. 证据检查
    evidences = header.get("evidence")
    ev_required = bool(art_cfg.get("evidence_required", False))
    ev_errors: list[str] = []
    if evidences is not None:
        if not isinstance(evidences, list):
            ev_errors.append("evidence 必须为数组表")
        else:
            for idx, ev in enumerate(evidences, start=1):
                if not isinstance(ev, dict):
                    ev_errors.append(f"第 {idx} 条 evidence 格式错误")
                    continue
                cmd = str(ev.get("cmd", "")).strip()
                exit_code = ev.get("exit_code")
                log = str(ev.get("log", "")).strip()
                if not cmd:
                    ev_errors.append(f"第 {idx} 条 evidence 缺少 cmd")
                if isinstance(exit_code, bool) or not isinstance(exit_code, int):
                    ev_errors.append(f"第 {idx} 条 evidence 的 exit_code 必须为整数")
                if not log:
                    ev_errors.append(f"第 {idx} 条 evidence 缺少 log")
                else:
                    log_path = (work_dir / log) if work_dir is not None else (ctx.repo_root / log)
                    if not log_path.is_file() and not (ctx.repo_root / log).is_file():
                        ev_errors.append(f"第 {idx} 条 evidence 的 log 文件不存在: {log}")
    if ev_required and art_status != "draft":
        if not isinstance(evidences, list) or len(evidences) == 0:
            ev_errors.append("该制品要求非 draft 状态下至少提供一条 evidence")
    if ev_errors:
        results.append(CheckResult("fail", f"{rel_label}: 证据", "; ".join(ev_errors)))
    elif evidences or ev_required:
        results.append(CheckResult("pass", f"{rel_label}: 证据"))

    # 6. PRD 验收标准检查
    if artifact_id == "prd" and "验收标准" in sections:
        ac_errors = _check_prd_acs(sections["验收标准"])
        if ac_errors:
            results.append(CheckResult("fail", f"{rel_label}: 验收标准 AC", "; ".join(ac_errors)))
        else:
            results.append(CheckResult("pass", f"{rel_label}: 验收标准 AC"))

    # 7. inputs 过期检测（warning）
    inputs = header.get("inputs")
    if isinstance(inputs, list) and inputs and work_dir is not None:
        stale_msgs: list[str] = []
        for ref_str in inputs:
            if not isinstance(ref_str, str):
                stale_msgs.append(f"非法的 inputs 条目: {ref_str!r}")
                continue
            try:
                ref_name, rec_hash, abs_path = resolve_input_ref(ctx.repo_root, work_dir, ref_str)
            except ValueError as exc:
                stale_msgs.append(str(exc))
                continue
            if not abs_path.exists():
                stale_msgs.append(f"上游文件不存在: {ref_name}")
                continue
            rel_repo = abs_path.resolve().relative_to(ctx.repo_root.resolve()).as_posix()
            cur_hash = file_short_hash(ctx.repo_root, rel_repo)
            if cur_hash and cur_hash != rec_hash:
                stale_msgs.append(f"{ref_name} 已更新（记录 {rec_hash}，当前 {cur_hash}）")
        if stale_msgs:
            results.append(CheckResult("warn", f"{rel_label}: 上游版本过期", "; ".join(stale_msgs)))

    # 8. handoff 专属检查
    if artifact_id == "handoff":
        h_errors: list[str] = []
        verdict = str(header.get("verdict", ""))
        if not str(header.get("target", "")).strip():
            h_errors.append("缺少 target")
        if not str(header.get("target_version", "")).strip():
            h_errors.append("缺少 target_version")
        if verdict not in ("ready", "not_ready"):
            h_errors.append(f"verdict 非法: '{verdict}'（应为 ready 或 not_ready）")
        if verdict == "ready" and isinstance(findings, list):
            closed_set = set(common.get("finding_closed", ["verified", "deferred", "rejected"]))
            open_h = [
                str(f.get("id", "?"))
                for f in findings
                if isinstance(f, dict) and str(f.get("status", "")) not in closed_set
            ]
            if open_h:
                h_errors.append(f"verdict 为 ready 但存在未关闭发现项: {', '.join(open_h)}")
        if h_errors:
            results.append(CheckResult("fail", f"{rel_label}: 接手检查", "; ".join(h_errors)))
        else:
            results.append(CheckResult("pass", f"{rel_label}: 接手检查"))

    # 9. gate 专属检查
    if artifact_id == "gate":
        g_errors: list[str] = []
        gate_id = str(header.get("gate", ""))
        decision = str(header.get("decision", ""))
        gates_cfg = contracts.get("gates", {})
        if gate_id not in gates_cfg:
            g_errors.append(f"gate 非法: '{gate_id}'")
        if decision not in ("pending", "approved", "rejected"):
            g_errors.append(f"decision 非法: '{decision}'")
        approver = str(header.get("approver", "")).strip()
        quote = str(header.get("quote", "")).strip()
        decided_at = str(header.get("decided_at", "")).strip()
        if decision == "approved":
            if not approver:
                g_errors.append("approved 时 approver 不能为空")
            if not quote:
                g_errors.append("approved 时 quote 不能为空")
            if not decided_at:
                g_errors.append("approved 时 decided_at 不能为空")
        if gate_id in gates_cfg:
            channel = gates_cfg[gate_id].get("human_channel", "chat")
            if channel == "platform" and (decision == "approved" or approver):
                if not approver.startswith("platform:"):
                    g_errors.append("platform 闸门的 approver 必须以 'platform:' 开头")
        if g_errors:
            results.append(CheckResult("fail", f"{rel_label}: 闸门检查", "; ".join(g_errors)))
        else:
            results.append(CheckResult("pass", f"{rel_label}: 闸门检查"))

    passed = all(r.status != "fail" for r in results)
    return results, passed


def validate_artifact_file(
    ctx: AppContext,
    work_dir: Path,
    artifact_id: str,
    file_path: Path,
) -> tuple[list[CheckResult], bool]:
    """校验单个制品文件，返回 (检查结果列表, 是否全部通过无错误)。"""
    rel_label = file_path.relative_to(work_dir).as_posix()
    if not file_path.is_file():
        return [CheckResult("fail", f"{rel_label}: 文件存在", "文件不存在")], False
    return validate_artifact_text(ctx, work_dir, artifact_id, rel_label, file_path.read_text(encoding="utf-8"))


def collect_work_item_artifacts(
    work_dir: Path,
    contracts: dict[str, Any],
    only_artifact: str | None = None,
) -> list[tuple[str, Path]]:
    """收集工作项目录中存在的全部制品文件。"""
    items: list[tuple[str, Path]] = []
    artifacts_cfg = contracts.get("artifacts", {})

    for art_id, cfg in artifacts_cfg.items():
        if only_artifact and art_id != only_artifact:
            continue
        file_name = cfg.get("file")
        if file_name:
            p = work_dir / file_name
            if p.is_file():
                items.append((art_id, p))

    if not only_artifact or only_artifact == "handoff":
        handoff_dir = work_dir / "handoff"
        if handoff_dir.is_dir():
            for p in sorted(handoff_dir.glob("*--*.md")):
                if p.is_file():
                    items.append(("handoff", p))

    if not only_artifact or only_artifact == "gate":
        gates_dir = work_dir / "gates"
        if gates_dir.is_dir():
            for p in sorted(gates_dir.glob("*.md")):
                if p.is_file():
                    items.append(("gate", p))

    return items


def validate_work_item_by_id(
    ctx: AppContext,
    work_id: str,
    work_dir: Path | None = None,
    only_artifact: str | None = None,
) -> tuple[list[CheckResult], bool]:
    """校验单个工作项（branch 模式下同时校验状态分支中的 status/ledger/gates 与工作树中的制品）。"""
    all_results: list[CheckResult] = []
    all_ok = True
    validated_state_keys: set[str] = set()

    if ctx.state_mode == "branch":
        item = ctx.state_store.find_item(work_id)
        if item is not None:
            dname = item["dir_name"]
            if not only_artifact or only_artifact == "status":
                raw_st = ctx.state_store.read_raw_file(dname, "status.md")
                if raw_st is not None:
                    res, ok = validate_artifact_text(ctx, work_dir, "status", "status.md", raw_st)
                    all_results.extend(res)
                    all_ok = all_ok and ok
                    validated_state_keys.add("status.md")
            if not only_artifact or only_artifact == "ledger":
                raw_lg = ctx.state_store.load_ledger(work_id, dname)
                if raw_lg is not None:
                    res, ok = validate_artifact_text(ctx, work_dir, "ledger", "ledger.md", raw_lg)
                    all_results.extend(res)
                    all_ok = all_ok and ok
                    validated_state_keys.add("ledger.md")
            if not only_artifact or only_artifact == "gate":
                for gid, _gh, _gb in ctx.state_store.list_gates(work_id, dname):
                    rel_g = f"gates/{gid}.md"
                    raw_g = ctx.state_store.read_raw_file(dname, rel_g)
                    if raw_g is not None:
                        res, ok = validate_artifact_text(ctx, work_dir, "gate", rel_g, raw_g)
                        all_results.extend(res)
                        all_ok = all_ok and ok
                        validated_state_keys.add(rel_g)

    if work_dir is not None and work_dir.is_dir():
        items = collect_work_item_artifacts(work_dir, ctx.contracts, only_artifact=only_artifact)
        for art_id, path in items:
            rel = path.relative_to(work_dir).as_posix()
            if rel in validated_state_keys:
                continue
            res, ok = validate_artifact_file(ctx, work_dir, art_id, path)
            all_results.extend(res)
            all_ok = all_ok and ok

    return all_results, all_ok


def validate_work_item(
    ctx: AppContext,
    work_dir: Path,
    only_artifact: str | None = None,
) -> tuple[list[CheckResult], bool]:
    """校验单个工作项的全部（或指定）制品。"""
    m = re.match(r"^((?:REQ|BUG|DEBT|INC)-\d{4})(?:-|$)", work_dir.name)
    if ctx.state_mode == "branch" and m:
        return validate_work_item_by_id(ctx, m.group(1), work_dir=work_dir, only_artifact=only_artifact)
    items = collect_work_item_artifacts(work_dir, ctx.contracts, only_artifact=only_artifact)
    all_results: list[CheckResult] = []
    all_ok = True
    for art_id, path in items:
        res, ok = validate_artifact_file(ctx, work_dir, art_id, path)
        all_results.extend(res)
        if not ok:
            all_ok = False
    return all_results, all_ok


def cmd_validate(ctx: AppContext, args: Any) -> int:
    targets: list[tuple[str, str, Path | None]] = []  # (work_id, label, work_dir)
    if args.all:
        seen_ids: set[str] = set()
        if ctx.state_mode == "branch":
            for it in ctx.state_store.list_items():
                wid = it["id"]
                seen_ids.add(wid)
                targets.append((wid, it["dir_name"], ctx.find_work_dir_optional(wid)))
        for wdir in ctx.list_work_dirs():
            m = re.match(r"^((?:REQ|BUG|DEBT|INC)-\d{4})(?:-|$)", wdir.name)
            wid = m.group(1) if m else wdir.name
            if wid not in seen_ids:
                seen_ids.add(wid)
                targets.append((wid, wdir.name, wdir))
        if not targets:
            ctx.emit("未找到任何工作项。", {"work_items": [], "ok": True})
            return 0
    elif args.ids:
        for wid in args.ids:
            if ctx.state_mode == "branch":
                it = ctx.state_store.find_item(wid)
                wdir = ctx.find_work_dir_optional(wid)
                if it is None and wdir is None:
                    raise UsageError(f"未找到工作项 {wid}")
                label = it["dir_name"] if it is not None else wdir.name  # type: ignore[union-attr]
                targets.append((wid, label, wdir))
            else:
                wdir = ctx.find_work_dir(wid)
                targets.append((wid, wdir.name, wdir))
    else:
        raise UsageError("请指定工作项 ID 或使用 --all")

    overall_ok = True
    lines: list[str] = []
    json_items: list[dict[str, Any]] = []

    for wid, label, wdir in targets:
        res, ok = validate_work_item_by_id(ctx, wid, work_dir=wdir, only_artifact=args.artifact)
        if not ok:
            overall_ok = False
        lines.append(f"[{label}] {'通过' if ok else '未通过'}")
        for r in res:
            lines.append(r.format_line())
        json_items.append({
            "work_item": label,
            "ok": ok,
            "checks": [r.to_dict() for r in res],
        })

    ctx.emit("\n".join(lines), {"ok": overall_ok, "work_items": json_items})
    return 0 if overall_ok else 1
