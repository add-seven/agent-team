"""状态机迁移（S 级全路径、失败不写入、blocked/resume）、gate request/record 与 ledger 测试。"""

from __future__ import annotations

import unittest

from helpers import FRAMEWORK_ROOT, RepoTestCase, run_cli
from lib.board_data import build_board_snapshot
from lib.context import AppContext
from lib.toml_io import format_front_matter, parse_front_matter


class TestWorkflowAndGates(RepoTestCase):
    def test_l_tier_can_close_after_merge_without_production(self) -> None:
        cli = ["--repo", str(self.repo)]
        code, out, _ = run_cli(cli + ["new", "req", "delivery", "--title", "交付验收", "--tier", "L"])
        self.assertEqual(code, 0, out)
        wdir = self.repo / "docs" / "work" / "REQ-0001-delivery"
        status_path = wdir / "status.md"
        header, body = parse_front_matter(status_path.read_text(encoding="utf-8"))
        header.update(state="merge_gate", holder="human")
        status_path.write_text(format_front_matter(header, body), encoding="utf-8")

        close = cli + ["transition", "REQ-0001", "closed", "--by", "cto", "--reason", "合并并归档"]
        code, out, _ = run_cli(close)
        self.assertEqual(code, 1, out)
        self.assertIn("缺少闸门记录 gates/merge.md", out)

        gate = wdir / "gates" / "merge.md"
        gate.parent.mkdir(exist_ok=True)
        gate.write_text(format_front_matter({
            "gate": "merge", "decision": "approved", "approver": "platform:alice",
            "quote": "PR #1 已合并", "decided_at": "2026-12-01T10:00:00+08:00",
            "artifacts": [],
        }, ""), encoding="utf-8")
        code, out, _ = run_cli(cli + ["ledger", "REQ-0001", "--write"])
        self.assertEqual(code, 0, out)
        code, out, _ = run_cli(cli + ["check", "REQ-0001", "--to", "closed"])
        self.assertEqual(code, 0, out)

        # 已有发布状态仍支持发布检查和直接结项。
        code, out, _ = run_cli(cli + [
            "transition", "REQ-0001", "releasing", "--by", "cto", "--reason", "PR 已合并",
        ])
        self.assertEqual(code, 0, out)
        code, out, _ = run_cli(cli + [
            "transition", "REQ-0001", "released", "--by", "cto", "--reason", "上线完成",
        ])
        self.assertEqual(code, 1, out)
        self.assertIn("缺少闸门记录 gates/prod.md", out)
        code, out, _ = run_cli(close)
        self.assertEqual(code, 0, out)

        snapshot = build_board_snapshot(AppContext(FRAMEWORK_ROOT, self.repo), include_checks=False)
        item = snapshot["pipeline"]["items"][0]
        self.assertEqual(item["state"], "closed")
        self.assertNotIn("release", {artifact["id"] for artifact in item["artifacts"]})
        self.assertNotIn("prod", {gate["gate"] for gate in item["gates"]})
        self.assertNotIn("released", {step["state"] for step in item["lifecycle_steps"]})

    def test_s_tier_full_lifecycle_and_blocked_resume(self) -> None:
        code, out, _ = run_cli([
            "--repo", str(self.repo), "new", "req", "fix-copy",
            "--title", "修复文案", "--tier", "S",
        ])
        self.assertEqual(code, 0, out)
        wdir = self.repo / "docs" / "work" / "REQ-0001-fix-copy"

        # 1. triaged -> implementing
        code, out, _ = run_cli([
            "--repo", str(self.repo), "transition", "REQ-0001", "implementing",
            "--by", "cto", "--reason", "S 级直接进入实现",
        ])
        self.assertEqual(code, 0, out)

        # 2. blocked 与 resume
        code, out, _ = run_cli([
            "--repo", str(self.repo), "transition", "REQ-0001", "blocked",
            "--by", "cto", "--reason", "等待文案确认",
            "--blocked-reason", "文案待确认", "--unblock-by", "human",
        ])
        self.assertEqual(code, 0, out)
        sdata, _ = parse_front_matter((wdir / "status.md").read_text(encoding="utf-8"))
        self.assertEqual(sdata["state"], "blocked")
        self.assertEqual(sdata["blocked"]["resume_to"], "implementing")

        code, out, _ = run_cli([
            "--repo", str(self.repo), "transition", "REQ-0001", "resume",
            "--by", "cto", "--reason", "文案已确认",
        ])
        self.assertEqual(code, 0, out)
        sdata, _ = parse_front_matter((wdir / "status.md").read_text(encoding="utf-8"))
        self.assertEqual(sdata["state"], "implementing")
        self.assertEqual(sdata["blocked"]["resume_to"], "")

        # 3. implementing -> verifying（缺少 impl-notes 时必须失败且不写入 status.md）
        before_status = (wdir / "status.md").read_text(encoding="utf-8")
        code, out, _ = run_cli([
            "--repo", str(self.repo), "transition", "REQ-0001", "verifying",
            "--by", "cto", "--reason", "开发完成",
        ])
        self.assertEqual(code, 1)
        self.assertEqual((wdir / "status.md").read_text(encoding="utf-8"), before_status)

        # 写入合规的 impl-notes.md + 证据
        ev_log = wdir / "evidence" / "dev" / "test.log"
        ev_log.parent.mkdir(parents=True, exist_ok=True)
        ev_log.write_text("all passed\n", encoding="utf-8")
        (wdir / "impl-notes.md").write_text(
            '+++\nwork_item = "REQ-0001"\nartifact = "impl-notes"\nauthor_role = "dev"\n'
            'status = "in_review"\nround = 1\ninputs = []\n\n'
            '[[evidence]]\ncmd = "pytest"\nexit_code = 0\nlog = "evidence/dev/test.log"\n+++\n\n'
            '## 改动摘要\n改文案\n## AC 实现映射\nAC-1\n## 偏离设计\n无\n## 自测证据\n见头部\n## 遗留事项\n无\n',
            encoding="utf-8",
        )
        code, out, _ = run_cli([
            "--repo", str(self.repo), "transition", "REQ-0001", "verifying",
            "--by", "cto", "--reason", "自测通过",
        ])
        self.assertEqual(code, 0, out)

        # 4. verifying -> merge_gate（写 review.md、test-report.md 并更新 status.verifying）
        qa_log = wdir / "evidence" / "qa" / "e2e.log"
        qa_log.parent.mkdir(parents=True, exist_ok=True)
        qa_log.write_text("e2e ok\n", encoding="utf-8")
        (wdir / "review.md").write_text(
            '+++\nwork_item = "REQ-0001"\nartifact = "review"\nauthor_role = "reviewer"\n'
            'status = "approved"\nround = 1\ninputs = []\n+++\n\n'
            '## 结论\n通过\n## 审查范围\n全部\n## 问题清单\n无\n## 检查清单结论\n全部通过\n',
            encoding="utf-8",
        )
        (wdir / "test-report.md").write_text(
            '+++\nwork_item = "REQ-0001"\nartifact = "test-report"\nauthor_role = "qa"\n'
            'status = "approved"\nround = 1\ninputs = []\n\n'
            '[[evidence]]\ncmd = "e2e"\nexit_code = 0\nlog = "evidence/qa/e2e.log"\n+++\n\n'
            '## 结论\n通过\n## 测试环境\n本地\n## AC 追溯矩阵\nAC-1 通过\n## 缺陷清单\n无\n## 未覆盖说明\n无\n',
            encoding="utf-8",
        )
        sdata, sbody = parse_front_matter((wdir / "status.md").read_text(encoding="utf-8"))
        sdata["verifying"]["review"] = "approved"
        sdata["verifying"]["qa"] = "approved"
        sdata["verifying"]["security"] = "na"
        (wdir / "status.md").write_text(format_front_matter(sdata, sbody), encoding="utf-8")
        self.commit_all("docs(verify): add review and test-report\n\nWork-Item: REQ-0001\nRole: cto")

        code, out, _ = run_cli([
            "--repo", str(self.repo), "transition", "REQ-0001", "merge_gate",
            "--by", "cto", "--reason", "审查与 QA 通过",
        ])
        self.assertEqual(code, 0, out)

        # 5. gate request merge + gate record（测试 platform: 前缀与版本变化拒绝）
        code, out, _ = run_cli(["--repo", str(self.repo), "gate", "request", "REQ-0001", "merge"])
        self.assertEqual(code, 0, out)

        # 缺少 platform: 前缀应被拒绝
        code, out, _ = run_cli([
            "--repo", str(self.repo), "gate", "record", "REQ-0001", "merge",
            "--decision", "approved", "--approver", "alice", "--quote", "LGTM",
        ])
        self.assertEqual(code, 1)
        self.assertIn("platform:", out)

        # 修改 review.md 并提交后，版本变化应被拒绝
        (wdir / "review.md").write_text(
            (wdir / "review.md").read_text(encoding="utf-8") + "\n补充说明\n",
            encoding="utf-8",
        )
        self.commit_all("docs(review): amend wording\n\nWork-Item: REQ-0001\nRole: reviewer")
        code, out, _ = run_cli([
            "--repo", str(self.repo), "gate", "record", "REQ-0001", "merge",
            "--decision", "approved", "--approver", "platform:alice", "--quote", "PR #1 approved",
        ])
        self.assertEqual(code, 1)
        self.assertIn("版本已变化", out)

        # 重新 request 再 record 应成功
        code, out, _ = run_cli(["--repo", str(self.repo), "gate", "request", "REQ-0001", "merge"])
        self.assertEqual(code, 0, out)
        code, out, _ = run_cli([
            "--repo", str(self.repo), "gate", "record", "REQ-0001", "merge",
            "--decision", "approved", "--approver", "platform:alice", "--quote", "PR #1 approved",
        ])
        self.assertEqual(code, 0, out)

        # 6. merge_gate -> releasing -> released -> closed（S 级无 release.md 与 prod 闸门，自动跳过）
        code, out, _ = run_cli([
            "--repo", str(self.repo), "transition", "REQ-0001", "releasing",
            "--by", "cto", "--reason", "PR 已合并",
        ])
        self.assertEqual(code, 0, out)

        code, out, _ = run_cli([
            "--repo", str(self.repo), "transition", "REQ-0001", "released",
            "--by", "cto", "--reason", "S 级已发布",
        ])
        self.assertEqual(code, 0, out)
        self.assertIn("- artifact_valid:release", out)
        self.assertIn("- gate_approved:prod", out)

        # ledger 生成并写回
        code, out, _ = run_cli(["--repo", str(self.repo), "ledger", "REQ-0001", "--write"])
        self.assertEqual(code, 0, out)
        self.assertIn("自动统计摘要", (wdir / "ledger.md").read_text(encoding="utf-8"))

        code, out, _ = run_cli([
            "--repo", str(self.repo), "transition", "REQ-0001", "closed",
            "--by", "cto", "--reason", "台账完成",
        ])
        self.assertEqual(code, 0, out)
        sdata, _ = parse_front_matter((wdir / "status.md").read_text(encoding="utf-8"))
        self.assertEqual(sdata["state"], "closed")
        self.assertEqual(sdata["holder"], "none")


if __name__ == "__main__":
    unittest.main()
