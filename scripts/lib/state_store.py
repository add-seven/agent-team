"""独立 Git 状态分支与传统 worktree 状态存储抽象层（纯标准库，无工作树 Git plumbing）。"""

from __future__ import annotations

import os
import re
import subprocess
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

try:
    import fcntl
except ImportError:  # Windows fallback
    fcntl = None  # type: ignore[assignment]

from .git_utils import GitError, git_common_dir, run_git
from .toml_io import FrontMatterError, format_front_matter, parse_front_matter

VALID_STATE_MODES = ("branch", "worktree")
DEFAULT_STATE_BRANCH = "agent-team/state"
DEFAULT_STATE_REMOTE = "origin"


def _run_git_bytes(
    args: list[str],
    cwd: Path,
    stdin_bytes: bytes | None = None,
    check: bool = True,
    env_extra: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    env = None
    if env_extra:
        env = os.environ.copy()
        env.update(env_extra)
    proc = subprocess.run(
        ["git", *args],
        cwd=str(cwd),
        input=stdin_bytes,
        capture_output=True,
        env=env,
    )
    if check and proc.returncode != 0:
        err = (proc.stderr or proc.stdout).decode("utf-8", errors="replace").strip()
        raise GitError(f"git {' '.join(args)} 失败 (exit {proc.returncode}): {err}")
    return proc


def _commit_env_defaults(repo: Path) -> dict[str, str]:
    """若仓库未配置 user.name / user.email，提供默认提交者身份避免 commit-tree 报错。"""
    extra: dict[str, str] = {}
    name_p = run_git(["config", "--get", "user.name"], cwd=repo, check=False)
    email_p = run_git(["config", "--get", "user.email"], cwd=repo, check=False)
    if name_p.returncode != 0 or not name_p.stdout.strip():
        extra["GIT_AUTHOR_NAME"] = "agent-team"
        extra["GIT_COMMITTER_NAME"] = "agent-team"
    if email_p.returncode != 0 or not email_p.stdout.strip():
        extra["GIT_AUTHOR_EMAIL"] = "agent-team@local"
        extra["GIT_COMMITTER_EMAIL"] = "agent-team@local"
    return extra


@contextmanager
def _state_lock(repo: Path) -> Iterator[None]:
    """跨 worktree 排他文件锁，防止多 Agent / 多进程并发更新状态分支引用。"""
    common = git_common_dir(repo)
    lock_dir = common / "agent-team"
    lock_dir.mkdir(parents=True, exist_ok=True)
    lock_path = lock_dir / "state.lock"
    with lock_path.open("a+b") as fh:
        if fcntl is not None:
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            if fcntl is not None:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)


def _parse_ls_tree_z(raw: bytes) -> dict[str, tuple[str, str]]:
    """解析 `git ls-tree -r -z` 输出，返回 {path: (mode, oid)}（仅 blob）。"""
    result: dict[str, tuple[str, str]] = {}
    if not raw:
        return result
    for entry in raw.split(b"\x00"):
        if not entry or b"\t" not in entry:
            continue
        meta_b, path_b = entry.split(b"\t", 1)
        parts = meta_b.decode("ascii", errors="replace").split()
        if len(parts) == 3 and parts[1] == "blob":
            path_str = path_b.decode("utf-8", errors="replace")
            result[path_str] = (parts[0], parts[2])
    return result


def _batch_cat_blobs(repo: Path, oids: list[str]) -> dict[str, str]:
    """使用单次 `git cat-file --batch` 管道批量读取所有 blob 文本内容。"""
    if not oids:
        return {}
    unique_oids = list(dict.fromkeys(oids))
    stdin_data = ("\n".join(unique_oids) + "\n").encode("ascii")
    proc = _run_git_bytes(["cat-file", "--batch"], cwd=repo, stdin_bytes=stdin_data, check=True)
    buf = proc.stdout
    pos = 0
    total = len(buf)
    out: dict[str, str] = {}
    while pos < total:
        nl = buf.find(b"\n", pos)
        if nl < 0:
            break
        header = buf[pos:nl].decode("ascii", errors="replace").strip()
        pos = nl + 1
        parts = header.split()
        if len(parts) < 2:
            continue
        oid = parts[0]
        if parts[1] == "missing" or len(parts) < 3:
            continue
        size = int(parts[2])
        content = buf[pos:pos + size].decode("utf-8", errors="replace")
        out[oid] = content
        pos += size + 1  # 跳过尾随换行
    return out


