"""工作项创建（跨分支 ID 分配）、scaffold、hash、findings 与 validate 测试。"""

from __future__ import annotations

import json
import unittest
from pathlib import Path

from helpers import RepoTestCase, git, run_cli


class TestWorkItemAndValidate(RepoTestCase):
    def test_new_allocates_id_across_branches(self) -> None:
        code, out, _ = run_cli([
            "--repo", str(self.repo), "new", "req", "login",
            "--title", "登录", "--tier", "S", "--branch",
        ])
        self.assertEqual(code, 0, out)
        self.assertIn("REQ-0001", out)
        self.commit_all("docs(req): create REQ-0001\n\nWork-Item: REQ-0001\nRole: cto")

        # 切回 main（此时工作区没有 docs/work/REQ-0001-login），再分配应为 REQ-0002
        git(self.repo, "checkout", "main")
        self.assertFalse((self.repo / "docs" / "work" / "REQ-0001-login").exists())

        code, out, _ = run_cli(["--repo", str(self.repo), "--json", "next-id", "req"])
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["next_id"], "REQ-0002")

        code, out, _ = run_cli([
            "--repo", str(self.repo), "new", "req", "signup",
            "--title", "注册", "--tier", "M", "--ui",
        ])
        self.assertEqual(code, 0, out)
        self.assertIn("REQ-0002", out)

    def test_validate_prd_sections_placeholders_ac_and_stale(self) -> None:
        code, _, _ = run_cli([
            "--repo", str(self.repo), "new", "req", "auth",
            "--title", "认证", "--tier", "M",
        ])
        self.assertEqual(code, 0)
        wdir = self.repo / "docs" / "work" / "REQ-0001-auth"

        # 1. 缺章节 + AC 缺失
        prd = wdir / "prd.md"
        prd.write_text(
            '+++\nwork_item = "REQ-0001"\nartifact = "prd"\nauthor_role = "pm"\n'
            'status = "in_review"\nround = 1\ninputs = []\n+++\n\n'
            '## 背景\nTODO 补背景\n\n## 验收标准\nAC-1 只有标题没有场景\n',
            encoding="utf-8",
        )
        code, out, _ = run_cli(["--repo", str(self.repo), "validate", "REQ-0001", "--artifact", "prd"])
        self.assertEqual(code, 1)
        self.assertIn("缺少章节", out)
        self.assertIn("占位符", out)
        self.assertIn("AC-1 缺少 Given/When/Then", out)

        # 2. 补齐所有必需章节、去掉占位符、写规范 AC
        sections = [
            "背景", "目标", "非目标", "用户与场景", "用户故事", "验收标准",
            "数据与字段", "权限矩阵", "非功能需求", "依赖", "边界与异常", "待定问题",
        ]
        body = "\n".join(
            f"## {s}\n\nAC-1:\n- Given 已注册用户\n- When 输入正确密码\n- Then 登录成功\n"
            if s == "验收标准"
            else f"## {s}\n\n具体内容。\n"
            for s in sections
        )
        prd.write_text(
            '+++\nwork_item = "REQ-0001"\nartifact = "prd"\nauthor_role = "pm"\n'
            'status = "in_review"\nround = 1\ninputs = []\n+++\n\n' + body,
            encoding="utf-8",
        )
        code, out, _ = run_cli(["--repo", str(self.repo), "validate", "REQ-0001", "--artifact", "prd"])
        self.assertEqual(code, 0, out)

        # 3. hash 命令：未提交时报错，提交后成功
        code, _, _ = run_cli(["--repo", str(self.repo), "hash", str(prd)])
        self.assertEqual(code, 1)
        self.commit_all("docs(prd): add prd\n\nWork-Item: REQ-0001\nRole: pm")
        code, out, _ = run_cli(["--repo", str(self.repo), "hash", str(prd)])
        self.assertEqual(code, 0, out)
        self.assertTrue(out.strip().startswith("prd.md@"))

    def test_validate_findings_and_evidence(self) -> None:
        run_cli(["--repo", str(self.repo), "new", "req", "pay", "--title", "支付", "--tier", "S"])
        wdir = self.repo / "docs" / "work" / "REQ-0001-pay"

        # review.md：deferred 缺 link + 错误前缀
        rev = wdir / "review.md"
        rev.write_text(
            '+++\nwork_item = "REQ-0001"\nartifact = "review"\nauthor_role = "reviewer"\n'
            'status = "changes_requested"\nround = 1\ninputs = []\n\n'
            '[[findings]]\nid = "D-1"\nseverity = "major"\nstatus = "deferred"\n'
            'location = "src/a.py:1"\nsummary = "问题"\nlink = ""\n+++\n\n'
            '## 结论\n打回\n## 审查范围\nsrc/a.py\n## 问题清单\n见头部\n## 检查清单结论\n不通过\n',
            encoding="utf-8",
        )
        code, out, _ = run_cli(["--repo", str(self.repo), "validate", "REQ-0001", "--artifact", "review"])
        self.assertEqual(code, 1)
        self.assertIn("前缀 'R-n' 不匹配", out)
        self.assertIn("缺少 link", out)

        # 修复 review.md 后校验通过且 findings 可查询
        rev.write_text(
            '+++\nwork_item = "REQ-0001"\nartifact = "review"\nauthor_role = "reviewer"\n'
            'status = "changes_requested"\nround = 1\ninputs = []\n\n'
            '[[findings]]\nid = "R-1"\nseverity = "major"\nstatus = "deferred"\n'
            'location = "src/a.py:1"\nsummary = "问题"\nlink = "DEBT-0001"\n+++\n\n'
            '## 结论\n通过\n## 审查范围\nsrc/a.py\n## 问题清单\n见头部\n## 检查清单结论\n通过\n',
            encoding="utf-8",
        )
        code, out, _ = run_cli(["--repo", str(self.repo), "validate", "REQ-0001", "--artifact", "review"])
        self.assertEqual(code, 0, out)

        code, out, _ = run_cli(["--repo", str(self.repo), "--json", "findings", "REQ-0001"])
        self.assertEqual(code, 0)
        fjson = json.loads(out)
        self.assertEqual(len(fjson["findings"]), 1)
        self.assertEqual(fjson["findings"][0]["id"], "R-1")

        # impl-notes.md：evidence_required，缺 log 文件应报错
        impl = wdir / "impl-notes.md"
        impl.write_text(
            '+++\nwork_item = "REQ-0001"\nartifact = "impl-notes"\nauthor_role = "dev"\n'
            'status = "in_review"\nround = 1\ninputs = []\n\n'
            '[[evidence]]\ncmd = "pytest"\nexit_code = 0\nlog = "evidence/dev/missing.log"\n+++\n\n'
            '## 改动摘要\n改了\n## AC 实现映射\nAC-1\n## 偏离设计\n无\n## 自测证据\n见头部\n## 遗留事项\n无\n',
            encoding="utf-8",
        )
        code, out, _ = run_cli(["--repo", str(self.repo), "validate", "REQ-0001", "--artifact", "impl-notes"])
        self.assertEqual(code, 1)
        self.assertIn("log 文件不存在", out)

        ev_file = wdir / "evidence" / "dev" / "missing.log"
        ev_file.parent.mkdir(parents=True, exist_ok=True)
        ev_file.write_text("ok\n", encoding="utf-8")
        code, out, _ = run_cli(["--repo", str(self.repo), "validate", "REQ-0001", "--artifact", "impl-notes"])
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
