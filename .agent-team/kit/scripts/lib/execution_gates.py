"""Verify the inputs at controlled merge and production deployment entry points."""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .context import AppContext, UsageError, WORK_ITEM_ID_RE, is_artifact_applicable
from .git_utils import GitError, run_git
from .glob_match import match_any
from .state_cmd import evaluate_requirement
from .toml_io import FrontMatterError, load_toml_file, parse_front_matter
from .validate_cmd import collect_work_item_artifacts, validate_artifact_file

_OBJECT_ID = re.compile(r"(?:[0-9a-f]{40}|[0-9a-f]{64})")
_DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
_REPORTS = ("review", "test-report", "security")


class GateRejected(ValueError):
    """The inputs do not satisfy an execution gate."""


def execution_gate_config(team: dict[str, Any]) -> dict[str, Any]:
    config = team.get("execution_gates", {})
    if not isinstance(config, dict):
        raise UsageError("execution_gates 必须是 TOML 表")
    repository = config.get("repository", "")
    source = config.get("release_source_ref", "")
    if not isinstance(repository, str) or not isinstance(source, str):
        raise UsageError("execution_gates 的 repository 和 release_source_ref 必须为字符串")
    for key in ("merge_targets", "production_targets"):
        values = config.get(key, [])
        if (not isinstance(values, list)
                or any(not isinstance(value, str) or not value.strip() for value in values)
                or len(values) != len(set(values))):
            raise UsageError(f"execution_gates.{key} 必须是无重复项的非空字符串数组")
        if values and not repository.strip():
            raise UsageError("启用执行门禁时必须配置 execution_gates.repository")
    if config.get("production_targets") and not source.startswith(("refs/heads/", "refs/remotes/")):
        raise UsageError("启用生产门禁时必须配置完整的 release_source_ref")
    return config


def _git(ctx: AppContext, *args: str) -> str:
    return run_git(["--no-replace-objects", *args], cwd=ctx.repo_root).stdout


def _ref(ctx: AppContext, ref: str) -> str:
    proc = run_git(["--no-replace-objects", "show-ref", "--verify", "--hash", ref],
                   cwd=ctx.repo_root, check=False)
    if proc.returncode:
        raise GateRejected(f"受控引用不存在: {ref}")
    return proc.stdout.strip()


def _commit(ctx: AppContext, oid: str) -> str:
    if not isinstance(oid, str) or not _OBJECT_ID.fullmatch(oid):
        raise GateRejected("候选与基线必须使用完整的 Git 提交 ID")
    proc = run_git(["--no-replace-objects", "cat-file", "-t", oid], cwd=ctx.repo_root, check=False)
    if proc.returncode or proc.stdout.strip() != "commit":
        raise GateRejected(f"Git 提交不存在: {oid}")
    return oid


def _require_ancestor(ctx: AppContext, ancestor: str, descendant: str) -> None:
    proc = run_git(["--no-replace-objects", "merge-base", "--is-ancestor", ancestor, descendant],
                   cwd=ctx.repo_root, check=False)
    if proc.returncode:
        raise GateRejected(f"候选历史不包含要求的基线或受审提交: {ancestor}")


def _changed_paths(ctx: AppContext, before: str, after: str) -> set[str]:
    paths = set(_git(ctx, "diff", "--no-ext-diff", "--name-only", "--no-renames", "-z",
                     before, after, "--").split("\0")) - {""}
    if any("\\" in path or any(ord(char) < 32 for char in path) for path in paths):
        raise GateRejected("Git 差异包含无法安全匹配的路径")
    return paths


def _work_dir(ctx: AppContext, work_id: str) -> Path:
    if not WORK_ITEM_ID_RE.fullmatch(work_id):
        raise GateRejected(f"工作项 ID 非法: {work_id}")
    directory = ctx.find_work_dir(work_id)
    if directory.resolve() != directory or ctx.work_root().resolve() != ctx.work_root():
        raise GateRejected(f"工作项目录不能通过符号链接引用: {work_id}")
    return directory


def _plain_file(path: Path) -> bool:
    return path.is_file() and path.resolve() == path and not path.stat().st_mode & 0o111


