"""权限、提交规范、密钥扫描与 CI 守卫命令：scope、commit-msg、secrets、guard。"""

from __future__ import annotations

import hashlib
import math
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .context import AppContext, CheckResult, UsageError, WORK_ITEM_ID_RE
from .git_utils import list_range_files, list_staged_files, run_git
from .glob_match import match_any, normalize_path
from .validate_cmd import validate_work_item

_COMMIT_TYPES = (
    "feat", "fix", "refactor", "perf", "test", "docs",
    "design", "ci", "build", "chore", "revert",
)
_SUBJECT_RE = re.compile(
    r"^(" + "|".join(_COMMIT_TYPES) + r")(\([a-zA-Z0-9._/-]+\))?: .+$"
)
_TRAILER_RE = re.compile(r"^([A-Za-z][A-Za-z0-9-]*):\s*(.+?)\s*$")
_WORK_ITEM_PATH_RE = re.compile(r"^docs/work/((?:REQ|BUG|DEBT|INC)-\d{4})(?:-[^/]+)?/")

_SECRET_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Private Key", re.compile(r"-----BEGIN (?:RSA |EC |DSA |OPENSSH |PGP )?PRIVATE KEY-----")),
    ("GitHub Token", re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9_]{36,}|github_pat_[A-Za-z0-9_]{22,})\b")),
    ("GitLab Token", re.compile(r"\bglpat-[A-Za-z0-9\-_]{20,}\b")),
    ("Slack Token", re.compile(r"\bxox[baprs]-[0-9A-Za-z\-]{10,}\b")),
    ("Google API Key", re.compile(r"\bAIza[0-9A-Za-z\-_]{35}\b")),
]

_GENERIC_SECRET_RE = re.compile(
    r"""(?i)\b(api[_-]?key|secret[_-]?key?|password|passwd|access[_-]?token|private[_-]?key)\s*[:=]\s*["']([^"'\s]{8,})["']"""
)
_PLACEHOLDER_WORDS = (
    "example", "changeme", "placeholder", "your_", "your-", "dummy",
    "fake", "test", "sample", "xxxx", "0000", "12345678", "password",
)
_ENV_ALLOW_SUFFIXES = (".example", ".sample", ".template", ".dist")


def _shannon_entropy(s: str) -> float:
    if not s:
        return 0.0
    counts: dict[str, int] = {}
    for ch in s:
        counts[ch] = counts.get(ch, 0) + 1
    n = len(s)
    return -sum((c / n) * math.log2(c / n) for c in counts.values())


def check_role_scope(ctx: AppContext, role: str, files: list[str]) -> list[str]:
    """返回超出 role 写范围的文件列表。"""
    scopes_cfg = ctx.role_scopes
    common_write = list(scopes_cfg.get("common", {}).get("write", []))
    role_tbl = scopes_cfg.get("scopes", {}).get(role)
    if role_tbl is None:
        raise UsageError(f"role-scopes.toml 中未定义角色 '{role}'")

    allow_pats = common_write + list(role_tbl.get("write", []))
    deny_pats = list(role_tbl.get("deny", []))

    violations: list[str] = []
    for f in files:
        nf = normalize_path(f)
        if not nf:
            continue
        allowed = match_any(nf, allow_pats, role=role)
        denied = match_any(nf, deny_pats, role=role) if deny_pats else False
        if not allowed or denied:
            violations.append(nf)
    return violations


def cmd_scope(ctx: AppContext, args: Any) -> int:
    if args.staged:
        files = list_staged_files(ctx.repo_root)
    elif args.range:
        files = list_range_files(ctx.repo_root, args.range)
    elif args.files:
        files = list(args.files)
    else:
        raise UsageError("请指定 --staged、--range A..B 或文件列表")

    violations = check_role_scope(ctx, args.role, files)
    if violations:
        lines = [f"✗ 角色 '{args.role}' 越界修改了以下 {len(violations)} 个文件:"]
        for v in violations:
            lines.append(f"  - {v}")
        ctx.emit("\n".join(lines), {"ok": False, "role": args.role, "violations": violations})
        return 1

    ctx.emit(
        f"✓ 角色 '{args.role}' 写范围检查通过（共 {len(files)} 个文件）",
        {"ok": True, "role": args.role, "checked": len(files), "violations": []},
    )
    return 0


