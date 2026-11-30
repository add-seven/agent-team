"""Exercise the checks at local, isolated merge and deployment entry points."""

from __future__ import annotations

import hashlib
import json

from helpers import FRAMEWORK_ROOT, RepoTestCase, git, run_cli
from lib.toml_io import format_front_matter, load_toml_file, parse_front_matter


class ExecutionGatesTest(RepoTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.external = self.repo.parent
        self.policy = self.external / "trusted-team.toml"
        team_config = self.repo / ".agent-team/team.toml"
        policy = team_config.read_text()
        for original, updated in (
            ('repository = ""', 'repository = "fixture/project"'),
            ('merge_targets = []', 'merge_targets = ["main"]'),
            ('production_targets = []', 'production_targets = ["production/backend"]'),
            ('release_source_ref = ""', 'release_source_ref = "refs/heads/main"'),
        ):
            policy = policy.replace(original, updated)
        self.policy.write_text(policy, encoding="utf-8")
        self.base = self.oid()
        self.contract = load_toml_file(
            FRAMEWORK_ROOT / "workflows/contracts.toml"
        )["artifacts"]
        self.work_id = "REQ-0001"
        self.work = self.repo / "docs/work/REQ-0001-demo"

    def oid(self, ref: str = "HEAD") -> str:
        return git(self.repo, "rev-parse", ref).stdout.strip()

    def command(self, *args: str) -> tuple[int, dict]:
        code, output, error = run_cli(
            ["--repo", str(self.repo), "--json", *args, "--policy", str(self.policy)]
        )
        self.assertTrue(output, error)
        return code, json.loads(output)

    def artifact(self, kind: str, **fields: object) -> None:
        contract = self.contract[kind]
        path = self.work / contract["file"]
        path.parent.mkdir(parents=True, exist_ok=True)
        header = {
            "work_item": self.work_id, "artifact": kind, "author_role": contract["producer"],
            "status": "approved", "round": 1, "inputs": [], **fields,
        }
        body = "\n".join(f"## {section}\n\nChecked.\n" for section in contract["required_sections"])
        path.write_text(format_front_matter(header, body), encoding="utf-8")

    def candidate(self, scope: list[str], paths: list[str]) -> str:
        git(self.repo, "switch", "-c", "feature")
        code, out, err = run_cli(["--repo", str(self.repo), "new", "req", "demo", "--tier", "S", "--title", "Demo"])
        self.assertEqual(code, 0, out + err)
        status_path = self.work / "status.md"
        status, body = parse_front_matter(status_path.read_text())
        status["merge_scope"] = [*scope, "docs/work/REQ-0001-demo/ledger.md"]
        status_path.write_text(format_front_matter(status, body), encoding="utf-8")
        for relative in paths:
            path = self.repo / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("reviewed\n", encoding="utf-8")
        self.commit_all("Prepare candidate")
        return self.oid()

    def reports(self, reviewed: str, qa: bool = True, candidate_base: str | None = None) -> None:
        record = {"repository": "fixture/project", "target": "main",
                  "base": candidate_base or self.base, "commit": reviewed}
        self.artifact("review", candidate=record)
        if qa:
            log = self.work / "evidence/qa/test.log"
            log.parent.mkdir(parents=True, exist_ok=True)
            log.write_text("passed\n", encoding="utf-8")
            self.artifact("test-report", candidate=record, evidence=[
                {"cmd": "test", "exit_code": 0, "log": "evidence/qa/test.log"},
            ])
        self.commit_all("Record candidate reports")

    def merge_entry(self, reviewed: str, result: str | None = None,
                    promote: bool = False) -> tuple[int, dict]:
        head = self.oid("feature")
        result = result or head
        code, data = self.command(
            "verify-merge", "--work-item", self.work_id, "--target", "main",
            "--target-ref", "refs/heads/main", "--base", self.base, "--head", head,
            "--reviewed", reviewed, "--result", result,
        )
        if code == 0 and promote:
            git(self.repo, "update-ref", "refs/heads/main", result, self.base)
        return code, data

    def test_reviewed_candidate_and_evidence_can_merge(self) -> None:
        reviewed = self.candidate(["src/**"], ["src/app.txt"])
        self.reports(reviewed)
        git(self.repo, "switch", "--detach", self.base)
        git(self.repo, "merge", "--no-ff", "--no-edit", "feature")
        result = self.oid()
        code, data = self.merge_entry(reviewed, result, promote=True)
        self.assertEqual(code, 0, data)
        self.assertEqual(self.oid("main"), result)

    def test_new_code_after_review_blocks_merge_even_inside_scope(self) -> None:
        reviewed = self.candidate(["src/**"], ["src/app.txt"])
        self.reports(reviewed)
        (self.repo / "src/app.txt").write_text("different code\n")
        self.commit_all("Change reviewed code")
        code, data = self.merge_entry(reviewed, promote=True)
        self.assertEqual(code, 1)
        self.assertIn("候选在审查后发生变更", data["error"])
        self.assertEqual(self.oid("main"), self.base)

    def test_full_diff_uses_both_rename_paths(self) -> None:
        self.candidate(["src/**"], [])
        git(self.repo, "mv", "README.md", "docs/work/REQ-0001-demo/notes.md")
        self.commit_all("Rename out-of-scope file")
        reviewed = self.oid()
        self.reports(reviewed)
        code, data = self.merge_entry(reviewed)
        self.assertEqual(code, 1)
        self.assertIn("README.md", data["error"])
        self.assertIn("notes.md", data["error"])

    def test_missing_qa_or_changed_base_blocks(self) -> None:
        reviewed = self.candidate(["src/**"], ["src/app.txt"])
        self.reports(reviewed, qa=False)
        code, data = self.merge_entry(reviewed)
        self.assertEqual(code, 1)
        self.assertIn("test-report.md", data["error"])
        self.reports(reviewed)
        git(self.repo, "update-ref", "refs/heads/main", reviewed, self.base)
        code, data = self.merge_entry(reviewed)
        self.assertEqual(code, 1)
        self.assertIn("当前基线不匹配", data["error"])

    def test_stale_qa_and_required_security_block(self) -> None:
        reviewed = self.candidate(["src/**"], ["src/app.txt"])
        self.reports(reviewed, candidate_base=reviewed)
        code, data = self.merge_entry(reviewed)
        self.assertEqual(code, 1)
        self.assertIn("不同的候选或基线", data["error"])
        self.reports(reviewed)
        self.policy.write_text(self.policy.read_text().replace('"**/auth/**"', '"src/**"'))
        code, data = self.merge_entry(reviewed)
        self.assertEqual(code, 1)
        self.assertIn("security.md", data["error"])

    def test_candidate_checkout_cannot_supply_gate_policy(self) -> None:
        reviewed = self.candidate(["src/**"], ["src/app.txt"])
        self.reports(reviewed)
        self.policy = self.repo / ".agent-team/team.toml"
        code, data = self.merge_entry(reviewed)
        self.assertEqual(code, 1)
        self.assertIn("候选工作区之外", data["error"])

    def receipt(self, name: str, value: dict) -> str:
        location = self.external / name
        location.write_text(json.dumps(value), encoding="utf-8")
        return str(location)

    def release_inputs(self) -> tuple[list[str], dict, dict]:
        payload = self.external / "backend.tar"
        payload.write_bytes(b"approved artifact")
        plan = {
            "repository": "fixture/project", "source": self.base, "build_id": "build-1",
            "version": "1.0", "target": "production/backend",
            "artifacts": {"backend": "sha256:" + hashlib.sha256(payload.read_bytes()).hexdigest()},
        }
        self.artifact("release", deployment={key: value for key, value in plan.items() if key != "artifacts"},
                      release_artifacts=[{"name": name, "digest": digest}
                                         for name, digest in plan["artifacts"].items()])
        self.commit_all("Commit release plan on protected branch")
        record_commit = self.oid()
        blob = self.oid("HEAD:docs/work/REQ-0001-demo/release.md")
        approval = {
            **plan, "work_item": self.work_id, "deployment_id": "deploy-1",
            "release_blob": blob, "record_commit": record_commit, "decision": "approved",
        }
        build = {key: plan[key] for key in ("repository", "source", "build_id", "artifacts")}
        return [
            "verify-release", "--work-item", self.work_id, "--target", plan["target"],
            "--version", plan["version"], "--record-commit", record_commit,
            "--deployment-id", "deploy-1", "--build-receipt", self.receipt("build.json", build),
            "--approval-receipt", self.receipt("approval.json", approval),
            "--artifact-file", "backend", str(payload),
        ], plan, approval

    def test_wrong_artifact_never_reaches_local_deployer(self) -> None:
        args, _, _ = self.release_inputs()
        payload = self.external / "backend.tar"
        deployed = self.external / "deployed.tar"

        def deploy() -> tuple[int, dict]:
            code, data = self.command(*args)
            if code == 0:
                deployed.write_bytes(payload.read_bytes())
            return code, data

        payload.write_bytes(b"substituted artifact")
        code, data = deploy()
        self.assertEqual(code, 1)
        self.assertIn("实际部署产物摘要", data["error"])
        self.assertFalse(deployed.exists())
        payload.write_bytes(b"approved artifact")
        code, data = deploy()
        self.assertEqual(code, 0, data)
        self.assertEqual(deployed.read_bytes(), b"approved artifact")

    def test_release_requires_approval_for_this_run_and_target(self) -> None:
        args, _, approval = self.release_inputs()
        approval["deployment_id"] = "previous-run"
        self.receipt("approval.json", approval)
        code, data = self.command(*args)
        self.assertEqual(code, 1)
        self.assertIn("平台审批", data["error"])
        approval["deployment_id"] = "deploy-1"
        approval["target"] = "production/other"
        self.receipt("approval.json", approval)
        code, data = self.command(*args)
        self.assertEqual(code, 1)
        self.assertIn("平台审批", data["error"])

    def test_release_rejects_untrusted_or_missing_receipts(self) -> None:
        args, _, approval = self.release_inputs()
        receipt = self.repo / "approval.json"
        receipt.write_text(json.dumps(approval))
        args[args.index("--approval-receipt") + 1] = str(receipt)
        code, data = self.command(*args)
        self.assertEqual(code, 1)
        self.assertIn("候选工作区之外", data["error"])
        args[args.index("--approval-receipt") + 1] = str(self.external / "missing.json")
        code, data = self.command(*args)
        self.assertEqual(code, 1)
        self.assertIn("无法读取执行记录", data["error"])

    def test_release_rejects_different_build_and_modified_release_record(self) -> None:
        args, plan, _ = self.release_inputs()
        build = {key: plan[key] for key in ("repository", "source", "build_id", "artifacts")}
        self.receipt("build.json", {**build, "build_id": "different-build"})
        code, data = self.command(*args)
        self.assertEqual(code, 1)
        self.assertIn("可信构建记录", data["error"])
        self.receipt("build.json", build)
        with (self.work / "release.md").open("a", encoding="utf-8") as stream:
            stream.write("\nUnapproved change.\n")
        code, data = self.command(*args)
        self.assertEqual(code, 1)
        self.assertIn("Git 提交不一致", data["error"])