def _build_tree_recursive(repo: Path, entries: dict[str, tuple[str, str]]) -> str:
    """从扁平 {rel_path: (mode, blob_oid)} 递归调用 `git mktree` 生成顶层 tree OID。"""
    root: dict[str, Any] = {}
    for rel_path, val in entries.items():
        parts = [p for p in rel_path.strip("/").split("/") if p]
        if not parts:
            continue
        cur = root
        for part in parts[:-1]:
            nxt = cur.get(part)
            if not isinstance(nxt, dict):
                nxt = {}
                cur[part] = nxt
            cur = nxt
        cur[parts[-1]] = val

    def _emit_dir(node: dict[str, Any]) -> str:
        lines: list[bytes] = []
        for name in sorted(node.keys()):
            val = node[name]
            if isinstance(val, dict):
                sub_oid = _emit_dir(val)
                lines.append(f"040000 tree {sub_oid}\t{name}\n".encode("utf-8"))
            else:
                mode, oid = val
                lines.append(f"{mode} blob {oid}\t{name}\n".encode("utf-8"))
        proc = _run_git_bytes(["mktree"], cwd=repo, stdin_bytes=b"".join(lines), check=True)
        return proc.stdout.decode("ascii").strip()

    return _emit_dir(root)


class BaseStateStore:
    """状态存储抽象基类。"""

    mode: str = "worktree"
    branch: str = DEFAULT_STATE_BRANCH
    remote: str = DEFAULT_STATE_REMOTE

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root

    def is_initialized(self) -> bool:
        return True

    def ensure_initialized(self) -> str:
        return ""

    def list_items(self) -> list[dict[str, Any]]:
        raise NotImplementedError

    def find_item(self, work_id: str) -> dict[str, Any] | None:
        for it in self.list_items():
            if it["id"] == work_id:
                return it
        return None

    def load_status(self, work_id: str) -> tuple[dict[str, Any], str, str] | None:
        it = self.find_item(work_id)
        if not it:
            return None
        return it["status_data"], it["status_body"], it["dir_name"]

    def save_status(
        self,
        work_id: str,
        dir_name: str,
        status_data: dict[str, Any],
        status_body: str,
        message: str,
    ) -> str:
        raise NotImplementedError

    def create_work_item_state(
        self,
        work_id: str,
        dir_name: str,
        status_text: str,
        ledger_text: str,
        message: str,
    ) -> None:
        raise NotImplementedError

    def load_gate(self, work_id: str, dir_name: str, gate_id: str) -> tuple[dict[str, Any], str] | None:
        raise NotImplementedError

    def save_gate(
        self,
        work_id: str,
        dir_name: str,
        gate_id: str,
        header: dict[str, Any],
        body: str,
        message: str,
    ) -> str:
        raise NotImplementedError

    def list_gates(self, work_id: str, dir_name: str) -> list[tuple[str, dict[str, Any], str]]:
        raise NotImplementedError

    def load_ledger(self, work_id: str, dir_name: str) -> str | None:
        raise NotImplementedError

    def save_ledger(
        self,
        work_id: str,
        dir_name: str,
        content: str,
        message: str,
    ) -> str:
        raise NotImplementedError

    def read_raw_file(self, dir_name: str, rel_file: str) -> str | None:
        raise NotImplementedError