def parse_commit_trailers(lines: list[str]) -> dict[str, str]:
    """解析提交信息末尾段落的 trailers（Key: Value）。"""
    # 去掉末尾空行
    end = len(lines)
    while end > 0 and not lines[end - 1].strip():
        end -= 1
    if end <= 1:
        return {}

    trailers: dict[str, str] = {}
    i = end - 1
    while i >= 1 and lines[i].strip():
        m = _TRAILER_RE.match(lines[i].strip())
        if m:
            trailers[m.group(1)] = m.group(2)
        i -= 1
    return trailers


def validate_commit_message(
    ctx: AppContext,
    raw_msg: str,
    files: list[str] | None = None,
    check_staged: bool = False,
) -> tuple[list[CheckResult], bool]:
    """校验提交信息格式、trailers 与角色写范围。"""
    cleaned_lines = [ln for ln in raw_msg.splitlines() if not ln.startswith("#")]
    non_empty = [ln for ln in cleaned_lines if ln.strip()]
    if not non_empty:
        return [CheckResult("fail", "提交信息", "提交信息为空")], False

    subject = non_empty[0].strip()
    if subject.startswith("Merge ") or subject.startswith('Revert "'):
        return [CheckResult("pass", "提交信息", "自动生成的 merge/revert 提交放行")], True

    results: list[CheckResult] = []
    # 1. 首行格式与长度
    if not _SUBJECT_RE.match(subject):
        results.append(CheckResult("fail", "首行格式", f"不符合 <type>(<scope>)?: <summary>: '{subject}'"))
    elif len(subject) > 72:
        results.append(CheckResult("fail", "首行长度", f"长度为 {len(subject)}，超过 72 字符上限"))
    else:
        results.append(CheckResult("pass", "首行格式"))

    # 2. trailers
    trailers = parse_commit_trailers(cleaned_lines)
    req_trailers = ctx.team.get("git", {}).get("require_trailers", ["Work-Item", "Role"])
    missing_t = [t for t in req_trailers if t not in trailers or not trailers[t].strip()]
    if missing_t:
        results.append(CheckResult("fail", "必填 trailer", f"缺少: {', '.join(missing_t)}"))
    else:
        results.append(CheckResult("pass", "必填 trailer"))

    role = trailers.get("Role", "").strip()
    if "Role" in trailers:
        if role not in ctx.valid_roles():
            results.append(CheckResult("fail", "Role trailer", f"非法角色 ID: '{role}'"))
        else:
            results.append(CheckResult("pass", "Role trailer", role))

    work_item = trailers.get("Work-Item", "").strip()
    if "Work-Item" in trailers:
        if work_item != "none" and not WORK_ITEM_ID_RE.match(work_item):
            results.append(CheckResult("fail", "Work-Item trailer", f"格式非法（应为 none 或 REQ/BUG/DEBT/INC-0001）: '{work_item}'"))
        else:
            results.append(CheckResult("pass", "Work-Item trailer", work_item))

    # 3. 角色写范围检查
    if role and role in ctx.valid_roles():
        target_files = list_staged_files(ctx.repo_root) if check_staged else (files or [])
        if target_files:
            try:
                violations = check_role_scope(ctx, role, target_files)
                if violations:
                    results.append(CheckResult("fail", f"写范围 ({role})", f"越界文件: {', '.join(violations)}"))
                else:
                    results.append(CheckResult("pass", f"写范围 ({role})", f"{len(target_files)} 个文件均在范围内"))
            except UsageError as exc:
                results.append(CheckResult("fail", f"写范围 ({role})", str(exc)))

    ok = all(r.status != "fail" for r in results)
    return results, ok


def cmd_commit_msg(ctx: AppContext, args: Any) -> int:
    msg_path = Path(args.msg_file)
    if not msg_path.is_file():
        raise UsageError(f"提交消息文件不存在: {msg_path}")
    raw = msg_path.read_text(encoding="utf-8", errors="replace")
    results, ok = validate_commit_message(ctx, raw, check_staged=True)

    lines = [f"commit-msg 检查: {'通过' if ok else '未通过'}"]
    for r in results:
        lines.append(r.format_line())
    ctx.emit("\n".join(lines), {"ok": ok, "checks": [r.to_dict() for r in results]})
    return 0 if ok else 1


def _load_secrets_allowlist(repo: Path) -> set[tuple[str, str]]:
    allow_file = repo / ".agent-team" / "baseline" / "secrets-allow.txt"
    entries: set[tuple[str, str]] = set()
    if not allow_file.is_file():
        return entries
    for line in allow_file.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        p, h = line.rsplit(":", 1)
        entries.add((normalize_path(p.strip()), h.strip().lower()))
    return entries