def _checked_blob(ctx: AppContext, commit: str, path: Path) -> str:
    relative = path.relative_to(ctx.repo_root).as_posix()
    if not _plain_file(path):
        raise GateRejected(f"缺少常规文件: {relative}")
    entry = _git(ctx, "--literal-pathspecs", "ls-tree", commit, "--", relative).split()
    blob = _git(ctx, "hash-object", "--no-filters", "--", relative).strip()
    if entry[:3] != ["100644", "blob", blob]:
        raise GateRejected(f"文件与被校验的 Git 提交不一致: {relative}")
    return blob


def _read_report(ctx: AppContext, directory: Path, report: str, work_id: str,
                 candidate: dict[str, str], result: str) -> set[str]:
    contract = ctx.contracts["artifacts"][report]
    path = directory / contract["file"]
    _checked_blob(ctx, result, path)
    header, _ = parse_front_matter(path.read_text(encoding="utf-8"))
    role = contract["producer"]
    if header.get("work_item") != work_id or header.get("author_role") != role:
        raise GateRejected(f"{work_id} {path.name} 的工作项或出具角色不匹配")
    if header.get("candidate") != candidate:
        raise GateRejected(f"{work_id} {path.name} 指向不同的候选或基线")
    if header.get("status") != "approved":
        raise GateRejected(f"{work_id} {path.name} 未通过")
    logs = set()
    evidence = header.get("evidence", [])
    if not isinstance(evidence, list):
        raise GateRejected(f"{work_id} {path.name} 的 evidence 必须为数组")
    for entry in evidence:
        if not isinstance(entry, dict) or type(entry.get("exit_code")) is not int or entry["exit_code"] != 0:
            raise GateRejected(f"{work_id} {path.name} 包含非成功证据")
        log = entry.get("log")
        if not isinstance(log, str) or not log.startswith(f"evidence/{role}/"):
            raise GateRejected(f"{work_id} {path.name} 的日志必须位于该角色的证据目录")
        log_path = directory / log
        if ("\\" in log or log_path.relative_to(directory).as_posix() != log
                or ".." in log_path.parts or log_path.suffix != ".log"):
            raise GateRejected(f"{work_id} {path.name} 的日志必须是仓库内非可执行 .log 文件")
        _checked_blob(ctx, result, log_path)
        logs.add(log_path.relative_to(ctx.repo_root).as_posix())
    return logs | {path.relative_to(ctx.repo_root).as_posix()}


