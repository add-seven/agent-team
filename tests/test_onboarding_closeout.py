"""已批准且合入的存量接入工作项结项回归。"""

from __future__ import annotations

import json

from helpers import RepoTestCase, git, run_cli


class TestOnboardingCloseout(RepoTestCase):
    def setUp(self) -> None:
        super().setUp()
        team = self.repo / ".agent-team" / "team.toml"
        config = team.read_text(encoding="utf-8")
        config = config.replace('kind = "greenfield"', 'kind = "brownfield"', 1)
        team.write_text(config.replace('mode = "worktree"', 'mode = "branch"', 1), encoding="utf-8")
        git(self.repo, "add", ".agent-team/team.toml")
        git(self.repo, "commit", "-m", "chore: enable brownfield state mode")
        self.cli("state", "init")
        self.cli("new", "req", "onboarding", "--title", "已有项目接入 agent-team",
                 "--tier", "S", "--priority", "P0", "--no-ui", "--branch")
        work_path = "docs/work/REQ-0001-onboarding/meta.toml"
        git(self.repo, "add", work_path)
        git(self.repo, "commit", "-m", "chore: register onboarding candidate")

    def cli(self, *args: str, expected: int = 0) -> str:
        code, out, err = run_cli(["--repo", str(self.repo), *args])
        self.assertEqual(code, expected, out + err)
        return out

    def approve(self) -> None:
        self.cli("gate", "request", "REQ-0001", "onboarding")
        self.cli("gate", "record", "REQ-0001", "onboarding", "--decision", "approved",
                 "--approver", "Human", "--quote", "批准")

    def merge(self) -> None:
        git(self.repo, "checkout", "main")
        git(self.repo, "merge", "--no-ff", "wi/REQ-0001-onboarding", "-m", "Merge approved onboarding")

    def test_approved_onboarding_closes_after_remote_main_contains_candidate(self) -> None:
        self.approve()
        self.merge()
        git(self.repo, "remote", "add", "origin", str(self.repo))
        git(self.repo, "update-ref", "refs/remotes/origin/main", "main")
        self.cli("check", "REQ-0001", "--to", "closed")
        self.cli("transition", "REQ-0001", "closed", "--by", "cto", "--reason", "已批准且合入")
        status = json.loads(self.cli("--json", "state", "show", "REQ-0001"))["header"]
        self.assertEqual(status["state"], "closed")
        self.assertEqual(status["holder"], "none")

    def test_approved_onboarding_must_be_in_target_history(self) -> None:
        self.approve()
        out = self.cli("check", "REQ-0001", "--to", "closed", expected=1)
        self.assertIn("尚未合入目标主干", out)
        self.merge()
        git(self.repo, "remote", "add", "origin", str(self.repo))
        out = self.cli("check", "REQ-0001", "--to", "closed", expected=1)
        self.assertIn("refs/remotes/origin/main", out)

    def test_merged_onboarding_still_requires_approval(self) -> None:
        self.merge()
        self.cli("gate", "request", "REQ-0001", "onboarding")
        out = self.cli("check", "REQ-0001", "--to", "closed", expected=1)
        self.assertIn("onboarding 闸门须已批准", out)

    def test_explicit_upstream_target_overrides_origin_in_a_fork(self) -> None:
        self.approve()
        self.merge()
        for remote in ("origin", "upstream"):
            git(self.repo, "remote", "add", remote, str(self.repo))
        git(self.repo, "config", "branch.main.remote", "upstream")
        git(self.repo, "config", "branch.main.merge", "refs/heads/trunk")
        git(self.repo, "update-ref", "refs/remotes/origin/main", "main")
        git(self.repo, "update-ref", "refs/remotes/upstream/trunk", "main^1")
        out = self.cli("check", "REQ-0001", "--to", "closed", expected=1)
        self.assertIn("refs/remotes/upstream/trunk", out)
        git(self.repo, "update-ref", "refs/remotes/upstream/trunk", "main")
        self.cli("check", "REQ-0001", "--to", "closed")

    def test_annotated_closeout_tag_survives_work_branch_cleanup(self) -> None:
        self.approve()
        self.merge()
        git(self.repo, "tag", "-a", "wi/REQ-0001", "-m", "Onboarding merged")
        git(self.repo, "branch", "-d", "wi/REQ-0001-onboarding")
        self.cli("check", "REQ-0001", "--to", "closed")
        self.cli("transition", "REQ-0001", "closed", "--by", "cto", "--reason", "已批准且合入")

    def test_regular_work_item_cannot_close_via_onboarding(self) -> None:
        self.cli("new", "req", "regular", "--title", "普通工作项", "--tier", "S",
                 "--priority", "P0", "--no-ui", "--branch")
        self.cli("gate", "request", "REQ-0002", "onboarding")
        self.cli("gate", "record", "REQ-0002", "onboarding", "--decision", "approved",
                 "--approver", "Human", "--quote", "批准")
        self.cli("check", "REQ-0002", "--to", "closed", expected=1)
        self.cli("new", "bug", "bug", "--title", "普通缺陷", "--tier", "S",
                 "--priority", "P1", "--severity", "S3", "--no-ui")
        self.cli("check", "BUG-0001", "--to", "closed", expected=1)