def _is_line_allowed(rel_path: str, line: str, allowlist: set[tuple[str, str]]) -> bool:
    if not allowlist:
        return False
    digest = hashlib.sha256(line.strip().encode("utf-8")).hexdigest().lower()
    norm = normalize_path(rel_path)
    for ap, ah in allowlist:
        if ap == norm and ah and digest.startswith(ah):
            return True
    return False


def _is_env_file(rel_path: str) -> bool:
    name = Path(rel_path).name
    if name == ".env":
        return True
    if name.startswith(".env."):
        low = name.lower()
        if any(low.endswith(suf) for suf in _ENV_ALLOW_SUFFIXES):
            return False
        return True
    return False


def _scan_text_for_secrets(
    rel_path: str,
    content: str,
    allowlist: set[tuple[str, str]],
) -> list[dict[str, Any]]:
    hits: list[dict[str, Any]] = []
    if _is_env_file(rel_path):
        if not _is_line_allowed(rel_path, rel_path, allowlist):
            hits.append({"file": rel_path, "line": 0, "rule": ".env 文件"})

    for lineno, line in enumerate(content.splitlines(), start=1):
        if _is_line_allowed(rel_path, line, allowlist):
            continue
        matched_rule: str | None = None
        for rule_name, pat in _SECRET_RULES:
            if pat.search(line):
                matched_rule = rule_name
                break
        if matched_rule is None:
            m = _GENERIC_SECRET_RE.search(line)
            if m:
                val = m.group(2)
                low_val = val.lower()
                if not any(w in low_val for w in _PLACEHOLDER_WORDS):
                    if len(val) >= 16 or _shannon_entropy(val) >= 3.0:
                        matched_rule = f"疑似密钥 ({m.group(1)})"
        if matched_rule:
            hits.append({"file": rel_path, "line": lineno, "rule": matched_rule})
    return hits