def _verify_merge(ctx: AppContext, args: Any) -> dict[str, Any]:
    config = execution_gate_config(ctx.team)
    if args.target not in config.get("merge_targets", []):
        raise GateRejected(f"目标分支未配置强制合并门禁: {args.target}")
    valid_ref = args.target_ref == f"refs/heads/{args.target}" or (
        args.target_ref.startswith("refs/remotes/") and
        args.target_ref.removeprefix("refs/remotes/").partition("/")[2] == args.target
    )
    if not valid_ref or _ref(ctx, args.target_ref) != args.base:
        raise GateRejected("目标分支与所提供的当前基线不匹配")
    base, head, result, reviewed = (
        _commit(ctx, value) for value in (args.base, args.head, args.result, args.reviewed)
    )
    _require_ancestor(ctx, base, reviewed)
    _require_ancestor(ctx, reviewed, head)
    if result != head and _git(ctx, "show", "-s", "--format=%P", result).split() != [base, head]:
        raise GateRejected("拟合并提交的父提交与目标基线或 PR 头不匹配")
    if result != head and _git(ctx, "rev-parse", f"{result}^{{tree}}") != _git(ctx, "rev-parse", f"{head}^{{tree}}"):
        raise GateRejected("拟合并树与基于当前目标分支更新后的 PR 树不一致")
    if (_git(ctx, "rev-parse", "HEAD").strip() != result
            or _git(ctx, "status", "--porcelain", "--untracked-files=all")
            or _git(ctx, "ls-files", "--others", "--ignored", "--exclude-standard")):
        raise GateRejected("请在拟合并提交的干净隔离检出中执行检查")

    candidate = {"repository": config["repository"], "target": args.target, "base": base, "commit": reviewed}
    changed = _changed_paths(ctx, base, result)
    if not changed or not args.work_item or len(args.work_item) != len(set(args.work_item)):
        raise GateRejected("必须声明无重复项的工作项和非空候选差异")
    allowed: list[str] = []
    status_paths: set[str] = set()
    evidence_paths: set[str] = set()
    sensitive_paths = ctx.team.get("paths", {}).get("sensitive", [])
    force_security = any(match_any(path, sensitive_paths) for path in changed)
    for work_id in args.work_item:
        directory = _work_dir(ctx, work_id)
        meta_path = directory / "meta.toml"
        status_path = directory / "status.md"
        if meta_path.is_file():
            _checked_blob(ctx, result, meta_path)
            status_paths.add(meta_path.relative_to(ctx.repo_root).as_posix())
            status = load_toml_file(meta_path)
            if status_path.is_file():
                _checked_blob(ctx, result, status_path)
                status_paths.add(status_path.relative_to(ctx.repo_root).as_posix())
        else:
            _checked_blob(ctx, result, status_path)
            status_paths.add(status_path.relative_to(ctx.repo_root).as_posix())
            status, _ = ctx.load_status(directory)
        scope = status.get("merge_scope", [])
        if status.get("id") != work_id or status.get("type") != work_id.split("-")[0].lower():
            raise GateRejected(f"{work_id} 的状态文件与工作项不匹配")
        if status.get("tier") not in ("S", "M", "L") or type(status.get("sensitive")) is not bool:
            raise GateRejected(f"{work_id} 的 tier 或 sensitive 字段非法")
        if (not isinstance(scope, list) or not scope or
                any(not isinstance(value, str) or not value or "\\" in value
                    or set(value.split("/")) & {"", ".", ".."} for value in scope)):
            raise GateRejected(f"{work_id} 缺少合法的 merge_scope 相对路径范围")
        prefix = directory.relative_to(ctx.repo_root).as_posix() + "/"
        if not any(path.startswith(prefix) or match_any(path, scope) for path in changed):
            raise GateRejected(f"{work_id} 在当前候选中没有对应的变更")
        allowed.extend(scope)
        for report in _REPORTS:
            if report == "security" and not (force_security or is_artifact_applicable(report, status, ctx.contracts)):
                continue
            evidence_paths.update(_read_report(ctx, directory, report, work_id, candidate, result))
            report_status = {**status, "sensitive": status["sensitive"] or force_security}
            check = evaluate_requirement(ctx, directory, report_status, f"artifact_valid:{report}")
            if check.status != "pass":
                raise GateRejected(f"{work_id} {report}: {check.detail}")
        for _, artifact in collect_work_item_artifacts(directory, ctx.contracts):
            if artifact.resolve() != artifact:
                raise GateRejected(f"{work_id} 的制品不能通过符号链接引用: {artifact.name}")
        for requirement in ("findings_closed:blocker,major", "findings_linked"):
            check = evaluate_requirement(ctx, directory, status, requirement)
            if check.status != "pass":
                raise GateRejected(f"{work_id}: {check.detail}")

    outside_scope = sorted(path for path in changed - status_paths - evidence_paths if not match_any(path, allowed))
    if outside_scope:
        raise GateRejected(f"超出工作项批准范围: {', '.join(outside_scope)}")
    unreviewed = sorted(_changed_paths(ctx, reviewed, result) - evidence_paths)
    if unreviewed:
        raise GateRejected(f"候选在审查后发生变更: {', '.join(unreviewed)}")
    return {**candidate, "head": head, "result": result, "work_items": args.work_item}