class WorktreeStateStore(BaseStateStore):
    """传统 worktree 模式：状态文件直接读写于当前工作树 docs/work/<ID>-<slug>/。"""

    mode = "worktree"

    def _work_root(self) -> Path:
        return self.repo_root / "docs" / "work"

    def list_items(self) -> list[dict[str, Any]]:
        wroot = self._work_root()
        if not wroot.is_dir():
            return []
        items: list[dict[str, Any]] = []
        for p in sorted(wroot.iterdir()):
            sp = p / "status.md"
            if not p.is_dir() or not sp.is_file():
                continue
            try:
                sdata, sbody = parse_front_matter(sp.read_text(encoding="utf-8"))
            except FrontMatterError:
                continue
            wid = str(sdata.get("id", "")).strip()
            if not wid:
                continue
            items.append({
                "id": wid,
                "slug": str(sdata.get("slug", "")),
                "dir_name": p.name,
                "status_data": sdata,
                "status_body": sbody,
            })
        return items

    def save_status(
        self,
        work_id: str,
        dir_name: str,
        status_data: dict[str, Any],
        status_body: str,
        message: str,
    ) -> str:
        dest = self._work_root() / dir_name / "status.md"
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(format_front_matter(status_data, status_body), encoding="utf-8")
        return dest.relative_to(self.repo_root).as_posix()

    def create_work_item_state(
        self,
        work_id: str,
        dir_name: str,
        status_text: str,
        ledger_text: str,
        message: str,
    ) -> None:
        wdir = self._work_root() / dir_name
        wdir.mkdir(parents=True, exist_ok=True)
        (wdir / "status.md").write_text(status_text, encoding="utf-8")
        (wdir / "ledger.md").write_text(ledger_text, encoding="utf-8")

    def load_gate(self, work_id: str, dir_name: str, gate_id: str) -> tuple[dict[str, Any], str] | None:
        gp = self._work_root() / dir_name / "gates" / f"{gate_id}.md"
        if not gp.is_file():
            return None
        return parse_front_matter(gp.read_text(encoding="utf-8"))

    def save_gate(
        self,
        work_id: str,
        dir_name: str,
        gate_id: str,
        header: dict[str, Any],
        body: str,
        message: str,
    ) -> str:
        gp = self._work_root() / dir_name / "gates" / f"{gate_id}.md"
        gp.parent.mkdir(parents=True, exist_ok=True)
        gp.write_text(format_front_matter(header, body), encoding="utf-8")
        return gp.relative_to(self.repo_root).as_posix()

    def list_gates(self, work_id: str, dir_name: str) -> list[tuple[str, dict[str, Any], str]]:
        gdir = self._work_root() / dir_name / "gates"
        if not gdir.is_dir():
            return []
        out: list[tuple[str, dict[str, Any], str]] = []
        for gp in sorted(gdir.glob("*.md")):
            try:
                gh, gb = parse_front_matter(gp.read_text(encoding="utf-8"))
                out.append((gp.stem, gh, gb))
            except FrontMatterError:
                pass
        return out

    def load_ledger(self, work_id: str, dir_name: str) -> str | None:
        lp = self._work_root() / dir_name / "ledger.md"
        return lp.read_text(encoding="utf-8") if lp.is_file() else None

    def save_ledger(
        self,
        work_id: str,
        dir_name: str,
        content: str,
        message: str,
    ) -> str:
        lp = self._work_root() / dir_name / "ledger.md"
        lp.parent.mkdir(parents=True, exist_ok=True)
        lp.write_text(content, encoding="utf-8")
        return lp.relative_to(self.repo_root).as_posix()

    def read_raw_file(self, dir_name: str, rel_file: str) -> str | None:
        p = self._work_root() / dir_name / rel_file
        return p.read_text(encoding="utf-8") if p.is_file() else None


