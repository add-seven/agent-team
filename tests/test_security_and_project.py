"""权限范围、commit-msg、密钥扫描、guard、board 与钩子测试。"""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import unittest
from pathlib import Path

from helpers import FRAMEWORK_ROOT, RepoTestCase, git, run_cli


class TestSecurityAndProject(RepoTestCase):
    def test_scope_allow_and_deny(self) -> None:
        # dev 可写 src/**，但不可写 migrations 与 prd.md
        code, out, _ = run_cli([
            "--repo", str(self.repo), "scope", "--role", "dev",
            "src/auth/login.ts", "docs/work/REQ-0001-login/evidence/dev/test.log",
        ])
        self.assertEqual(code, 0, out)

        code, out, _ = run_cli([
            "--repo", str(self.repo), "scope", "--role", "dev",
            "src/db/migrations/001.sql", "docs/work/REQ-0001-login/prd.md",
        ])
        self.assertEqual(code, 1)
        self.assertIn("src/db/migrations/001.sql", out)
        self.assertIn("docs/work/REQ-0001-login/prd.md", out)

    def test_commit_msg_format_trailers_and_staged_scope(self) -> None:
        # 暂存一个 dev 允许的文件
        src_file = self.repo / "src" / "app.py"
        src_file.parent.mkdir(parents=True, exist_ok=True)
        src_file.write_text("print('hi')\n", encoding="utf-8")
        git(self.repo, "add", "src/app.py")

        msg_file = self.repo / ".git" / "COMMIT_EDITMSG"

        # 1. 格式合法 + Role=dev + 暂存文件在范围内 -> 通过
        msg_file.write_text(
            "feat(app): add hello script\n\nWork-Item: REQ-0001\nRole: dev\n",
            encoding="utf-8",
        )
        code, out, _ = run_cli(["--repo", str(self.repo), "commit-msg", str(msg_file)])
        self.assertEqual(code, 0, out)

        # 2. Role=pm 改了 src/app.py -> 越界失败
        msg_file.write_text(
            "feat(app): add hello script\n\nWork-Item: REQ-0001\nRole: pm\n",
            encoding="utf-8",
        )
        code, out, _ = run_cli(["--repo", str(self.repo), "commit-msg", str(msg_file)])
        self.assertEqual(code, 1)
        self.assertIn("越界文件", out)

        # 3. 缺 trailer / 非法首行 -> 失败
        msg_file.write_text("bad commit message\n", encoding="utf-8")
        code, out, _ = run_cli(["--repo", str(self.repo), "commit-msg", str(msg_file)])
        self.assertEqual(code, 1)
        self.assertIn("首行格式", out)
        self.assertIn("必填 trailer", out)

        # 4. Merge 提交放行
        msg_file.write_text("Merge branch 'wi/REQ-0001-login' into main\n", encoding="utf-8")
        code, out, _ = run_cli(["--repo", str(self.repo), "commit-msg", str(msg_file)])
        self.assertEqual(code, 0, out)

    def test_secrets_detection_and_allowlist(self) -> None:
        leak = self.repo / "src" / "config.py"
        leak.parent.mkdir(parents=True, exist_ok=True)
        secret_line = 'AWS_KEY = "AKIAIOSFODNN7EXAMPLE"'
        leak.write_text(secret_line + "\n", encoding="utf-8")

        code, out, _ = run_cli(["--repo", str(self.repo), "secrets", str(leak)])
        self.assertEqual(code, 1)
        self.assertIn("AWS Access Key", out)

        # 加入 secrets-allow.txt 豁免后应通过
        allow_file = self.repo / ".agent-team" / "baseline" / "secrets-allow.txt"
        allow_file.parent.mkdir(parents=True, exist_ok=True)
        h = hashlib.sha256(secret_line.strip().encode("utf-8")).hexdigest()[:16]
        allow_file.write_text(f"src/config.py:{h}\n", encoding="utf-8")

        code, out, _ = run_cli(["--repo", str(self.repo), "secrets", str(leak)])
        self.assertEqual(code, 0, out)

    def test_board_aggregation_and_security_masking(self) -> None:
        # 工作项 1：在独立分支 wi/REQ-0001-a
        run_cli([
            "--repo", str(self.repo), "new", "req", "a",
            "--title", "功能 A", "--tier", "S", "--branch",
        ])
        self.commit_all("docs(req): create REQ-0001\n\nWork-Item: REQ-0001\nRole: cto")

        # 切回 main 创建敏感 bug（待分诊）
        git(self.repo, "checkout", "main")
        run_cli([
            "--repo", str(self.repo), "new", "bug", "sqli",
            "--title", "登录接口 SQL 注入漏洞", "--tier", "M",
            "--severity", "S1", "--sensitive",
        ])

        code, out, _ = run_cli(["--repo", str(self.repo), "--json", "board", "--write"])
        self.assertEqual(code, 0, out)
        data = json.loads(out)
        self.assertEqual(data["wip"]["active"], 2)
        # 安全缺陷标题应被脱敏
        bug_actions = [a for a in data["action_needed"] if a["id"] == "BUG-0001"]
        self.assertEqual(len(bug_actions), 1)
        self.assertEqual(bug_actions[0]["title"], "安全问题（S1）")
        # 看板文件已写出
        board_md = (self.repo / "docs" / "work" / "BOARD.md").read_text(encoding="utf-8")
        self.assertIn("REQ-0001", board_md)
        self.assertIn("安全问题（S1）", board_md)
        self.assertNotIn("SQL 注入", board_md)

    def test_pre_push_hook_blocks_base_branch_and_unauthorized_role(self) -> None:
        hook = FRAMEWORK_ROOT / "templates" / "project" / "githooks" / "pre-push"
        base_env = os.environ.copy()

        # 1. 禁止推 main
        proc = subprocess.run(
            ["sh", str(hook)],
            cwd=str(self.repo),
            input="refs/heads/main 1111111 refs/heads/main 0000000\n",
            text=True,
            capture_output=True,
            env=base_env,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("受保护主干分支", proc.stderr)

        # 2. AGENT_TEAM_ROLE=dev 禁止推送任何分支
        dev_env = dict(base_env, AGENT_TEAM_ROLE="dev")
        proc = subprocess.run(
            ["sh", str(hook)],
            cwd=str(self.repo),
            input="refs/heads/wi/REQ-0001-a 1111111 refs/heads/wi/REQ-0001-a 0000000\n",
            text=True,
            capture_output=True,
            env=dev_env,
        )
        self.assertEqual(proc.returncode, 1)
        self.assertIn("push_allowed_roles", proc.stderr)

        # 3. AGENT_TEAM_ROLE=cto 推送工作项分支放行
        cto_env = dict(base_env, AGENT_TEAM_ROLE="cto")
        proc = subprocess.run(
            ["sh", str(hook)],
            cwd=str(self.repo),
            input="refs/heads/wi/REQ-0001-a 1111111 refs/heads/wi/REQ-0001-a 0000000\n",
            text=True,
            capture_output=True,
            env=cto_env,
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_init_and_guard_range(self) -> None:
        code, out, _ = run_cli(["--repo", str(self.repo), "init", "--kind", "greenfield", "--name", "demo", "--force"])
        self.assertEqual(code, 0, out)
        self.assertTrue((self.repo / ".agent-team" / "kit" / "scripts" / "agentteam.py").is_file())
        self.assertTrue((self.repo / ".githooks" / "pre-push").is_file())
        self.assertTrue((self.repo / ".github" / "workflows" / "ci.yml").is_file())

        # 先由 human 提交 init 生成的框架文件（同时验证 pre-commit 与 commit-msg 钩子放行）
        os.environ["AGENT_TEAM_NO_GITLEAKS"] = "1"
        try:
            self.commit_all("chore(init): setup agent-team\n\nWork-Item: none\nRole: human")

            # 在新分支提交一个合规的 dev 改动，guard 应通过
            base_sha = git(self.repo, "rev-parse", "HEAD").stdout.strip()
            git(self.repo, "checkout", "-b", "wi/REQ-0001-demo")
            src = self.repo / "src" / "hello.py"
            src.parent.mkdir(parents=True, exist_ok=True)
            src.write_text("x = 1\n", encoding="utf-8")
            self.commit_all("feat(demo): add hello\n\nWork-Item: REQ-0001\nRole: dev")
        finally:
            os.environ.pop("AGENT_TEAM_NO_GITLEAKS", None)

        code, out, _ = run_cli(["--repo", str(self.repo), "guard", "--range", f"{base_sha}..HEAD"])
        self.assertEqual(code, 0, out)



if __name__ == "__main__":
    unittest.main()
