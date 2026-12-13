"""看板数据聚合、安全脱敏、细分待办提取与团队健康度量引擎（纯标准库）。"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path
from typing import Any

from .context import (
    AppContext,
    artifact_version_ref,
    get_applicable_consumers,
    get_nested,
    is_artifact_applicable,
    is_gate_applicable,
    now_iso,
    parse_iso,
    resolve_input_ref,
)
from .git_utils import (
    current_branch,
    file_short_hash,
    git_show_file,
    list_dirty_work_files,
    list_local_branches,
    list_tree_files,
)
from .state_cmd import _find_matching_transitions, evaluate_requirement
from .toml_io import FrontMatterError, parse_front_matter
from .validate_cmd import extract_sections, validate_artifact_file

TERMINAL_STATES = {"closed", "cancelled", "rejected"}
TODO_STATES = {"reported", "open", "triaged"}
NON_WIP_STATES = TERMINAL_STATES | TODO_STATES | {"on_hold"}
# 验证类制品的 dev 接手试做仅在被打回返工（changes_requested）或已存在记录时才适用
_REWORK_ONLY_HANDOFF_ARTIFACTS = {"review", "test-report", "security"}
# states.toml 仅要求 artifact_ready（in_review 或 approved）即算就绪完成的制品
_READY_IS_DONE_ARTIFACTS = {"impl-notes"}

_AC_ID_RE = re.compile(r"\b(AC-\d+)\b")
_AC_HEADING_RE = re.compile(r"^#{2,4}\s+(AC-\d+)\s*[：:\-—]?\s*(.*)$")
_ROLE_ORDER = ["cto", "pm", "architect", "ui", "dev", "reviewer", "qa", "security", "devops"]
_PASS_WORDS = ("通过", "pass", "passed", "ok", "✓", "✔", "成功")
_FAIL_WORDS = ("失败", "fail", "failed", "✗", "✘", "不通过", "阻塞")

_PIPELINE_COLUMNS = [
    {"key": "queue", "label": "待分诊 / 待启动", "states": ["reported", "open", "triaged", "needs_info"]},
    {"key": "defining", "label": "需求定义", "states": ["defining"]},
    {"key": "designing", "label": "架构 / UI 设计", "states": ["designing"]},
    {"key": "implementing", "label": "开发 / 修复", "states": ["implementing", "fixing", "mitigated"]},
    {"key": "verifying", "label": "独立验证", "states": ["verifying"]},
    {"key": "merge_gate", "label": "合并闸门", "states": ["merge_gate"]},
    {"key": "releasing", "label": "发布 / 复盘", "states": ["releasing", "postmortem", "released"]},
    {"key": "blocked", "label": "阻塞 / 暂停", "states": ["blocked", "on_hold"], "is_side": True},
]

_STATE_LABELS = {
    "reported": "待分诊",
    "needs_info": "待补信息",
    "open": "待止损",
    "triaged": "已分诊",
    "defining": "需求定义",
    "designing": "设计阶段",
    "implementing": "开发中",
    "fixing": "修复中",
    "mitigated": "已止损",
    "verifying": "验证中",
    "merge_gate": "合并闸门",
    "releasing": "发布中",
    "postmortem": "复盘中",
    "released": "已发布",
    "closed": "已关闭",
    "blocked": "已阻塞",
    "on_hold": "已暂停",
    "rejected": "已驳回",
    "cancelled": "已取消",
}

_RELEASE_STATES = ("releasing", "released")


class _WorkItemSource:
    """统一封装 worktree 目录或 git 分支上的工作项文件读取（可选叠加独立状态分支的 status/gates/ledger）。"""

    def __init__(
        self,
        repo: Path,
        source: str,
        work_prefix: str,
        work_dir: Path | None = None,
        branch_files: list[str] | None = None,
        state_overlay: dict[str, str] | None = None,
    ) -> None:
        self.repo = repo
        self.source = source  # "worktree" or branch name
        self.work_prefix = work_prefix  # e.g. "docs/work/REQ-0001-login"
        self.work_dir = work_dir
        self._branch_files = branch_files or []
        self._state_overlay = state_overlay or {}
        self._cache: dict[str, str | None] = {}

    @property
    def is_worktree(self) -> bool:
        return self.work_dir is not None and self.work_dir.is_dir()

    def list_rel_files(self) -> list[str]:
        found: set[str] = set(self._state_overlay.keys())
        if self.work_dir is not None and self.work_dir.is_dir():
            for p in self.work_dir.rglob("*.md"):
                if p.is_file():
                    found.add(p.relative_to(self.work_dir).as_posix())
        else:
            prefix = f"{self.work_prefix}/"
            for f in self._branch_files:
                if f.startswith(prefix) and f.endswith(".md"):
                    found.add(f[len(prefix):])
        return sorted(found)

    def read_text(self, rel_path: str) -> str | None:
        if rel_path in self._state_overlay:
            return self._state_overlay[rel_path]
        if rel_path in self._cache:
            return self._cache[rel_path]
        if self.work_dir is not None and self.work_dir.is_dir():
            p = self.work_dir / rel_path
            txt = p.read_text(encoding="utf-8") if p.is_file() else None
        elif self.source and self.source != "worktree":
            txt = git_show_file(self.repo, self.source, f"{self.work_prefix}/{rel_path}")
        else:
            txt = None
        self._cache[rel_path] = txt
        return txt

    def exists(self, rel_path: str) -> bool:
        if rel_path in self._state_overlay:
            return True
        if self.work_dir is not None and self.work_dir.is_dir():
            return (self.work_dir / rel_path).is_file()
        full = f"{self.work_prefix}/{rel_path}"
        return full in self._branch_files


def _parse_history_rows(body: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    secs = extract_sections(body)
    hist_text = secs.get("状态历史", "")
    for line in hist_text.splitlines():
        s = line.strip()
        if not s.startswith("|") or s.startswith("|---") or "| 时间 |" in s:
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if len(cells) >= 5:
            rows.append({
                "at": cells[0],
                "dt": parse_iso(cells[0]),
                "from": cells[1],
                "to": cells[2],
                "by": cells[3],
                "reason": cells[4],
            })
    return rows


def _parse_markdown_table(text: str) -> list[list[str]]:
    rows: list[list[str]] = []
    header_seen = False
    for line in text.splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if all(re.fullmatch(r":?-+:?", c or "-") for c in cells):
            header_seen = True
            continue
        if not header_seen:
            # 表头行跳过，等待分隔符后读取数据行
            continue
        if any(c for c in cells):
            rows.append(cells)
    return rows


def _compute_durations(history: list[dict[str, Any]], now_dt: datetime) -> tuple[dict[str, float], float, float]:
    durations: dict[str, float] = {}
    first_dt: datetime | None = None
    end_overall_dt: datetime | None = None

    for idx, row in enumerate(history):
        dt = row["dt"]
        to_st = row["to"]
        if dt is None:
            continue
        if first_dt is None:
            first_dt = dt
        if idx + 1 < len(history) and history[idx + 1]["dt"] is not None:
            end_dt = history[idx + 1]["dt"]
        elif to_st in TERMINAL_STATES:
            end_dt = dt
            end_overall_dt = dt
        else:
            end_dt = now_dt
        mins = max(0.0, (end_dt - dt).total_seconds() / 60.0)
        durations[to_st] = durations.get(to_st, 0.0) + mins

    if first_dt is not None:
        final_dt = end_overall_dt if end_overall_dt is not None else now_dt
        lead_mins = max(0.0, (final_dt - first_dt).total_seconds() / 60.0)
    else:
        lead_mins = 0.0

    blocked_mins = durations.get("blocked", 0.0)
    return ({k: round(v, 1) for k, v in durations.items()}, round(lead_mins, 1), round(blocked_mins, 1))


def _lifecycle_sequence(wi_type: str, wi_tier: str) -> list[str]:
    if wi_type in ("req", "debt"):
        if wi_tier == "S":
            return ["triaged", "implementing", "verifying", "merge_gate", "closed"]
        return ["triaged", "defining", "designing", "implementing", "verifying", "merge_gate", "closed"]
    if wi_type == "bug":
        return ["reported", "triaged", "fixing", "verifying", "closed"]
    if wi_type == "inc":
        return ["open", "mitigated", "postmortem", "closed"]
    return ["triaged", "closed"]


def _build_lifecycle_steps(
    wi_type: str,
    wi_tier: str,
    cur_state: str,
    resume_to: str,
    history: list[dict[str, Any]],
    durations: dict[str, float],
) -> list[dict[str, Any]]:
    seq = _lifecycle_sequence(wi_type, wi_tier)
    visited = {r["to"] for r in history}
    if wi_type in ("req", "debt"):
        release_steps = [step for step in _RELEASE_STATES if step in visited or step in (cur_state, resume_to)]
        seq[-1:-1] = release_steps
    paused = cur_state in ("blocked", "on_hold")
    anchor = cur_state
    if paused:
        if resume_to and resume_to in seq:
            anchor = resume_to
        else:
            for r in reversed(history):
                if r["to"] in seq:
                    anchor = r["to"]
                    break

    anchor_idx = seq.index(anchor) if anchor in seq else -1
    steps: list[dict[str, Any]] = []
    for idx, st in enumerate(seq):
        if cur_state in ("cancelled", "rejected"):
            status = "done" if st in visited else "todo"
        elif cur_state == "closed":
            status = "done"
        elif anchor_idx >= 0:
            if idx < anchor_idx:
                status = "done"
            elif idx == anchor_idx:
                status = "paused" if paused else "active"
            else:
                status = "todo"
        else:
            status = "done" if st in visited else "todo"
        steps.append({
            "state": st,
            "label": _STATE_LABELS.get(st, st),
            "status": status,
            "duration_minutes": durations.get(st, 0.0),
        })

    if cur_state in ("cancelled", "rejected"):
        steps.append({
            "state": cur_state,
            "label": _STATE_LABELS.get(cur_state, cur_state),
            "status": "done",
            "duration_minutes": 0.0,
        })
    return steps


def _classify_bucket(state: str) -> str:
    if state in TERMINAL_STATES:
        return "done"
    if state in TODO_STATES:
        return "todo"
    return "in_progress"


def _extract_ac_and_tasks(
    src: _WorkItemSource,
    mask_sensitive: bool,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if mask_sensitive:
        return [], []

    ac_map: dict[str, dict[str, Any]] = {}

    # 1. PRD 中的 AC-n
    prd_raw = src.read_text("prd.md")
    if prd_raw:
        try:
            _, prd_body = parse_front_matter(prd_raw)
        except FrontMatterError:
            prd_body = prd_raw
        ac_sec = extract_sections(prd_body).get("验收标准", "")
        for line in ac_sec.splitlines():
            m_head = _AC_HEADING_RE.match(line.strip())
            if m_head:
                aid, title = m_head.group(1), m_head.group(2).strip()
                ac_map.setdefault(aid, {"id": aid, "title": title or aid, "implemented": False, "test_status": "none", "status": "todo"})
                if title:
                    ac_map[aid]["title"] = title
        for m in _AC_ID_RE.finditer(ac_sec):
            aid = m.group(1)
            ac_map.setdefault(aid, {"id": aid, "title": aid, "implemented": False, "test_status": "none", "status": "todo"})

    # 2. design.md 中的任务拆分
    design_tasks: list[dict[str, Any]] = []
    des_raw = src.read_text("design.md")
    if des_raw:
        try:
            _, des_body = parse_front_matter(des_raw)
        except FrontMatterError:
            des_body = des_raw
        task_sec = extract_sections(des_body).get("任务拆分", "")
        for row in _parse_markdown_table(task_sec):
            tid = row[0] if len(row) > 0 else ""
            desc = row[1] if len(row) > 1 else ""
            files = row[2] if len(row) > 2 else ""
            ac_ref = row[3] if len(row) > 3 else ""
            dep = row[4] if len(row) > 4 else ""
            if tid and not tid.startswith("<!--"):
                design_tasks.append({
                    "id": tid,
                    "description": desc,
                    "files": files,
                    "ac_refs": _AC_ID_RE.findall(ac_ref),
                    "depends_on": dep,
                    "status": "todo",
                })

    # 3. impl-notes.md 中的 AC 实现映射
    impl_status = ""
    impl_raw = src.read_text("impl-notes.md")
    if impl_raw:
        try:
            ih, impl_body = parse_front_matter(impl_raw)
            impl_status = str(ih.get("status", ""))
        except FrontMatterError:
            impl_body = impl_raw
        map_sec = extract_sections(impl_body).get("AC 实现映射", "")
        for row in _parse_markdown_table(map_sec):
            row_txt = " ".join(row)
            for aid in _AC_ID_RE.findall(row_txt):
                rec = ac_map.setdefault(aid, {"id": aid, "title": aid, "implemented": False, "test_status": "none", "status": "todo"})
                if len(row) >= 2 and row[1].strip():
                    rec["implemented"] = True
                    rec["impl_location"] = row[1].strip()

    # 4. test-report.md 中的 AC 追溯矩阵
    tr_raw = src.read_text("test-report.md")
    if tr_raw:
        try:
            _, tr_body = parse_front_matter(tr_raw)
        except FrontMatterError:
            tr_body = tr_raw
        mat_sec = extract_sections(tr_body).get("AC 追溯矩阵", "")
        for row in _parse_markdown_table(mat_sec):
            if not row:
                continue
            aids = _AC_ID_RE.findall(row[0])
            res_col = (row[2] if len(row) > 2 else "").lower()
            is_fail = any(w in res_col for w in _FAIL_WORDS)
            is_pass = (not is_fail) and any(w in res_col for w in _PASS_WORDS)
            for aid in aids:
                rec = ac_map.setdefault(aid, {"id": aid, "title": aid, "implemented": False, "test_status": "none", "status": "todo"})
                if is_fail:
                    rec["test_status"] = "failed"
                elif is_pass and rec["test_status"] != "failed":
                    rec["test_status"] = "passed"

    # 综合推导 AC 状态
    ac_list: list[dict[str, Any]] = []
    for aid in sorted(ac_map.keys(), key=lambda x: int(x.split("-")[1])):
        rec = ac_map[aid]
        if rec["test_status"] == "passed":
            rec["status"] = "done"
        elif rec["implemented"] or rec["test_status"] == "failed":
            rec["status"] = "in_progress"
        else:
            rec["status"] = "todo"
        ac_list.append(rec)

    # 推导 design 任务状态
    for task in design_tasks:
        refs = task["ac_refs"]
        if refs and all(aid in ac_map for aid in refs):
            statuses = [ac_map[aid]["status"] for aid in refs]
            if all(s == "done" for s in statuses):
                task["status"] = "done"
            elif any(s in ("done", "in_progress") for s in statuses):
                task["status"] = "in_progress"
        elif impl_status in ("approved", "in_review"):
            task["status"] = "done" if impl_status == "approved" else "in_progress"

    return ac_list, design_tasks


def _canonical_state_record(ctx: AppContext, dir_name: str, overlay: dict[str, str],
                            local_branches: set[str], artifact_files) -> dict[str, Any] | None:
    raw_st = overlay.get("status.md")
    if raw_st is None:
        return None
    try:
        sdata, body = parse_front_matter(raw_st)
    except FrontMatterError:
        return None
    wid = str(sdata.get("id", "")).strip()
    if not wid:
        return None
    wdir = ctx.find_work_dir_optional(wid)
    art_source = "worktree" if wdir is not None else ""
    bfiles = []
    if wdir is None:
        wi_br = str(sdata.get("branch", "")).strip()
        base_branch = str(ctx.team.get("git", {}).get("base_branch", "main")).strip()
        if wi_br and wi_br in local_branches:
            art_source = wi_br
        elif base_branch and base_branch in local_branches:
            art_source = base_branch
        if art_source:
            bfiles = artifact_files(art_source)
    src = _WorkItemSource(ctx.repo_root, art_source, f"docs/work/{dir_name}", work_dir=wdir,
                          branch_files=bfiles, state_overlay=overlay)
    return {"id": wid, "dir_name": dir_name, "data": sdata, "body": body, "source_obj": src,
            "source": ctx.state_branch, "updated": str(sdata.get("updated", "")).strip(),
            "in_worktree": wdir is not None, "can_mutate": True, "worktree_behind": False,
            "unmigrated": False}


def _target_branch_source(ctx: AppContext, work_id: str) -> dict[str, Any] | None:
    if ctx.state_mode != "branch":
        return None
    found = ctx.state_store.read_work_item_files(work_id)
    if found is None:
        return None
    directory, overlay = found
    # Do not read worktree artifacts or other refs for a malformed directory-to-ID match.
    try:
        status, _ = parse_front_matter(overlay.get("status.md", ""))
    except FrontMatterError:
        return None
    if status.get("id") != work_id:
        return None
    return _canonical_state_record(
        ctx, directory, overlay, set(list_local_branches(ctx.repo_root)),
        lambda branch: list_tree_files(ctx.repo_root, branch, f"docs/work/{directory}"),
    )


def _collect_latest_sources(ctx: AppContext) -> list[dict[str, Any]]:
    """收集工作项权威状态：
    - branch 模式：从独立状态分支单次批量读取全部 status/gates/ledger（零分支漂移），业务制品按工作树 -> 工作分支 -> base_branch 回退读取；
    - worktree 模式：扫描工作区与全部本地分支（含 develop/main/wi/*/hotfix/*/codex/*），同 ID 取 updated 最新，并标记工作树是否滞后。
    """
    if ctx.state_mode == "branch":
        all_state_files = ctx.state_store.read_all_files()
        by_dir: dict[str, dict[str, str]] = {}
        for path, txt in all_state_files.items():
            if not path.startswith("work/"):
                continue
            parts = path.split("/", 2)
            if len(parts) == 3:
                by_dir.setdefault(parts[1], {})[parts[2]] = txt

        local_branches = set(list_local_branches(ctx.repo_root))
        branch_files_cache: dict[str, list[str]] = {}

        def _get_branch_files(br: str) -> list[str]:
            if br not in branch_files_cache:
                branch_files_cache[br] = list_tree_files(ctx.repo_root, br, "docs/work")
            return branch_files_cache[br]

        out: list[dict[str, Any]] = []
        seen_state_ids: set[str] = set()
        for dir_name in sorted(by_dir):
            item = _canonical_state_record(ctx, dir_name, by_dir[dir_name], local_branches, _get_branch_files)
            if item is not None:
                seen_state_ids.add(item["id"])
                out.append(item)

        # 兜底发现：若工作区或其他本地分支存在尚未迁入 agent-team/state 的新工作项，避免静默遗漏
        fallback_best: dict[str, dict[str, Any]] = {}

        def _consider_unmigrated(sdata: dict[str, Any], body: str, src: _WorkItemSource, dname: str) -> None:
            wid = str(sdata.get("id", "")).strip()
            if not wid or wid in seen_state_ids:
                return
            upd = str(sdata.get("updated", "")).strip()
            prev = fallback_best.get(wid)
            if prev is None or upd > prev["updated"] or (upd == prev["updated"] and src.source == "worktree"):
                fallback_best[wid] = {
                    "id": wid,
                    "dir_name": dname,
                    "data": sdata,
                    "body": body,
                    "source_obj": src,
                    "source": src.source,
                    "updated": upd,
                    "in_worktree": src.source == "worktree",
                    "can_mutate": False,
                    "worktree_behind": False,
                    "unmigrated": True,
                }

        work_root = ctx.work_root()
        if work_root.is_dir():
            for wdir in sorted(work_root.iterdir()):
                if not wdir.is_dir() or not (wdir / "status.md").is_file():
                    continue
                try:
                    sdata, body = ctx.load_status(wdir)
                except Exception:
                    continue
                rel_prefix = wdir.relative_to(ctx.repo_root).as_posix()
                _consider_unmigrated(sdata, body, _WorkItemSource(ctx.repo_root, "worktree", rel_prefix, work_dir=wdir), wdir.name)

        for branch in sorted(local_branches):
            if branch == ctx.state_branch:
                continue
            files = _get_branch_files(branch)
            for sf in files:
                if not sf.endswith("/status.md"):
                    continue
                raw = git_show_file(ctx.repo_root, branch, sf)
                if not raw:
                    continue
                try:
                    sdata, body = parse_front_matter(raw)
                except FrontMatterError:
                    continue
                wprefix = sf.rsplit("/status.md", 1)[0]
                dname = wprefix.split("/")[-1]
                _consider_unmigrated(sdata, body, _WorkItemSource(ctx.repo_root, branch, wprefix, branch_files=files), dname)

        out.extend(fallback_best.values())
        return sorted(out, key=lambda x: x["id"])

    # worktree 兼容模式：扫描工作区与全部本地分支（跳过状态分支自身）
    best: dict[str, dict[str, Any]] = {}
    worktree_ids: dict[str, tuple[str, Path]] = {}

    def _consider(status_data: dict[str, Any], body: str, src: _WorkItemSource, dir_name: str) -> None:
        wid = str(status_data.get("id", "")).strip()
        if not wid:
            return
        upd = str(status_data.get("updated", "")).strip()
        rec = {
            "id": wid,
            "dir_name": dir_name,
            "data": status_data,
            "body": body,
            "source_obj": src,
            "source": src.source,
            "updated": upd,
        }
        prev = best.get(wid)
        if prev is None or upd > prev["updated"] or (upd == prev["updated"] and src.source == "worktree"):
            best[wid] = rec

    # 1. 当前工作区
    work_root = ctx.work_root()
    if work_root.is_dir():
        for wdir in sorted(work_root.iterdir()):
            if not wdir.is_dir() or not (wdir / "status.md").is_file():
                continue
            try:
                sdata, body = ctx.load_status(wdir)
            except Exception:
                continue
            wid = str(sdata.get("id", "")).strip()
            rel_prefix = wdir.relative_to(ctx.repo_root).as_posix()
            src = _WorkItemSource(ctx.repo_root, "worktree", rel_prefix, work_dir=wdir)
            if wid:
                worktree_ids[wid] = (str(sdata.get("updated", "")).strip(), wdir)
            _consider(sdata, body, src, wdir.name)

    # 2. 全部本地分支（不再遗漏 develop / main / codex/* 等分支）
    for branch in list_local_branches(ctx.repo_root):
        if branch == ctx.state_branch:
            continue
        files = list_tree_files(ctx.repo_root, branch, "docs/work")
        status_files = [f for f in files if f.endswith("/status.md")]
        for sf in status_files:
            raw = git_show_file(ctx.repo_root, branch, sf)
            if not raw:
                continue
            try:
                sdata, body = parse_front_matter(raw)
            except FrontMatterError:
                continue
            wprefix = sf.rsplit("/status.md", 1)[0]
            dname = wprefix.split("/")[-1]
            src = _WorkItemSource(ctx.repo_root, branch, wprefix, branch_files=files)
            _consider(sdata, body, src, dname)

    out_legacy: list[dict[str, Any]] = []
    for wid in sorted(best.keys()):
        rec = best[wid]
        wt_info = worktree_ids.get(wid)
        rec["in_worktree"] = wt_info is not None
        rec["can_mutate"] = rec["source"] == "worktree"
        rec["worktree_behind"] = (wt_info is not None) and (rec["source"] != "worktree")
        out_legacy.append(rec)
    return out_legacy


def _evaluate_item_checks(
    ctx: AppContext,
    work_dir: Path | None,
    status_data: dict[str, Any],
    dir_name: str = "",
) -> list[dict[str, Any]]:
    wi_type = str(status_data.get("type", "req"))
    wi_tier = str(status_data.get("tier", "M"))
    cur_state = str(status_data.get("state", ""))
    transitions = _find_matching_transitions(ctx.states, wi_type, wi_tier, cur_state)
    result: list[dict[str, Any]] = []
    for tr in transitions:
        raw_to = tr["to"]
        to_disp = raw_to
        if raw_to == "@resume":
            resume_to = str(get_nested(status_data, "blocked.resume_to", "")).strip()
            to_disp = f"resume -> {resume_to or '(未设置)'}"
        checks = [evaluate_requirement(ctx, work_dir, status_data, r, dir_name=dir_name) for r in tr.get("requires", [])]
        ok = all(c.status != "fail" for c in checks)
        result.append({
            "from": cur_state,
            "to": "resume" if raw_to == "@resume" else raw_to,
            "to_display": to_disp,
            "ok": ok,
            "checks": [c.to_dict() for c in checks],
        })
    return result


def _build_rich_item(
    ctx: AppContext,
    rec: dict[str, Any],
    now_dt: datetime,
    include_checks: bool,
) -> dict[str, Any]:
    d = rec["data"]
    body = rec["body"]
    src: _WorkItemSource = rec["source_obj"]
    contracts = ctx.contracts
    team = ctx.team
    common = contracts.get("common", {})
    tracking = team.get("tracking", {})
    board_cfg = team.get("board", {})
    budget_cfg = team.get("budget", {})

    stale_h = float(tracking.get("stale_hours", 72))
    blocked_esc_h = float(tracking.get("blocked_escalate_hours", 24))
    max_rework = int(budget_cfg.get("max_rework_rounds", common.get("max_rework_rounds", 3)))
    max_handoff = int(budget_cfg.get("max_handoff_rounds", common.get("max_handoff_rounds", 2)))
    hide_sec = bool(board_cfg.get("hide_security_details", True))
    closed_finding_set = set(common.get("finding_closed", ["verified", "deferred", "rejected"]))

    wid = rec["id"]
    wi_type = str(d.get("type", "req"))
    wi_tier = str(d.get("tier", "M"))
    priority = str(d.get("priority", "P1"))
    state = str(d.get("state", ""))
    release_active = state in _RELEASE_STATES or (
        state in ("blocked", "on_hold") and get_nested(d, "blocked.resume_to", "") in _RELEASE_STATES
    )
    holder = str(d.get("holder", ""))
    sensitive = bool(d.get("sensitive", False))
    has_ui = bool(d.get("has_ui", False))
    severity = str(d.get("severity", ""))
    escaped_from = str(d.get("escaped_from", ""))

    mask_sensitive = hide_sec and wi_type == "bug" and sensitive
    raw_title = str(d.get("title", ""))
    title = f"安全问题（{severity or '未定级'}）" if mask_sensitive else raw_title

    upd_str = str(d.get("updated", ""))
    upd_dt = parse_iso(upd_str)
    age_hours = round(max(0.0, (now_dt - upd_dt).total_seconds() / 3600.0), 1) if upd_dt else 0.0
    is_stale = (state not in TERMINAL_STATES) and (age_hours > stale_h)

    history = _parse_history_rows(body)
    durations, lead_mins, blocked_mins = _compute_durations(history, now_dt)

    blocked_raw = d.get("blocked", {}) if isinstance(d.get("blocked"), dict) else {}
    blk_since = str(blocked_raw.get("since", ""))
    blk_since_dt = parse_iso(blk_since) or upd_dt
    blocked_hours = round(max(0.0, (now_dt - blk_since_dt).total_seconds() / 3600.0), 1) if (state == "blocked" and blk_since_dt) else 0.0
    blocked_escalated = (state == "blocked") and (blocked_hours >= blocked_esc_h)
    blocked_info = {
        "reason": "（已脱敏，请在私有仓库查看）" if (mask_sensitive and blocked_raw.get("reason")) else str(blocked_raw.get("reason", "")),
        "unblock_by": str(blocked_raw.get("unblock_by", "")),
        "since": blk_since,
        "resume_to": str(blocked_raw.get("resume_to", "")),
        "hours": blocked_hours,
        "escalated": blocked_escalated,
    }

    rounds_raw = d.get("rounds", {}) if isinstance(d.get("rounds"), dict) else {}
    rounds = {
        "rework": int(rounds_raw.get("rework", 0) or 0),
        "handoff": int(rounds_raw.get("handoff", 0) or 0),
        "reopen": int(rounds_raw.get("reopen", 0) or 0),
    }

    budget_raw = d.get("budget", {}) if isinstance(d.get("budget"), dict) else {}
    tokens_used = int(budget_raw.get("tokens_used", 0) or 0)
    tokens_limit = int(budget_raw.get("tokens_limit", budget_cfg.get("max_tokens_per_item", 2000000)) or 2000000)
    token_pct = round((tokens_used / tokens_limit) * 100.0, 1) if tokens_limit > 0 else 0.0
    budget_warning = tokens_limit > 0 and tokens_used >= tokens_limit * 0.8
    budget_exceeded = tokens_limit > 0 and tokens_used > tokens_limit
    rework_warning = rounds["rework"] >= max(1, max_rework - 1) and rounds["rework"] > 0
    rework_exceeded = rounds["rework"] >= max_rework
    handoff_exceeded = rounds["handoff"] >= max_handoff

    verifying_raw = d.get("verifying", {}) if isinstance(d.get("verifying"), dict) else {}
    verifying = {
        "review": str(verifying_raw.get("review", "pending")),
        "qa": str(verifying_raw.get("qa", "pending")),
        "security": str(verifying_raw.get("security", "na")),
    }

    links_raw = d.get("links", {}) if isinstance(d.get("links"), dict) else {}
    links = {
        "bugs": list(links_raw.get("bugs", [])) if isinstance(links_raw.get("bugs"), list) else [],
        "debts": list(links_raw.get("debts", [])) if isinstance(links_raw.get("debts"), list) else [],
        "adrs": list(links_raw.get("adrs", [])) if isinstance(links_raw.get("adrs"), list) else [],
        "parent": str(links_raw.get("parent", "")),
    }

    # 1. 适用制品、过期检测、自测证据、发现项
    artifacts_out: list[dict[str, Any]] = []
    findings_out: list[dict[str, Any]] = []
    has_stale_artifacts = False

    def _collect_findings_from_header(rel_file: str, header: dict[str, Any]) -> None:
        flist = header.get("findings")
        if not isinstance(flist, list):
            return
        for f in flist:
            if not isinstance(f, dict):
                continue
            fst = str(f.get("status", "open"))
            fsev = str(f.get("severity", "minor"))
            is_closed = fst in closed_finding_set
            findings_out.append({
                "id": str(f.get("id", "")),
                "artifact": rel_file,
                "severity": fsev,
                "status": fst,
                "is_closed": is_closed,
                "bucket": "done" if is_closed else ("in_progress" if fst == "fixed" else "todo"),
                "location": "（已脱敏）" if mask_sensitive else str(f.get("location", "")),
                "summary": "（敏感安全发现项已脱敏，请在私有仓库查看）" if mask_sensitive else str(f.get("summary", "")),
                "link": str(f.get("link", "")),
            })

    for aid, acfg in contracts.get("artifacts", {}).items():
        if aid in ("status", "ledger", "handoff", "gate", "adr"):
            continue
        if not is_artifact_applicable(aid, d, contracts):
            continue
        fname = acfg.get("file")
        if not fname:
            continue
        exists = src.exists(fname)
        if aid == "release" and not exists and not release_active:
            continue
        art_status = "missing"
        art_round = 0
        art_inputs: list[str] = []
        stale_inputs: list[str] = []
        evidence_list: list[dict[str, Any]] = []

        if exists:
            raw_txt = src.read_text(fname) or ""
            try:
                ah, _ = parse_front_matter(raw_txt)
                art_status = str(ah.get("status", "draft"))
                art_round = int(ah.get("round", 1) or 1)
                art_inputs = list(ah.get("inputs", [])) if isinstance(ah.get("inputs"), list) else []
                _collect_findings_from_header(fname, ah)

                evs = ah.get("evidence", [])
                if isinstance(evs, list):
                    for ev in evs:
                        if isinstance(ev, dict):
                            evidence_list.append({
                                "cmd": str(ev.get("cmd", "")),
                                "exit_code": ev.get("exit_code"),
                                "log": str(ev.get("log", "")),
                            })

                if src.is_worktree and src.work_dir is not None and art_inputs:
                    for ref_str in art_inputs:
                        try:
                            ref_name, rec_hash, abs_path = resolve_input_ref(ctx.repo_root, src.work_dir, ref_str)
                            if abs_path.exists():
                                rel_repo = abs_path.resolve().relative_to(ctx.repo_root.resolve()).as_posix()
                                cur_hash = file_short_hash(ctx.repo_root, rel_repo)
                                if cur_hash and cur_hash != rec_hash:
                                    stale_inputs.append(f"{ref_name} ({rec_hash} -> {cur_hash})")
                        except Exception:
                            pass
            except FrontMatterError:
                art_status = "parse_error"

        if stale_inputs:
            has_stale_artifacts = True

        is_art_done = (
            art_status in ("in_review", "approved")
            if aid in _READY_IS_DONE_ARTIFACTS
            else art_status == "approved"
        )
        exec_bucket = "done" if is_art_done else ("todo" if not exists else "in_progress")
        artifacts_out.append({
            "id": aid,
            "file": fname,
            "producer": str(acfg.get("producer", "")),
            "exists": exists,
            "status": art_status,
            "round": art_round,
            "inputs": art_inputs,
            "stale_inputs": stale_inputs,
            "evidence": evidence_list,
            "bucket": exec_bucket,
        })

    # 2. 接手验收（handoff）
    art_status_map = {a["id"]: a["status"] for a in artifacts_out}
    handoffs_out: list[dict[str, Any]] = []
    seen_handoff_files: set[str] = set()
    for aid, acfg in contracts.get("artifacts", {}).items():
        if not acfg.get("consumers") or not is_artifact_applicable(aid, d, contracts):
            continue
        is_rework_only = aid in _REWORK_ONLY_HANDOFF_ARTIFACTS
        parent_art_st = art_status_map.get(aid, "missing")
        art_file = acfg.get("file", "")
        cur_ver: str | None = None
        if src.is_worktree and src.work_dir is not None and art_file and (src.work_dir / art_file).is_file():
            cur_ver = artifact_version_ref(ctx.repo_root, src.work_dir, src.work_dir / art_file)

        for consumer in get_applicable_consumers(aid, d, contracts, team):
            role = consumer["role"]
            rel_h = f"handoff/{aid}--{role}.md"
            exists = src.exists(rel_h)
            # review/test-report/security 的 dev 接手仅在打回返工或已有文件时适用
            if is_rework_only and not exists and parent_art_st != "changes_requested":
                continue
            seen_handoff_files.add(rel_h)
            verdict = "missing"
            target_ver = ""
            is_current = True
            open_h = 0
            if exists:
                htxt = src.read_text(rel_h) or ""
                try:
                    hh, _ = parse_front_matter(htxt)
                    verdict = str(hh.get("verdict", "not_ready"))
                    target_ver = str(hh.get("target_version", ""))
                    if cur_ver and target_ver and target_ver != cur_ver:
                        is_current = False
                    _collect_findings_from_header(rel_h, hh)
                    hfind = hh.get("findings", [])
                    if isinstance(hfind, list):
                        open_h = sum(1 for f in hfind if isinstance(f, dict) and str(f.get("status", "")) not in closed_finding_set)
                except FrontMatterError:
                    verdict = "parse_error"

            if not exists:
                h_bucket = "todo"
            elif verdict == "ready" and is_current and open_h == 0:
                h_bucket = "done"
            else:
                h_bucket = "in_progress"

            handoffs_out.append({
                "artifact": aid,
                "role": role,
                "file": rel_h,
                "exists": exists,
                "verdict": verdict,
                "target_version": target_ver,
                "is_current": is_current,
                "open_findings": open_h,
                "bucket": h_bucket,
            })

    # 扫描额外可能存在的 handoff 文件的发现项
    for rel_f in src.list_rel_files():
        if rel_f.startswith("handoff/") and rel_f not in seen_handoff_files:
            htxt = src.read_text(rel_f) or ""
            try:
                hh, _ = parse_front_matter(htxt)
                _collect_findings_from_header(rel_f, hh)
            except FrontMatterError:
                pass

    # 3. 闸门（gates）
    gates_out: list[dict[str, Any]] = []
    pending_gates: list[str] = []
    gate_ids_ordered: list[str] = []
    for gid in contracts.get("gates", {}).keys():
        if gid == "prod" and not release_active:
            continue  # 已有生产审批记录仍由下方文件列表收集。
        if is_gate_applicable(gid, d, contracts, team):
            gate_ids_ordered.append(gid)
    for rel_f in src.list_rel_files():
        if rel_f.startswith("gates/") and rel_f.endswith(".md"):
            gid = Path(rel_f).stem
            if gid not in gate_ids_ordered:
                gate_ids_ordered.append(gid)

    for gid in gate_ids_ordered:
        gcfg = contracts.get("gates", {}).get(gid, {})
        rel_g = f"gates/{gid}.md"
        exists = src.exists(rel_g)
        decision = "not_requested"
        g_round = 0
        approver = ""
        quote = ""
        decided_at = ""
        g_arts: list[str] = []
        sections_clean: dict[str, str] = {}

        if exists:
            gtxt = src.read_text(rel_g) or ""
            try:
                gh, gbody = parse_front_matter(gtxt)
                decision = str(gh.get("decision", "pending"))
                g_round = int(gh.get("round", 1) or 1)
                approver = str(gh.get("approver", ""))
                quote = "（已脱敏）" if (mask_sensitive and gh.get("quote")) else str(gh.get("quote", ""))
                decided_at = str(gh.get("decided_at", ""))
                g_arts = list(gh.get("artifacts", [])) if isinstance(gh.get("artifacts"), list) else []
                secs = extract_sections(gbody)
                for sk in ("结论摘要", "关键决策", "风险", "证据"):
                    raw_val = secs.get(sk, "").strip()
                    # 去掉纯 HTML 注释模板
                    cleaned = re.sub(r"<!--.*?-->", "", raw_val, flags=re.DOTALL).strip()
                    if cleaned:
                        sections_clean[sk] = "（敏感安全工作项细节已脱敏，请在私有仓库查看）" if mask_sensitive else cleaned
            except FrontMatterError:
                decision = "parse_error"

        if decision == "pending":
            pending_gates.append(gid)

        g_bucket = "done" if decision == "approved" else ("todo" if not exists else "in_progress")
        gates_out.append({
            "gate": gid,
            "name": str(gcfg.get("name", gid)),
            "human_channel": str(gcfg.get("human_channel", "chat")),
            "exists": exists,
            "decision": decision,
            "round": g_round,
            "approver": approver,
            "quote": quote,
            "decided_at": decided_at,
            "artifacts": g_arts,
            "sections": sections_clean,
            "bucket": g_bucket,
        })

    # 4. 发现项统计
    open_blocker = sum(1 for f in findings_out if not f["is_closed"] and f["severity"] == "blocker")
    open_major = sum(1 for f in findings_out if not f["is_closed"] and f["severity"] == "major")
    open_minor = sum(1 for f in findings_out if not f["is_closed"] and f["severity"] == "minor")
    open_question = sum(1 for f in findings_out if not f["is_closed"] and f["severity"] == "question")
    unlinked_deferred = sum(1 for f in findings_out if f["status"] == "deferred" and not f["link"].strip())
    findings_summary = {
        "total": len(findings_out),
        "open_total": open_blocker + open_major + open_minor + open_question,
        "open_blocker": open_blocker,
        "open_major": open_major,
        "open_minor": open_minor,
        "open_question": open_question,
        "unlinked_deferred": unlinked_deferred,
    }

    # 5. AC 与任务拆分提取
    ac_tasks, design_tasks = _extract_ac_and_tasks(src, mask_sensitive)

    # 6. 生命周期步进条
    lifecycle_steps = _build_lifecycle_steps(wi_type, wi_tier, state, blocked_info["resume_to"], history, durations)

    # 7. 统一细分执行待办清单（未开始 / 进行中 / 已完成）
    execution_todos: list[dict[str, Any]] = []
    for art in artifacts_out:
        execution_todos.append({
            "work_item": wid,
            "work_title": title,
            "category": "artifact",
            "title": f"产出制品 {art['file']}",
            "owner": art["producer"],
            "status_label": art["status"],
            "bucket": art["bucket"],
            "detail": f"R{art['round']}" + (f" · 过期({len(art['stale_inputs'])})" if art["stale_inputs"] else ""),
        })
    for h in handoffs_out:
        execution_todos.append({
            "work_item": wid,
            "work_title": title,
            "category": "handoff",
            "title": f"接手验收 {h['artifact']} ({h['role']})",
            "owner": h["role"],
            "status_label": h["verdict"],
            "bucket": h["bucket"],
            "detail": "版本已过期" if not h["is_current"] else (f"{h['open_findings']} 项未闭" if h["open_findings"] else ""),
        })
    for vrole, vst in verifying.items():
        if vst == "na":
            continue
        v_owner = "reviewer" if vrole == "review" else vrole
        v_bucket = "done" if vst == "approved" else ("todo" if vst == "pending" else "in_progress")
        execution_todos.append({
            "work_item": wid,
            "work_title": title,
            "category": "verifying",
            "title": f"独立验证：{vrole}",
            "owner": v_owner,
            "status_label": vst,
            "bucket": v_bucket,
            "detail": "",
        })
    for g in gates_out:
        execution_todos.append({
            "work_item": wid,
            "work_title": title,
            "category": "gate",
            "title": f"人工闸门：{g['name']} ({g['gate']})",
            "owner": "human",
            "status_label": g["decision"],
            "bucket": g["bucket"],
            "detail": g["human_channel"],
        })
    for f in findings_out:
        execution_todos.append({
            "work_item": wid,
            "work_title": title,
            "category": "finding",
            "title": f"发现项 {f['id']} ({f['severity']})：{f['summary']}",
            "owner": "dev" if f["status"] == "open" else "reviewer",
            "status_label": f["status"],
            "bucket": f["bucket"],
            "detail": f["artifact"],
        })

    # 8. 实时下一阶段门槛检查（branch 模式或 worktree 项）
    checks: list[dict[str, Any]] = []
    if include_checks and (ctx.state_mode == "branch" or (src.is_worktree and src.work_dir is not None)) and state not in TERMINAL_STATES:
        try:
            checks = _evaluate_item_checks(ctx, src.work_dir, d, dir_name=rec.get("dir_name", ""))
        except Exception:
            checks = []

    # 9. 状态历史（脱敏处理）
    history_out = [
        {
            "at": r["at"],
            "from": r["from"],
            "to": r["to"],
            "by": r["by"],
            "reason": "（敏感安全工作项记录已脱敏）" if mask_sensitive else r["reason"],
        }
        for r in history
    ]

    # 10. 需要人类处理的原因（Action Center）
    action_reasons: list[str] = []
    action_types: list[str] = []
    if state not in TERMINAL_STATES:
        if holder == "human":
            action_reasons.append("当前持球为 human")
            action_types.append("human_holder")
        if pending_gates:
            action_reasons.append(f"待批闸门: {', '.join(pending_gates)}")
            for gid in pending_gates:
                gcfg = contracts.get("gates", {}).get(gid, {})
                ch = gcfg.get("human_channel", "chat")
                atype = "platform_gate" if ch == "platform" else "chat_gate"
                if atype not in action_types:
                    action_types.append(atype)
        if blocked_escalated:
            action_reasons.append(f"blocked 已超过 {blocked_esc_h:.0f}h（当前 {blocked_hours:.1f}h）")
            action_types.append("unblock")
        elif state == "blocked" and blocked_info["unblock_by"] == "human":
            action_reasons.append("已阻塞，等待 human 解阻")
            action_types.append("unblock")
        if wi_type == "bug" and state == "reported":
            action_reasons.append("新缺陷待分诊")
            action_types.append("triage")
        if budget_exceeded:
            action_reasons.append(f"Token 超出预算（{token_pct:.0f}%），需人类决定追加/裁剪/终止")
            action_types.append("escalation")
        if rework_exceeded:
            action_reasons.append(f"返工达上限（{rounds['rework']}/{max_rework}），需人类裁决")
            if "escalation" not in action_types:
                action_types.append("escalation")

    return {
        "id": wid,
        "title": title,
        "slug": str(d.get("slug", "")),
        "type": wi_type,
        "tier": wi_tier,
        "priority": priority,
        "state": state,
        "state_label": "待核实结项" if state == "closeout_unverified" else _STATE_LABELS.get(state, state),
        "bucket": _classify_bucket(state),
        "holder": holder,
        "branch": str(d.get("branch", "")) or rec["source"],
        "source": rec["source"],
        "in_worktree": rec["in_worktree"],
        "can_mutate": rec["can_mutate"],
        "formal_state": rec.get("formal_state"),
        "delivery_receipt": rec.get("delivery_receipt"),
        "delivery_result": rec.get("delivery_result"),
        "worktree_behind": bool(rec.get("worktree_behind", False)),
        "unmigrated": bool(rec.get("unmigrated", False)),
        "has_ui": has_ui,
        "sensitive": sensitive,
        "masked": mask_sensitive,
        "severity": severity,
        "escaped_from": escaped_from,
        "created": str(d.get("created", "")),
        "updated": upd_str,
        "age_hours": age_hours,
        "stale": is_stale,
        "verifying": verifying,
        "rounds": rounds,
        "blocked": blocked_info,
        "links": links,
        "budget": {
            "tokens_used": tokens_used,
            "tokens_limit": tokens_limit,
            "percent": token_pct,
            "warning": budget_warning,
            "exceeded": budget_exceeded,
        },
        "alerts": {
            "stale": is_stale,
            "blocked_escalated": blocked_escalated,
            "budget_warning": budget_warning,
            "budget_exceeded": budget_exceeded,
            "rework_warning": rework_warning,
            "rework_exceeded": rework_exceeded,
            "handoff_exceeded": handoff_exceeded,
            "stale_artifacts": has_stale_artifacts,
            "has_any": any([
                is_stale, blocked_escalated, budget_warning, budget_exceeded,
                rework_exceeded, handoff_exceeded, has_stale_artifacts,
            ]),
        },
        "pending_gates": pending_gates,
        "artifacts": artifacts_out,
        "handoffs": handoffs_out,
        "gates": gates_out,
        "findings": findings_out,
        "findings_summary": findings_summary,
        "ac_tasks": ac_tasks,
        "design_tasks": design_tasks,
        "execution_todos": execution_todos,
        "lifecycle_steps": lifecycle_steps,
        "durations_minutes": durations,
        "lead_time_minutes": lead_mins,
        "blocked_minutes": blocked_mins,
        "history": history_out,
        "checks": checks,
        "action_reasons": action_reasons,
        "action_types": action_types,
    }


def _compute_metrics(items: list[dict[str, Any]], debt_every_n: int) -> tuple[dict[str, Any], dict[str, Any]]:
    # 1. 一次接手通过率
    handoff_items = [it for it in items if it["handoffs"] and any(h["exists"] for h in it["handoffs"])]
    handoff_passed = sum(1 for it in handoff_items if it["rounds"]["handoff"] == 0)

    # 2. 一次验证通过率（已到达 merge_gate / releasing / released / closed 的项）
    post_verify_states = {"merge_gate", "releasing", "released", "closed"}
    verified_items = [it for it in items if it["state"] in post_verify_states]
    verified_first_pass = sum(1 for it in verified_items if it["rounds"]["rework"] == 0)

    # 3. 人工闸门一次通过率
    decided_gates: list[dict[str, Any]] = []
    for it in items:
        for g in it["gates"]:
            if g["decision"] in ("approved", "rejected"):
                decided_gates.append(g)
    gate_first_pass = sum(1 for g in decided_gates if g["decision"] == "approved" and g["round"] <= 1)

    # 4. 阶段平均耗时 & blocked 占比
    stage_totals: dict[str, list[float]] = {}
    total_lead = 0.0
    total_blocked = 0.0
    for it in items:
        total_lead += it["lead_time_minutes"]
        total_blocked += it["blocked_minutes"]
        for st, mins in it["durations_minutes"].items():
            if mins > 0:
                stage_totals.setdefault(st, []).append(mins)
    stage_avg = {st: round(sum(vals) / len(vals), 1) for st, vals in stage_totals.items()}
    blocked_ratio = round((total_blocked / total_lead) * 100.0, 1) if total_lead > 0 else 0.0

    # 5. 缺陷逃逸溯源分布
    closed_bugs = [it for it in items if it["type"] == "bug" and it["state"] == "closed"]
    escape_dist: dict[str, int] = {}
    escaped_count = 0
    for b in closed_bugs:
        ef = b["escaped_from"].strip()
        if ef and ef != "none":
            escape_dist[ef] = escape_dist.get(ef, 0) + 1
            escaped_count += 1

    # 6. 技术债偿还节奏
    closed_req_debt = sorted(
        [it for it in items if it["state"] == "closed" and it["type"] in ("req", "debt")],
        key=lambda x: x["updated"],
        reverse=True,
    )
    reqs_since_debt = 0
    for it in closed_req_debt:
        if it["type"] == "debt":
            break
        reqs_since_debt += 1
    open_debts = sum(1 for it in items if it["type"] == "debt" and it["state"] not in TERMINAL_STATES)
    debt_cadence = {
        "every_n": debt_every_n,
        "closed_reqs_since_last_debt": reqs_since_debt,
        "due": debt_every_n > 0 and reqs_since_debt >= debt_every_n,
        "open_debts": open_debts,
    }

    # 7. 最近关闭列表
    closed_items = sorted(
        [it for it in items if it["state"] in TERMINAL_STATES],
        key=lambda x: x["updated"],
        reverse=True,
    )

    def _rate(passed: int, total: int) -> float | None:
        return round((passed / total) * 100.0, 1) if total > 0 else None

    metrics = {
        "first_pass_handoff": {"rate": _rate(handoff_passed, len(handoff_items)), "passed": handoff_passed, "total": len(handoff_items), "target": 70},
        "first_pass_verify": {"rate": _rate(verified_first_pass, len(verified_items)), "passed": verified_first_pass, "total": len(verified_items), "target": 50},
        "first_pass_gate": {"rate": _rate(gate_first_pass, len(decided_gates)), "passed": gate_first_pass, "total": len(decided_gates), "target": 80},
        "stage_durations_avg_minutes": stage_avg,
        "blocked_ratio_pct": blocked_ratio,
        "blocked_target_pct": 20,
        "bug_escapes": {
            "total_closed_bugs": len(closed_bugs),
            "escaped_count": escaped_count,
            "by_role": escape_dist,
        },
        "recently_closed": [
            {
                "id": c["id"],
                "title": c["title"],
                "type": c["type"],
                "tier": c["tier"],
                "state": c["state"],
                "updated": c["updated"],
                "lead_time_minutes": c["lead_time_minutes"],
                "rework": c["rounds"]["rework"],
                "tokens_used": c["budget"]["tokens_used"],
            }
            for c in closed_items[:20]
        ],
    }
    return metrics, debt_cadence


def _build_roles_overview(ctx: AppContext, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    contracts_roles = ctx.contracts.get("roles", {})
    team = ctx.team
    enabled_set = set(team.get("roles", {}).get("enabled", _ROLE_ORDER))
    models_alias = team.get("models", {})
    role_models = team.get("role_models", {})
    role_skills = team.get("role_skills", {})

    active_items = [it for it in items if it["state"] not in TERMINAL_STATES]
    roles_out: list[dict[str, Any]] = []
    ordered_ids = [r for r in _ROLE_ORDER if r in contracts_roles] + [r for r in contracts_roles if r not in _ROLE_ORDER]

    for rid in ordered_ids:
        rcfg = contracts_roles[rid]
        rm = role_models.get(rid, {}) if isinstance(role_models.get(rid), dict) else {}
        resolved_models = {
            k: {
                "alias": rm.get(k, ""),
                "display": models_alias.get(rm.get(k, ""), rm.get(k, "")),
            }
            for k in ("primary", "s_tier", "fallback")
            if rm.get(k)
        }
        held = [it for it in active_items if it["holder"] == rid]
        roles_out.append({
            "id": rid,
            "name": str(rcfg.get("name", rid)),
            "enabled": rid in enabled_set,
            "models": resolved_models,
            "skills": list(role_skills.get(rid, [])) if isinstance(role_skills.get(rid), list) else [],
            "holding_count": len(held),
            "holding_items": [{"id": h["id"], "title": h["title"], "state": h["state"]} for h in held],
        })
    return roles_out


def build_board_snapshot(ctx: AppContext, include_checks: bool = True, *,
                         receiver_closed: dict[str, Any] | None = None) -> dict[str, Any]:
    """构建完整 5 模块看板快照（同时兼容原有 agentteam board --json 顶层字段）。"""
    now_dt = datetime.now().astimezone()
    generated_at = now_iso()
    team = ctx.team
    tracking = team.get("tracking", {})
    budget_cfg = team.get("budget", {})
    common = ctx.contracts.get("common", {})

    wip_limit = int(tracking.get("wip_limit", 3))
    stale_h = float(tracking.get("stale_hours", 72))
    blocked_esc_h = float(tracking.get("blocked_escalate_hours", 24))
    debt_every_n = int(tracking.get("debt_every_n_items", 4))
    max_rework = int(budget_cfg.get("max_rework_rounds", common.get("max_rework_rounds", 3)))
    max_handoff = int(budget_cfg.get("max_handoff_rounds", common.get("max_handoff_rounds", 2)))

    raw_recs = _collect_latest_sources(ctx)
    if receiver_closed is not None:
        from .board_index import apply_receiver_rows
        raw_recs = apply_receiver_rows(raw_recs, receiver_closed, ctx)
    items = [_build_rich_item(ctx, r, now_dt, include_checks=include_checks) for r in raw_recs]

    # 按状态分组（兼容原 cmd_board）
    active_by_state: dict[str, list[dict[str, Any]]] = {}
    closed_entries: list[dict[str, Any]] = []
    action_needed: list[dict[str, Any]] = []

    for it in items:
        compat_entry = {
            "id": it["id"],
            "title": it["title"],
            "type": it["type"],
            "tier": it["tier"],
            "priority": it["priority"],
            "state": it["state"],
            "holder": it["holder"],
            "branch": it["branch"],
            "updated": it["updated"],
            "age_hours": it["age_hours"],
            "stale": it["stale"],
            "pending_gates": it["pending_gates"],
            "bucket": it["bucket"],
            "can_mutate": it["can_mutate"],
        }
        if it["state"] in TERMINAL_STATES:
            closed_entries.append(compat_entry)
            continue
        active_by_state.setdefault(it["state"], []).append(compat_entry)
        if it["action_reasons"]:
            pending_gate_details = [g for g in it["gates"] if g["decision"] == "pending"]
            action_needed.append({
                **compat_entry,
                "source": it["source"],
                "reasons": it["action_reasons"],
                "action_types": it["action_types"],
                "pending_gate_details": pending_gate_details,
                "blocked": it["blocked"],
                "severity": it["severity"],
                "masked": it["masked"],
                "budget": it["budget"],
                "rounds": it["rounds"],
            })

    # 待我处理按 P0 -> 阻塞/熔断 -> 闸门 -> 其余排序
    prio_rank = {"P0": 0, "P1": 1, "P2": 2, "P3": 3}
    action_needed.sort(key=lambda a: (prio_rank.get(a["priority"], 9), 0 if "unblock" in a["action_types"] else 1, a["id"]))

    non_terminal = [it for it in items if it["state"] not in TERMINAL_STATES]
    strict_wip = [it for it in non_terminal if it["state"] not in NON_WIP_STATES]
    todo_items = [it for it in items if it["bucket"] == "todo"]
    in_progress_items = [it for it in items if it["bucket"] == "in_progress"]
    done_items = [it for it in items if it["bucket"] == "done"]
    on_hold_items = [it for it in non_terminal if it["state"] == "on_hold"]

    # 汇总全局细分执行待办（仅汇总非终态活跃工作项，已关闭工作项的历史记录保留在其详情抽屉内）
    all_todos: list[dict[str, Any]] = []
    for it in items:
        if it["state"] in TERMINAL_STATES:
            continue
        all_todos.extend(it["execution_todos"])

    metrics, debt_cadence = _compute_metrics(items, debt_every_n)
    roles_overview = _build_roles_overview(ctx, items)

    summary = {
        "buckets": {
            "todo": len(todo_items),
            "in_progress": len(in_progress_items),
            "done": len(done_items),
            "total": len(items),
        },
        "wip": {
            "active": len(non_terminal),
            "in_progress": len(strict_wip),
            "queued": len(todo_items),
            "on_hold": len(on_hold_items),
            "limit": wip_limit,
            "over_limit": len(strict_wip) > wip_limit,
        },
        "action_counts": {
            "total": len(action_needed),
            "pending_gates": sum(len(a["pending_gates"]) for a in action_needed),
            "blocked_escalated": sum(1 for a in action_needed if a["blocked"].get("escalated")),
            "escalations": sum(1 for a in action_needed if "escalation" in a["action_types"]),
            "bugs_to_triage": sum(1 for a in action_needed if "triage" in a["action_types"]),
            "human_held": sum(1 for a in action_needed if a["holder"] == "human"),
        },
        "risk_counts": {
            "stale": sum(1 for it in non_terminal if it["alerts"]["stale"]),
            "budget_warning": sum(1 for it in non_terminal if it["alerts"]["budget_warning"]),
            "budget_exceeded": sum(1 for it in non_terminal if it["alerts"]["budget_exceeded"]),
            "rework_exceeded": sum(1 for it in non_terminal if it["alerts"]["rework_exceeded"]),
            "handoff_exceeded": sum(1 for it in non_terminal if it["alerts"]["handoff_exceeded"]),
            "stale_artifacts": sum(1 for it in non_terminal if it["alerts"]["stale_artifacts"]),
        },
        "debt_cadence": debt_cadence,
    }

    proj_cfg = team.get("project", {}) if isinstance(team.get("project"), dict) else {}
    return {
        "generated_at": generated_at,
        # 兼容既有 --json 顶层字段
        "wip": {
            "active": len(non_terminal),
            "in_progress": len(strict_wip),
            "limit": wip_limit,
        },
        "action_needed": action_needed,
        "active": active_by_state,
        "closed": closed_entries,
        # 完整 5 模块扩展数据
        "meta": {
            "project_name": str(proj_cfg.get("name", ctx.repo_root.name)),
            "project_kind": str(proj_cfg.get("kind", "")),
            "framework": str(team.get("framework", f"agent-team@{ctx.kit_version}")),
            "state_mode": ctx.state_mode,
            "state_branch": ctx.state_branch if ctx.state_mode == "branch" else "",
            "current_branch": current_branch(ctx.repo_root),
            "dirty_work_files": list_dirty_work_files(ctx.repo_root),
            "thresholds": {
                "wip_limit": wip_limit,
                "stale_hours": stale_h,
                "blocked_escalate_hours": blocked_esc_h,
                "max_rework_rounds": max_rework,
                "max_handoff_rounds": max_handoff,
                "debt_every_n_items": debt_every_n,
            },
        },
        "summary": summary,
        "pipeline": {
            "columns": _PIPELINE_COLUMNS,
            "items": items,
        },
        "todos": all_todos,
        "roles": roles_overview,
        "metrics": metrics,
    }


def build_item_detail(ctx: AppContext, work_id: str) -> dict[str, Any] | None:
    """返回单个工作项的深度详情（含实时 check 与 validate 结果）。"""
    now_dt = datetime.now().astimezone()
    target = _target_branch_source(ctx, work_id)
    if target is None:
        recs = _collect_latest_sources(ctx)
        target = next((r for r in recs if r["id"] == work_id), None)
    if target is None:
        return None
    item = _build_rich_item(ctx, target, now_dt, include_checks=True)

    validation: list[dict[str, Any]] = []
    src: _WorkItemSource = target["source_obj"]
    if src.is_worktree and src.work_dir is not None:
        for art in item["artifacts"]:
            if not art["exists"]:
                continue
            p = src.work_dir / art["file"]
            res, ok = validate_artifact_file(ctx, src.work_dir, art["id"], p)
            validation.append({
                "artifact": art["file"],
                "ok": ok,
                "checks": [c.to_dict() for c in res],
            })

    item["validation"] = validation
    item["dirty_work_files"] = list_dirty_work_files(ctx.repo_root)
    return item