def _json_file(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GateRejected(f"无法读取执行记录 {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise GateRejected(f"执行记录必须是 JSON 对象: {path}")
    return data


def _release_artifacts(value: Any) -> dict[str, str]:
    if (not isinstance(value, dict) or not value or
            any(not key.strip() or not isinstance(digest, str) or not _DIGEST.fullmatch(digest)
                for key, digest in value.items())):
        raise GateRejected("产物清单必须包含名称和不可变的 sha256 摘要")
    return value


def _planned_artifacts(entries: Any) -> dict[str, str]:
    if not isinstance(entries, list):
        raise GateRejected("release.md 缺少 release_artifacts 清单")
    artifacts = {}
    for entry in entries:
        if not isinstance(entry, dict) or entry.keys() != {"name", "digest"}:
            raise GateRejected("每个 release_artifacts 条目须包含 name 和 digest")
        name = entry["name"]
        if not isinstance(name, str) or name in artifacts:
            raise GateRejected("release_artifacts 名称无效或重复")
        artifacts[name] = entry["digest"]
    return _release_artifacts(artifacts)


def _verify_release(ctx: AppContext, args: Any) -> dict[str, Any]:
    config = execution_gate_config(ctx.team)
    if args.target not in config.get("production_targets", []):
        raise GateRejected(f"目标未配置强制生产门禁: {args.target}")
    if not args.version.strip() or not args.deployment_id.strip():
        raise GateRejected("发布版本和受控部署运行 ID 不能为空")
    directory = _work_dir(ctx, args.work_item)
    file_path = directory / "release.md"
    record_commit = _commit(ctx, args.record_commit)
    protected = _ref(ctx, config["release_source_ref"])
    _require_ancestor(ctx, record_commit, protected)
    record_blob = _checked_blob(ctx, record_commit, file_path)
    header, _ = parse_front_matter(file_path.read_text(encoding="utf-8"))
    if (header.get("work_item") != args.work_item or header.get("artifact") != "release"
            or header.get("author_role") != "devops" or header.get("status") != "approved"):
        raise GateRejected("release.md 的工作项、责任角色或批准状态不匹配")
    checks, ok = validate_artifact_file(ctx, directory, "release", file_path)
    if not ok:
        raise GateRejected("发布单校验失败: " + "，".join(item.format_line().strip() for item in checks
                                                      if item.status == "fail"))
    plan = header.get("deployment")
    if not isinstance(plan, dict):
        raise GateRejected("release.md 缺少 deployment 发布对象")
    source = _commit(ctx, plan.get("source"))
    _require_ancestor(ctx, source, record_commit)
    build_id = plan.get("build_id")
    if not isinstance(build_id, str) or not build_id.strip():
        raise GateRejected("release.md 缺少可信构建运行 ID")
    artifacts = _planned_artifacts(header.get("release_artifacts"))
    expected_plan = {
        "repository": config["repository"], "source": source, "build_id": build_id,
        "version": args.version, "target": args.target,
    }
    if plan != expected_plan:
        raise GateRejected("发布版本、目标或仓库与 release.md 不匹配")
    deployment = {**expected_plan, "artifacts": artifacts}
    build = {key: deployment[key] for key in ("repository", "source", "build_id", "artifacts")}
    for receipt in (args.build_receipt, args.approval_receipt, args.actual_artifacts):
        if receipt and receipt.resolve().is_relative_to(ctx.repo_root):
            raise GateRejected("执行记录必须由受控入口提供，并存放于候选工作区之外")
    if _json_file(args.build_receipt) != build:
        raise GateRejected("可信构建记录与发布单不匹配")
    approval = {**deployment, "deployment_id": args.deployment_id, "work_item": args.work_item,
                "release_blob": record_blob, "record_commit": record_commit, "decision": "approved"}
    if _json_file(args.approval_receipt) != approval:
        raise GateRejected("平台审批与本次部署运行或发布对象不匹配")
    if args.actual_artifacts:
        actual = _release_artifacts(_json_file(args.actual_artifacts))
    else:
        actual = {}
        for name, filename in args.artifact_file:
            if name in actual:
                raise GateRejected(f"重复的实际部署产物: {name}")
            with Path(filename).open("rb") as stream:
                actual[name] = "sha256:" + hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != artifacts:
        raise GateRejected("实际部署产物摘要与获批清单不一致")
    return approval


def _verify(ctx: AppContext, args: Any, label: str, check: Any) -> int:
    try:
        policy = args.policy.resolve()
        if policy.is_relative_to(ctx.repo_root):
            raise GateRejected("可信策略必须由执行入口提供，并存放于候选工作区之外")
        policy_data = load_toml_file(policy)
        ctx = AppContext(kit_root=ctx.kit_root, repo_root=ctx.repo_root,
                         json_output=ctx.json_output, _team=policy_data)
        result = check(ctx, args)
    except (UsageError, FrontMatterError, GitError, OSError, ValueError) as exc:
        ctx.emit(f"✗ {label}: {exc}", {"ok": False, "error": str(exc)})
        return 1
    ctx.emit(f"✓ {label}通过", {"ok": True, **result})
    return 0


def cmd_verify_merge(ctx: AppContext, args: Any) -> int:
    return _verify(ctx, args, "合并候选门禁", _verify_merge)


def cmd_verify_release(ctx: AppContext, args: Any) -> int:
    return _verify(ctx, args, "生产产物门禁", _verify_release)