def scan_secrets(
    ctx: AppContext,
    staged: bool = False,
    rev_range: str | None = None,
    files: list[str] | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """扫描密钥，返回 (命中列表, 是否干净无命中)。"""
    use_gitleaks = bool(shutil.which("gitleaks")) and os.environ.get("AGENT_TEAM_NO_GITLEAKS") != "1"
    if use_gitleaks and not files:
        if staged:
            cmd = ["gitleaks", "protect", "--staged", "--no-banner", "--redact"]
        elif rev_range:
            cmd = ["gitleaks", "detect", f"--log-opts={rev_range}", "--no-banner", "--redact"]
        else:
            cmd = ["gitleaks", "detect", "--no-git", "--no-banner", "--redact"]
        proc = subprocess.run(cmd, cwd=str(ctx.repo_root), text=True, capture_output=True)
        if proc.returncode == 0:
            return [], True
        return [{"file": "(gitleaks)", "line": 0, "rule": proc.stderr.strip() or proc.stdout.strip()}], False

    allowlist = _load_secrets_allowlist(ctx.repo_root)
    hits: list[dict[str, Any]] = []

    if staged:
        proc = run_git(["diff", "--cached", "--name-only", "--diff-filter=ACMR"], cwd=ctx.repo_root, check=True)
        staged_files = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        for rel in staged_files:
            raw_proc = subprocess.run(
                ["git", "show", f":{rel}"],
                cwd=str(ctx.repo_root),
                capture_output=True,
            )
            if raw_proc.returncode != 0 or b"\x00" in raw_proc.stdout[:8192]:
                continue
            text = raw_proc.stdout.decode("utf-8", errors="replace")
            hits.extend(_scan_text_for_secrets(rel, text, allowlist))
    elif rev_range:
        proc = run_git(["diff", "--name-only", "--diff-filter=ACMR", rev_range], cwd=ctx.repo_root, check=True)
        changed = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        end_rev = rev_range.split("..")[-1] or "HEAD"
        for rel in changed:
            raw_proc = subprocess.run(
                ["git", "show", f"{end_rev}:{rel}"],
                cwd=str(ctx.repo_root),
                capture_output=True,
            )
            if raw_proc.returncode != 0 or b"\x00" in raw_proc.stdout[:8192]:
                continue
            text = raw_proc.stdout.decode("utf-8", errors="replace")
            hits.extend(_scan_text_for_secrets(rel, text, allowlist))
    else:
        target_files = files or []
        if not target_files:
            # 默认扫描所有已追踪文件
            proc = run_git(["ls-files"], cwd=ctx.repo_root, check=False)
            target_files = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        for raw_f in target_files:
            p = Path(raw_f)
            abs_p = p if p.is_absolute() else (ctx.repo_root / p)
            if not abs_p.is_file():
                continue
            try:
                rel = abs_p.resolve().relative_to(ctx.repo_root.resolve()).as_posix()
            except ValueError:
                rel = normalize_path(raw_f)
            data = abs_p.read_bytes()
            if b"\x00" in data[:8192]:
                continue
            hits.extend(_scan_text_for_secrets(rel, data.decode("utf-8", errors="replace"), allowlist))

    return hits, len(hits) == 0


def cmd_secrets(ctx: AppContext, args: Any) -> int:
    hits, ok = scan_secrets(ctx, staged=args.staged, rev_range=args.range, files=args.files)
    if not ok:
        lines = [f"✗ 密钥扫描命中 {len(hits)} 处疑似敏感信息:"]
        for h in hits:
            loc = f"{h['file']}:{h['line']}" if h["line"] else h["file"]
            lines.append(f"  - {loc} [{h['rule']}]")
        ctx.emit("\n".join(lines), {"ok": False, "hits": hits})
        return 1

    ctx.emit("✓ 密钥扫描通过，未发现疑似密钥", {"ok": True, "hits": []})
    return 0


def cmd_guard(ctx: AppContext, args: Any) -> int:
    rev_range = args.range
    if not rev_range:
        raise UsageError("guard 需要指定 --range BASE..HEAD")

    overall_ok = True
    lines: list[str] = [f"=== agentteam guard ({rev_range}) ==="]
    report: dict[str, Any] = {"range": rev_range, "commits": [], "secrets": {}, "validate": []}

    # 1. 逐个非 merge 提交检查 commit-msg + scope
    proc = run_git(["rev-list", "--no-merges", rev_range], cwd=ctx.repo_root, check=True)
    shas = [s.strip() for s in proc.stdout.splitlines() if s.strip()]
    lines.append(f"\n[1/3] 提交规范与写范围检查（共 {len(shas)} 个非 merge 提交）")
    for sha in shas:
        short = sha[:7]
        msg_proc = run_git(["show", "-s", "--format=%B", sha], cwd=ctx.repo_root, check=True)
        files_proc = run_git(["diff-tree", "--no-commit-id", "--name-only", "-r", "-m", sha], cwd=ctx.repo_root, check=True)
        c_files = [f.strip() for f in files_proc.stdout.splitlines() if f.strip()]
        res, ok = validate_commit_message(ctx, msg_proc.stdout, files=c_files, check_staged=False)
        if not ok:
            overall_ok = False
        lines.append(f"  提交 {short}: {'✓ 通过' if ok else '✗ 未通过'}")
        for r in res:
            if r.status == "fail":
                lines.append(f"  {r.format_line()}")
        report["commits"].append({"sha": short, "ok": ok, "checks": [r.to_dict() for r in res]})

    # 2. 密钥扫描
    lines.append("\n[2/3] 密钥扫描")
    hits, sec_ok = scan_secrets(ctx, rev_range=rev_range)
    if not sec_ok:
        overall_ok = False
        lines.append(f"  ✗ 命中 {len(hits)} 处疑似密钥")
        for h in hits:
            lines.append(f"    - {h['file']}:{h['line']} [{h['rule']}]")
    else:
        lines.append("  ✓ 密钥扫描通过")
    report["secrets"] = {"ok": sec_ok, "hits": hits}

    # 3. 改动过的工作项 validate
    lines.append("\n[3/3] 变更工作项制品校验")
    changed_files = list_range_files(ctx.repo_root, rev_range)
    touched_ids: list[str] = []
    seen_ids: set[str] = set()
    for f in changed_files:
        m = _WORK_ITEM_PATH_RE.match(normalize_path(f))
        if m and m.group(1) not in seen_ids:
            seen_ids.add(m.group(1))
            touched_ids.append(m.group(1))

    if not touched_ids:
        lines.append("  - 范围内未改动任何工作项")
    else:
        for wid in touched_ids:
            try:
                wdir = ctx.find_work_dir(wid)
            except UsageError:
                lines.append(f"  - {wid}: 目录已删除或不存在，跳过")
                continue
            res, ok = validate_work_item(ctx, wdir)
            if not ok:
                overall_ok = False
            lines.append(f"  {wdir.name}: {'✓ 通过' if ok else '✗ 未通过'}")
            for r in res:
                if r.status == "fail":
                    lines.append(f"  {r.format_line()}")
            report["validate"].append({"work_item": wdir.name, "ok": ok, "checks": [r.to_dict() for r in res]})

    report["ok"] = overall_ok
    ctx.emit("\n".join(lines), report)
    return 0 if overall_ok else 1