class BranchStateStore(BaseStateStore):
    """独立 Git 孤立分支状态存储（默认 refs/heads/agent-team/state），无工作树直接读写。"""

    mode = "branch"

    def __init__(
        self,
        repo_root: Path,
        branch: str = DEFAULT_STATE_BRANCH,
        remote: str = DEFAULT_STATE_REMOTE,
    ) -> None:
        super().__init__(repo_root)
        self.branch = branch or DEFAULT_STATE_BRANCH
        self.remote = remote or DEFAULT_STATE_REMOTE

    @property
    def ref(self) -> str:
        return f"refs/heads/{self.branch}"

    def head_commit(self) -> str | None:
        proc = run_git(["show-ref", "--verify", "--hash", self.ref], cwd=self.repo_root, check=False)
        if proc.returncode != 0:
            return None
        val = proc.stdout.strip()
        return val if val else None

    def is_initialized(self) -> bool:
        return self.head_commit() is not None

    def _create_initial_commit_unlocked(self) -> str:
        existing = self.head_commit()
        if existing:
            return existing
        readme = (
            "# agent-team 状态分支\n\n"
            "本分支由 `agent-team` 自动维护，作为所有工作项的全局唯一状态真相源。\n"
            "存储内容：`work/<ID>-<slug>/status.md`、`gates/*.md`、`ledger.md`。\n"
            "请勿直接手工检出修改；请使用 `agentteam transition` / `gate` / `state` 命令操作。\n"
        )
        blob_oid = _run_git_bytes(
            ["hash-object", "-w", "--stdin"],
            cwd=self.repo_root,
            stdin_bytes=readme.encode("utf-8"),
            check=True,
        ).stdout.decode("ascii").strip()
        tree_oid = _build_tree_recursive(self.repo_root, {"README.md": ("100644", blob_oid)})
        msg = "chore(state): initialize agent-team state branch\n\nWork-Item: none\nRole: cto"
        commit_oid = _run_git_bytes(
            ["commit-tree", tree_oid, "-m", msg],
            cwd=self.repo_root,
            check=True,
            env_extra=_commit_env_defaults(self.repo_root),
        ).stdout.decode("ascii").strip()
        # CAS 创建（期望原 ref 不存在）
        run_git(["update-ref", self.ref, commit_oid, ""], cwd=self.repo_root, check=True)
        return commit_oid

    def ensure_initialized(self) -> str:
        existing = self.head_commit()
        if existing:
            return existing
        with _state_lock(self.repo_root):
            return self._create_initial_commit_unlocked()

    def read_all_files(self) -> dict[str, str]:
        """单次管道批量读取状态分支内的全部文件内容。"""
        commit = self.head_commit()
        if not commit:
            return {}
        ls_proc = _run_git_bytes(["ls-tree", "-r", "-z", commit], cwd=self.repo_root, check=True)
        entries = _parse_ls_tree_z(ls_proc.stdout)
        if not entries:
            return {}
        blobs = _batch_cat_blobs(self.repo_root, [oid for _m, oid in entries.values()])
        return {path: blobs[oid] for path, (_m, oid) in entries.items() if oid in blobs}

    def commit_files(self, updates: dict[str, str | None], message: str) -> str:
        """原子提交多个文件变更到状态分支（值为 None 表示删除）。"""
        with _state_lock(self.repo_root):
            parent = self._create_initial_commit_unlocked()
            old_tree = run_git(["rev-parse", f"{parent}^{{tree}}"], cwd=self.repo_root, check=True).stdout.strip()
            ls_proc = _run_git_bytes(["ls-tree", "-r", "-z", parent], cwd=self.repo_root, check=True)
            entries = _parse_ls_tree_z(ls_proc.stdout)

            for raw_path, content in updates.items():
                rel = raw_path.strip("/")
                if not rel:
                    continue
                if content is None:
                    entries.pop(rel, None)
                else:
                    blob_oid = _run_git_bytes(
                        ["hash-object", "-w", "--stdin"],
                        cwd=self.repo_root,
                        stdin_bytes=content.encode("utf-8"),
                        check=True,
                    ).stdout.decode("ascii").strip()
                    entries[rel] = ("100644", blob_oid)

            new_tree = _build_tree_recursive(self.repo_root, entries)
            if new_tree == old_tree:
                return parent

            commit_oid = _run_git_bytes(
                ["commit-tree", new_tree, "-p", parent, "-m", message],
                cwd=self.repo_root,
                check=True,
                env_extra=_commit_env_defaults(self.repo_root),
            ).stdout.decode("ascii").strip()
            run_git(["update-ref", self.ref, commit_oid, parent], cwd=self.repo_root, check=True)
            return commit_oid

    def read_work_item_files(self, work_id: str) -> tuple[str, dict[str, str]] | None:
        """Read one canonical work item at a pinned commit, without opening sibling blobs."""
        if not re.fullmatch(r"(?:REQ|BUG|DEBT|INC)-[0-9]{4}", work_id):
            return None
        commit = self.head_commit()
        if not commit:
            return None
        root = _run_git_bytes(["ls-tree", "-z", "--name-only", f"{commit}:work"],
                              cwd=self.repo_root, check=False)
        if root.returncode:
            return None
        names = root.stdout.decode("utf-8", errors="replace").split("\x00")
        prefix = work_id + "-"
        matches = [name for name in names if name == work_id or name.startswith(prefix)]
        if len(matches) != 1:
            return None  # Preserve existing fallback for noncanonical or ambiguous history.
        directory = matches[0]
        path = f"work/{directory}"
        tree = _run_git_bytes(["ls-tree", "-r", "-z", f"{commit}:{path}"],
                              cwd=self.repo_root, check=False)
        if tree.returncode:
            return None
        entries = _parse_ls_tree_z(tree.stdout)
        if "status.md" not in entries:
            return None
        blobs = _batch_cat_blobs(self.repo_root, [oid for _, oid in entries.values()])
        return directory, {name: blobs[oid] for name, (_, oid) in entries.items() if oid in blobs}

    def read_raw_file(self, dir_name: str, rel_file: str) -> str | None:
        commit = self.head_commit()
        if not commit:
            return None
        path = f"work/{dir_name}/{rel_file.lstrip('/')}"
        proc = run_git(["show", f"{commit}:{path}"], cwd=self.repo_root, check=False)
        if proc.returncode != 0:
            return None
        return proc.stdout

    def list_items(self) -> list[dict[str, Any]]:
        all_files = self.read_all_files()
        items: list[dict[str, Any]] = []
        for path in sorted(all_files.keys()):
            if not path.startswith("work/") or not path.endswith("/status.md"):
                continue
            parts = path.split("/")
            if len(parts) != 3:
                continue
            dir_name = parts[1]
            try:
                sdata, sbody = parse_front_matter(all_files[path])
            except FrontMatterError:
                continue
            wid = str(sdata.get("id", "")).strip()
            if not wid:
                continue
            items.append({
                "id": wid,
                "slug": str(sdata.get("slug", "")),
                "dir_name": dir_name,
                "status_data": sdata,
                "status_body": sbody,
            })
        return items

    def save_status(
        self,
        work_id: str,
        dir_name: str,
        status_data: dict[str, Any],
        status_body: str,
        message: str,
    ) -> str:
        rel = f"work/{dir_name}/status.md"
        self.commit_files({rel: format_front_matter(status_data, status_body)}, message)
        return f"{self.branch}:{rel}"

    def create_work_item_state(
        self,
        work_id: str,
        dir_name: str,
        status_text: str,
        ledger_text: str,
        message: str,
    ) -> None:
        self.commit_files(
            {
                f"work/{dir_name}/status.md": status_text,
                f"work/{dir_name}/ledger.md": ledger_text,
            },
            message,
        )

    def load_gate(self, work_id: str, dir_name: str, gate_id: str) -> tuple[dict[str, Any], str] | None:
        raw = self.read_raw_file(dir_name, f"gates/{gate_id}.md")
        if raw is None:
            return None
        return parse_front_matter(raw)

    def save_gate(
        self,
        work_id: str,
        dir_name: str,
        gate_id: str,
        header: dict[str, Any],
        body: str,
        message: str,
    ) -> str:
        rel = f"work/{dir_name}/gates/{gate_id}.md"
        self.commit_files({rel: format_front_matter(header, body)}, message)
        return f"{self.branch}:{rel}"

    def list_gates(self, work_id: str, dir_name: str) -> list[tuple[str, dict[str, Any], str]]:
        all_files = self.read_all_files()
        prefix = f"work/{dir_name}/gates/"
        out: list[tuple[str, dict[str, Any], str]] = []
        for path in sorted(all_files.keys()):
            if path.startswith(prefix) and path.endswith(".md"):
                gid = Path(path).stem
                try:
                    gh, gb = parse_front_matter(all_files[path])
                    out.append((gid, gh, gb))
                except FrontMatterError:
                    pass
        return out

    def load_ledger(self, work_id: str, dir_name: str) -> str | None:
        return self.read_raw_file(dir_name, "ledger.md")

    def save_ledger(
        self,
        work_id: str,
        dir_name: str,
        content: str,
        message: str,
    ) -> str:
        rel = f"work/{dir_name}/ledger.md"
        self.commit_files({rel: content}, message)
        return f"{self.branch}:{rel}"

    def history_log(self, work_id: str | None = None, limit: int = 20) -> list[dict[str, str]]:
        commit = self.head_commit()
        if not commit:
            return []
        cmd = ["log", f"-n{limit}", "--format=%h%x1f%aI%x1f%an%x1f%s", commit]
        if work_id:
            item = self.find_item(work_id)
            if item:
                cmd.extend(["--", f"work/{item['dir_name']}"])
        proc = run_git(cmd, cwd=self.repo_root, check=False)
        if proc.returncode != 0:
            return []
        rows: list[dict[str, str]] = []
        for line in proc.stdout.splitlines():
            parts = line.split("\x1f")
            if len(parts) == 4:
                rows.append({"sha": parts[0], "at": parts[1], "author": parts[2], "subject": parts[3]})
        return rows

    def pull_remote(self, remote: str | None = None) -> tuple[bool, str]:
        """从远端拉取并快进更新本地状态分支。"""
        rem = remote or self.remote
        remote_ref = f"refs/remotes/{rem}/{self.branch}"
        proc = run_git(["fetch", rem, f"{self.ref}:{remote_ref}"], cwd=self.repo_root, check=False)
        if proc.returncode != 0:
            return False, f"拉取远端 {rem}/{self.branch} 失败: {proc.stderr.strip() or proc.stdout.strip()}"

        rem_sha = run_git(["show-ref", "--verify", "--hash", remote_ref], cwd=self.repo_root, check=True).stdout.strip()
        with _state_lock(self.repo_root):
            loc_sha = self.head_commit()
            if loc_sha is None:
                run_git(["update-ref", self.ref, rem_sha, ""], cwd=self.repo_root, check=True)
                return True, f"已创建本地状态分支 {self.branch} -> {rem_sha[:7]}"
            if loc_sha == rem_sha:
                return True, f"状态分支 {self.branch} 已是最新 ({loc_sha[:7]})"
            # 检查是否可快进
            anc_loc = run_git(["merge-base", "--is-ancestor", loc_sha, rem_sha], cwd=self.repo_root, check=False)
            if anc_loc.returncode == 0:
                run_git(["update-ref", self.ref, rem_sha, loc_sha], cwd=self.repo_root, check=True)
                return True, f"已快进更新 {self.branch}: {loc_sha[:7]} -> {rem_sha[:7]}"
            anc_rem = run_git(["merge-base", "--is-ancestor", rem_sha, loc_sha], cwd=self.repo_root, check=False)
            if anc_rem.returncode == 0:
                return True, f"本地 {self.branch} ({loc_sha[:7]}) 领先于远端 ({rem_sha[:7]})，可执行 agentteam state push"
            return False, (
                f"状态分支 {self.branch} 与远端发生分叉（本地 {loc_sha[:7]}，远端 {rem_sha[:7]}），"
                f"请先核对后处理分叉（可先 agentteam state log 检查变更）"
            )

    def push_remote(self, remote: str | None = None) -> tuple[bool, str]:
        """推送本地状态分支到远端。"""
        rem = remote or self.remote
        if not self.is_initialized():
            return False, f"本地状态分支 {self.branch} 尚未初始化"
        proc = run_git(["push", rem, f"{self.ref}:{self.ref}"], cwd=self.repo_root, check=False)
        if proc.returncode != 0:
            return False, f"推送 {self.branch} 到 {rem} 失败: {proc.stderr.strip() or proc.stdout.strip()}"
        return True, f"已推送状态分支 {self.branch} 到 {rem}"
