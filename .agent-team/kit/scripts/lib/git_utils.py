"""Git 命令封装。"""

from __future__ import annotations

import subprocess
from pathlib import Path


class GitError(RuntimeError):
    """Git 命令执行失败。"""


def run_git(
    args: list[str],
    cwd: Path | str | None = None,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    """执行 git 命令并返回 CompletedProcess。"""
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd) if cwd is not None else None,
        text=True,
        capture_output=True,
    )
    if check and proc.returncode != 0:
        err = proc.stderr.strip() or proc.stdout.strip()
        raise GitError(f"git {' '.join(args)} 失败 (exit {proc.returncode}): {err}")
    return proc


def find_repo_root(start: Path | str | None = None) -> Path:
    """查找当前目录对应的 git 仓库根目录。"""
    proc = run_git(["rev-parse", "--show-toplevel"], cwd=start, check=True)
    return Path(proc.stdout.strip()).resolve()


def file_short_hash(repo: Path, rel_path: str) -> str | None:
    """获取文件最后一次提交的短 hash；若未提交则返回 None。"""
    proc = run_git(["log", "-1", "--format=%h", "--", rel_path], cwd=repo, check=False)
    if proc.returncode != 0:
        return None
    val = proc.stdout.strip()
    return val if val else None


def file_short_hash_at_rev(repo: Path, rev: str, rel_path: str) -> str | None:
    """获取指定分支/提交中文件最后一次提交的短 hash；若不存在则返回 None。"""
    proc = run_git(["log", "-1", "--format=%h", rev, "--", rel_path], cwd=repo, check=False)
    if proc.returncode != 0:
        return None
    val = proc.stdout.strip()
    return val if val else None


def git_common_dir(repo: Path) -> Path:
    """返回所有 worktree 共享的公共 .git 目录绝对路径。"""
    proc = run_git(["rev-parse", "--git-common-dir"], cwd=repo, check=True)
    raw = Path(proc.stdout.strip())
    return raw.resolve() if raw.is_absolute() else (repo / raw).resolve()


def file_is_dirty(repo: Path, rel_path: str) -> bool:
    """判断文件是否有未提交改动或未追踪。"""
    proc = run_git(["status", "--porcelain", "--", rel_path], cwd=repo, check=False)
    return bool(proc.stdout.strip())


def list_staged_files(repo: Path) -> list[str]:
    """返回暂存区中变更的文件列表（不含已删除文件？含全部变更以便范围检查）。"""
    proc = run_git(["diff", "--cached", "--name-only"], cwd=repo, check=True)
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def list_range_files(repo: Path, rev_range: str) -> list[str]:
    """返回提交范围内变更的文件列表。"""
    proc = run_git(["diff", "--name-only", rev_range], cwd=repo, check=True)
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def list_local_branches(repo: Path) -> list[str]:
    """列出所有本地分支名。"""
    proc = run_git(["for-each-ref", "--format=%(refname:short)", "refs/heads"], cwd=repo, check=False)
    if proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def list_tree_dirs(repo: Path, branch: str, path: str) -> list[str]:
    """列出指定分支某目录下的子目录名。"""
    proc = run_git(["ls-tree", "-d", "--name-only", branch, f"{path}/"], cwd=repo, check=False)
    if proc.returncode != 0:
        return []
    names: list[str] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if line:
            names.append(line.split("/")[-1])
    return names


def list_tree_files(repo: Path, branch: str, path: str) -> list[str]:
    """列出指定分支某目录下的文件相对路径。"""
    proc = run_git(["ls-tree", "-r", "--name-only", branch, path], cwd=repo, check=False)
    if proc.returncode != 0:
        return []
    return [line.strip() for line in proc.stdout.splitlines() if line.strip()]


def git_show_file(repo: Path, rev: str, rel_path: str) -> str | None:
    """读取指定分支/提交上的文件内容。"""
    proc = run_git(["show", f"{rev}:{rel_path}"], cwd=repo, check=False)
    if proc.returncode != 0:
        return None
    return proc.stdout


def get_config(repo: Path, key: str) -> str | None:
    """读取 git config 值。"""
    proc = run_git(["config", "--get", key], cwd=repo, check=False)
    if proc.returncode != 0:
        return None
    return proc.stdout.strip()


def set_config(repo: Path, key: str, value: str) -> None:
    """设置本地 git config 值。"""
    run_git(["config", key, value], cwd=repo, check=True)


def current_branch(repo: Path) -> str:
    """返回当前分支名；分离 HEAD 时返回短 SHA。"""
    proc = run_git(["symbolic-ref", "--short", "HEAD"], cwd=repo, check=False)
    if proc.returncode == 0 and proc.stdout.strip():
        return proc.stdout.strip()
    proc2 = run_git(["rev-parse", "--short", "HEAD"], cwd=repo, check=False)
    if proc2.returncode == 0 and proc2.stdout.strip():
        return proc2.stdout.strip()
    return ""


def list_dirty_work_files(repo: Path) -> list[str]:
    """列出 docs/work/ 下未提交或未追踪的文件相对路径。"""
    proc = run_git(["status", "--porcelain", "--", "docs/work"], cwd=repo, check=False)
    if proc.returncode != 0:
        return []
    files: list[str] = []
    for line in proc.stdout.splitlines():
        if len(line) < 4:
            continue
        path_part = line[3:].strip()
        if " -> " in path_part:
            path_part = path_part.split(" -> ", 1)[1].strip()
        path_part = path_part.strip('"')
        if path_part and path_part not in files:
            files.append(path_part)
    return sorted(files)
