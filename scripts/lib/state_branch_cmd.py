"""独立状态分支管理命令：state init / show / set / migrate / pull / push / log。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .context import (
    AppContext,
    VALID_PRIORITIES,
    VALID_SEVERITIES,
    VALID_TIERS,
    UsageError,
    now_iso,
    set_nested,
)
from .git_utils import git_show_file, list_local_branches, list_tree_files
from .state_store import BranchStateStore
from .toml_io import FrontMatterError, dump_toml, parse_front_matter

_VERIFYING_STATES = {"pending", "in_progress", "approved", "changes_requested", "na"}
_STATIC_META_FIELDS = ("id", "type", "slug", "tier", "has_ui", "sensitive", "merge_scope")
_SET_ALLOWED_KEYS = {
    "verifying.review",
    "verifying.qa",
    "verifying.security",
    "budget.tokens_used",
    "budget.tokens_limit",
    "escaped_from",
    "severity",
    "priority",
    "tier",
    "has_ui",
    "sensitive",
    "branch",
    "title",
    "merge_scope",
    "links.bugs",
    "links.debts",
    "links.adrs",
    "links.parent",
}


def build_meta_dict(status_data: dict[str, Any]) -> dict[str, Any]:
    """提取工作项的静态不可变元数据，供业务分支 meta.toml 与 verify-merge 使用。"""
    return {
        "id": str(status_data.get("id", "")),
        "type": str(status_data.get("type", "req")),
        "slug": str(status_data.get("slug", "")),
        "tier": str(status_data.get("tier", "M")),
        "has_ui": bool(status_data.get("has_ui", False)),
        "sensitive": bool(status_data.get("sensitive", False)),
        "merge_scope": list(status_data.get("merge_scope", [])) if isinstance(status_data.get("merge_scope"), list) else [],
    }


def write_meta_toml(work_dir: Path, status_data: dict[str, Any]) -> Path:
    """在工作项目录写入静态 meta.toml。"""
    work_dir.mkdir(parents=True, exist_ok=True)
    meta_path = work_dir / "meta.toml"
    meta_path.write_text(dump_toml(build_meta_dict(status_data)), encoding="utf-8")
    return meta_path


def _parse_bool(raw: str) -> bool:
    low = raw.strip().lower()
    if low in ("true", "1", "yes"):
        return True
    if low in ("false", "0", "no"):
        return False
    raise UsageError(f"期望布尔值 true/false，当前: '{raw}'")


def _parse_str_list(raw: str) -> list[str]:
    s = raw.strip()
    if not s or s == "[]":
        return []
    if s.startswith("["):
        try:
            val = json.loads(s)
        except ValueError as exc:
            raise UsageError(f"非法 JSON 数组: {exc}") from exc
        if not isinstance(val, list) or any(not isinstance(x, str) for x in val):
            raise UsageError("数组元素必须全部为字符串")
        return [x.strip() for x in val if x.strip()]
    return [part.strip() for part in s.split(",") if part.strip()]


def _parse_set_value(ctx: AppContext, key: str, raw: str) -> Any:
    if key == "state":
        raise UsageError("禁止直接修改 state，请使用 `agentteam transition`")
    if key not in _SET_ALLOWED_KEYS:
        raise UsageError(f"字段 '{key}' 不允许通过 state set 修改，可选: {', '.join(sorted(_SET_ALLOWED_KEYS))}")

    if key.startswith("verifying."):
        if raw not in _VERIFYING_STATES:
            raise UsageError(f"{key} 必须为 {' / '.join(sorted(_VERIFYING_STATES))}，当前 '{raw}'")
        return raw
    if key.startswith("budget."):
        try:
            iv = int(raw)
        except ValueError as exc:
            raise UsageError(f"{key} 必须为非负整数，当前 '{raw}'") from exc
        if iv < 0:
            raise UsageError(f"{key} 不能为负数: {iv}")
        return iv
    if key == "tier":
        if raw not in VALID_TIERS:
            raise UsageError(f"tier 必须为 {' / '.join(VALID_TIERS)}")
        return raw
    if key == "priority":
        if raw not in VALID_PRIORITIES:
            raise UsageError(f"priority 必须为 {' / '.join(VALID_PRIORITIES)}")
        return raw
    if key == "severity":
        if raw and raw not in VALID_SEVERITIES:
            raise UsageError(f"severity 必须为空或 {' / '.join(VALID_SEVERITIES)}")
        return raw
    if key == "escaped_from":
        valid = ctx.valid_roles() | {"none", ""}
        if raw not in valid:
            raise UsageError(f"escaped_from 非法: '{raw}'")
        return raw
    if key in ("has_ui", "sensitive"):
        return _parse_bool(raw)
    if key in ("merge_scope", "links.bugs", "links.debts", "links.adrs"):
        return _parse_str_list(raw)
    return raw


def _update_team_toml_state_mode(team_path: Path, branch: str, remote: str) -> bool:
    """将 team.toml 中的 [state].mode 更新为 branch（若不存在 [state] 段则追加）。"""
    if not team_path.is_file():
        return False
    raw = team_path.read_text(encoding="utf-8")
    if re.search(r"^\[state\]\s*$", raw, flags=re.M):
        # 替换 [state] 段内的 mode = "..."
        sec_pat = re.compile(r"(^\[state\]\s*\n(?:(?!^\[).*\n?)*)", flags=re.M)

        def _repl_sec(m: re.Match[str]) -> str:
            block = m.group(1)
            if re.search(r"^mode\s*=", block, flags=re.M):
                block = re.sub(r'^mode\s*=\s*"[^"]*"', 'mode = "branch"', block, count=1, flags=re.M)
            else:
                block = block.rstrip("\n") + '\nmode = "branch"\n'
            return block

        new_raw = sec_pat.sub(_repl_sec, raw, count=1)
    else:
        sep = "\n\n" if raw and not raw.endswith("\n\n") else ""
        block = (
            "[state]\n"
            'mode = "branch"                # branch（独立状态分支，推荐）| worktree（传统工作树文件）\n'
            f'branch = "{branch}"            # 独立状态分支名\n'
            f'remote = "{remote}"            # 远端名（供 state pull / push 使用）\n'
        )
        new_raw = raw.rstrip("\n") + sep + block

    if new_raw != raw:
        team_path.write_text(new_raw, encoding="utf-8")
        return True
    return False


def _collect_all_worktree_and_branch_states(ctx: AppContext) -> dict[str, dict[str, Any]]:
    """扫描当前 worktree 与全部本地分支（跳过状态分支自身）收集最新的 status.md / ledger.md / gates/*.md。"""
    collected: dict[str, dict[str, Any]] = {}

    def _merge_candidate(
        wid: str,
        dir_name: str,
        updated: str,
        source: str,
        status_raw: str,
        status_data: dict[str, Any],
        ledger_raw: str | None,
        gates_map: dict[str, str],
    ) -> None:
        prev = collected.get(wid)
        if prev is None or updated > prev["updated"] or (updated == prev["updated"] and source == "worktree"):
            # 保留旧快照里可能存在但新快照缺失的 ledger / gates
            merged_gates = dict(prev["gates"]) if prev else {}
            merged_gates.update(gates_map)
            merged_ledger = ledger_raw if ledger_raw is not None else (prev["ledger_raw"] if prev else None)
            collected[wid] = {
                "id": wid,
                "dir_name": dir_name,
                "updated": updated,
                "source": source,
                "status_raw": status_raw,
                "status_data": status_data,
                "ledger_raw": merged_ledger,
                "gates": merged_gates,
            }
        else:
            # 补充缺失的 gates / ledger
            if prev["ledger_raw"] is None and ledger_raw is not None:
                prev["ledger_raw"] = ledger_raw
            for gk, gv in gates_map.items():
                prev["gates"].setdefault(gk, gv)

    # 1. 当前工作区
    work_root = ctx.work_root()
    if work_root.is_dir():
        for wdir in sorted(work_root.iterdir()):
            sp = wdir / "status.md"
            if not wdir.is_dir() or not sp.is_file():
                continue
            try:
                sraw = sp.read_text(encoding="utf-8")
                sdata, _ = parse_front_matter(sraw)
            except FrontMatterError:
                continue
            wid = str(sdata.get("id", "")).strip()
            if not wid:
                continue
            lp = wdir / "ledger.md"
            lraw = lp.read_text(encoding="utf-8") if lp.is_file() else None
            gmap: dict[str, str] = {}
            gdir = wdir / "gates"
            if gdir.is_dir():
                for gp in sorted(gdir.glob("*.md")):
                    gmap[gp.name] = gp.read_text(encoding="utf-8")
            _merge_candidate(
                wid, wdir.name, str(sdata.get("updated", "")), "worktree",
                sraw, sdata, lraw, gmap,
            )

    # 2. 全部本地分支（不再局限于 wi/* 与 hotfix/*！）
    skip_branch = ctx.state_branch
    for branch in list_local_branches(ctx.repo_root):
        if branch == skip_branch:
            continue
        files = list_tree_files(ctx.repo_root, branch, "docs/work")
        status_files = [f for f in files if f.endswith("/status.md")]
        for sf in status_files:
            sraw = git_show_file(ctx.repo_root, branch, sf)
            if not sraw:
                continue
            try:
                sdata, _ = parse_front_matter(sraw)
            except FrontMatterError:
                continue
            wid = str(sdata.get("id", "")).strip()
            if not wid:
                continue
            wprefix = sf.rsplit("/status.md", 1)[0]
            dir_name = wprefix.split("/")[-1]
            lpath = f"{wprefix}/ledger.md"
            lraw = git_show_file(ctx.repo_root, branch, lpath) if lpath in files else None
            gmap = {}
            gprefix = f"{wprefix}/gates/"
            for gf in files:
                if gf.startswith(gprefix) and gf.endswith(".md"):
                    graw = git_show_file(ctx.repo_root, branch, gf)
                    if graw is not None:
                        gmap[Path(gf).name] = graw
            _merge_candidate(
                wid, dir_name, str(sdata.get("updated", "")), branch,
                sraw, sdata, lraw, gmap,
            )

    return collected


def cmd_state(ctx: AppContext, args: Any) -> int:
    action = args.state_action
    bstore = BranchStateStore(ctx.repo_root, branch=ctx.state_branch, remote=ctx.state_remote)

    if action == "init":
        existed = bstore.is_initialized()
        sha = bstore.ensure_initialized()
        msg = (
            f"✓ 状态分支 '{bstore.branch}' 已存在 ({sha[:7]})"
            if existed
            else f"✓ 已初始化独立状态分支 '{bstore.branch}' ({sha[:7]})"
        )
        ctx.emit(msg, {"ok": True, "branch": bstore.branch, "commit": sha, "existed": existed})
        return 0

    if action == "show":
        store = ctx.state_store
        it = store.find_item(args.id)
        if not it:
            raise UsageError(f"未找到工作项 {args.id}（当前模式: {store.mode}）")
        target_file = args.file or "status.md"
        raw = store.read_raw_file(it["dir_name"], target_file)
        if raw is None:
            raise UsageError(f"工作项 {args.id} 中不存在状态文件: {target_file}")
        if ctx.json_output:
            try:
                hdr, body = parse_front_matter(raw)
                ctx.emit(raw, {"work_item": args.id, "file": target_file, "mode": store.mode, "header": hdr, "body": body})
            except FrontMatterError:
                ctx.emit(raw, {"work_item": args.id, "file": target_file, "mode": store.mode, "raw": raw})
        else:
            ctx.emit(raw)
        return 0

    if action == "set":
        by_role = getattr(args, "by", "cto") or "cto"
        if by_role not in ("cto", "human"):
            raise UsageError(f"只允许 cto 或 human 执行 state set，当前 --by={by_role}")
        val = _parse_set_value(ctx, args.key, args.value)
        sdata, sbody, dir_name, wdir = ctx.load_work_item_status(args.id)
        set_nested(sdata, args.key, val)
        sdata["updated"] = now_iso()
        reason = getattr(args, "reason", "") or f"set {args.key}={val!r}"
        msg = f"state({args.id}): set {args.key}\n\n{reason}\n\nWork-Item: {args.id}\nRole: {by_role}"
        saved_loc = ctx.state_store.save_status(args.id, dir_name, sdata, sbody, msg)

        # 若为 branch 模式且修改了静态字段且工作树存在目录，同步更新 meta.toml
        if ctx.state_mode == "branch" and wdir is not None and args.key in _STATIC_META_FIELDS:
            write_meta_toml(wdir, sdata)

        ctx.emit(
            f"✓ 已更新 {args.id} 的 {args.key} = {val!r} ({saved_loc})",
            {"ok": True, "work_item": args.id, "key": args.key, "value": val, "location": saved_loc},
        )
        return 0

    if action == "migrate":
        collected = _collect_all_worktree_and_branch_states(ctx)
        dry_run = bool(getattr(args, "dry_run", False))
        del_copies = bool(getattr(args, "delete_worktree_copies", False))

        updates: dict[str, str | None] = {}
        summary_rows: list[dict[str, Any]] = []
        for wid in sorted(collected.keys()):
            rec = collected[wid]
            dname = rec["dir_name"]
            updates[f"work/{dname}/status.md"] = rec["status_raw"]
            if rec["ledger_raw"] is not None:
                updates[f"work/{dname}/ledger.md"] = rec["ledger_raw"]
            for gname, graw in rec["gates"].items():
                updates[f"work/{dname}/gates/{gname}"] = graw
            summary_rows.append({
                "id": wid,
                "dir_name": dname,
                "state": str(rec["status_data"].get("state", "")),
                "source": rec["source"],
                "updated": rec["updated"],
                "gates": sorted(rec["gates"].keys()),
                "has_ledger": rec["ledger_raw"] is not None,
            })

        deleted_files: list[str] = []
        meta_written: list[str] = []
        team_updated = False
        commit_sha = ""

        if not dry_run:
            commit_sha = bstore.ensure_initialized()
            if updates:
                msg = (
                    f"chore(state): migrate {len(summary_rows)} work item(s) into {bstore.branch}\n\n"
                    "Work-Item: none\nRole: cto"
                )
                commit_sha = bstore.commit_files(updates, msg)

            # 为当前工作树存在的目录补写 meta.toml，并按需清理冗余 status/ledger/gates
            for wid in sorted(collected.keys()):
                rec = collected[wid]
                wdir = ctx.find_work_dir_optional(wid)
                if wdir is not None:
                    mp = write_meta_toml(wdir, rec["status_data"])
                    meta_written.append(mp.relative_to(ctx.repo_root).as_posix())
                    if del_copies:
                        for fname in ("status.md", "ledger.md"):
                            fp = wdir / fname
                            if fp.is_file():
                                fp.unlink()
                                deleted_files.append(fp.relative_to(ctx.repo_root).as_posix())
                        gdir = wdir / "gates"
                        if gdir.is_dir():
                            for gp in sorted(gdir.glob("*.md")):
                                gp.unlink()
                                deleted_files.append(gp.relative_to(ctx.repo_root).as_posix())
                            try:
                                gdir.rmdir()
                            except OSError:
                                pass

            team_path = ctx.repo_root / ".agent-team" / "team.toml"
            team_updated = _update_team_toml_state_mode(team_path, bstore.branch, bstore.remote)

        lines = [
            f"{'[dry-run] ' if dry_run else ''}✓ 状态分支迁移摘要（目标分支: {bstore.branch}，共 {len(summary_rows)} 个工作项）",
        ]
        for r in summary_rows:
            lines.append(f"  - {r['id']} ({r['state']}) <- 来源: {r['source']} (updated={r['updated'] or '—'})")
        if not dry_run:
            lines.append(f"  状态分支提交: {commit_sha[:7]}")
            if team_updated:
                lines.append('  已更新 .agent-team/team.toml: [state].mode = "branch"')
            if meta_written:
                lines.append(f"  已生成静态 meta.toml: {len(meta_written)} 个")
            if deleted_files:
                lines.append(f"  已清理工作树冗余状态文件: {len(deleted_files)} 个（未自动 git commit）")

        ctx.emit(
            "\n".join(lines),
            {
                "ok": True,
                "dry_run": dry_run,
                "branch": bstore.branch,
                "commit": commit_sha,
                "items": summary_rows,
                "meta_written": meta_written,
                "deleted_files": deleted_files,
                "team_updated": team_updated,
            },
        )
        return 0

    if action == "pull":
        ok, msg = bstore.pull_remote(remote=getattr(args, "remote", None))
        ctx.emit(f"{'✓' if ok else '✗'} {msg}", {"ok": ok, "message": msg, "branch": bstore.branch})
        return 0 if ok else 1

    if action == "push":
        ok, msg = bstore.push_remote(remote=getattr(args, "remote", None))
        ctx.emit(f"{'✓' if ok else '✗'} {msg}", {"ok": ok, "message": msg, "branch": bstore.branch})
        return 0 if ok else 1

    if action == "log":
        rows = bstore.history_log(work_id=getattr(args, "id", None), limit=int(getattr(args, "limit", 20) or 20))
        if not rows:
            ctx.emit(f"状态分支 '{bstore.branch}' 暂无提交记录。", {"branch": bstore.branch, "commits": []})
            return 0
        lines = [f"=== 状态分支 {bstore.branch} 历史（最近 {len(rows)} 条）==="]
        for r in rows:
            lines.append(f"  {r['sha']}  {r['at']}  {r['author']}  {r['subject']}")
        ctx.emit("\n".join(lines), {"branch": bstore.branch, "commits": rows})
        return 0

    raise UsageError(f"未知 state 子命令: {action}")
