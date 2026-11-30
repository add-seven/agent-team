"""测试公共辅助：构建隔离的临时 git 仓库与最小 fixture 模板。"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

FRAMEWORK_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = FRAMEWORK_ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import agentteam  # noqa: E402


def run_cli(argv: list[str], env_extra: dict[str, str] | None = None) -> tuple[int, str, str]:
    """在当前进程内运行 agentteam CLI，返回 (exit_code, stdout, stderr)。"""
    old_env = os.environ.copy()
    os.environ["AGENT_TEAM_NO_GITLEAKS"] = "1"
    if env_extra:
        os.environ.update(env_extra)
    out_buf = io.StringIO()
    err_buf = io.StringIO()
    try:
        with redirect_stdout(out_buf), redirect_stderr(err_buf):
            code = agentteam.main(argv)
    finally:
        os.environ.clear()
        os.environ.update(old_env)
    return code, out_buf.getvalue(), err_buf.getvalue()


def git(repo: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", *args],
        cwd=str(repo),
        text=True,
        capture_output=True,
        check=check,
    )


class RepoTestCase(unittest.TestCase):
    """为每个测试创建独立的临时 git 仓库，并复制最小配置文件。"""

    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.repo = Path(self._tmp.name) / "proj"
        self.repo.mkdir(parents=True)
        git(self.repo, "init", "-b", "main")
        git(self.repo, "config", "user.name", "Test Bot")
        git(self.repo, "config", "user.email", "test@example.com")

        # 复制项目配置模板
        at_dir = self.repo / ".agent-team"
        at_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(
            FRAMEWORK_ROOT / "templates" / "project" / "agent-team" / "team.toml",
            at_dir / "team.toml",
        )
        shutil.copy2(
            FRAMEWORK_ROOT / "templates" / "project" / "agent-team" / "role-scopes.toml",
            at_dir / "role-scopes.toml",
        )
        (self.repo / "README.md").write_text("# Test Repo\n", encoding="utf-8")
        git(self.repo, "add", ".")
        git(
            self.repo,
            "commit",
            "-m",
            "chore(init): initial commit\n\nWork-Item: none\nRole: human",
        )

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def commit_all(self, msg: str) -> str:
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-m", msg)
        return git(self.repo, "rev-parse", "--short", "HEAD").stdout.strip()
