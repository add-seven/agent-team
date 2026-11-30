"""核心库测试：glob 匹配与 TOML 序列化/反序列化往返。"""

from __future__ import annotations

import sys
import tomllib
import unittest
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from lib.glob_match import match_any, match_glob  # noqa: E402
from lib.toml_io import (  # noqa: E402
    FrontMatterError,
    dump_toml,
    format_front_matter,
    parse_front_matter,
)


class TestGlobMatch(unittest.TestCase):
    def test_single_star_does_not_cross_slash(self) -> None:
        self.assertTrue(match_glob("src/app.py", "src/*.py"))
        self.assertFalse(match_glob("src/nested/app.py", "src/*.py"))

    def test_double_star_matches_zero_and_multiple_levels(self) -> None:
        self.assertTrue(match_glob("auth/login.ts", "**/auth/**"))
        self.assertTrue(match_glob("src/auth/login.ts", "**/auth/**"))
        self.assertTrue(match_glob("src/a/b/auth/c/d/login.ts", "**/auth/**"))
        self.assertFalse(match_glob("src/myauth/login.ts", "**/auth/**"))

        self.assertTrue(match_glob("secret.env", "**/*secret*"))
        self.assertTrue(match_glob("a/b/my_secret_key.txt", "**/*secret*"))

        self.assertTrue(match_glob("README.md", "**"))
        self.assertTrue(match_glob("a/b/c.txt", "**"))

    def test_role_placeholder(self) -> None:
        pat = "docs/work/*/handoff/*--{role}.md"
        self.assertTrue(match_glob("docs/work/REQ-0001-login/handoff/prd--qa.md", pat, role="qa"))
        self.assertFalse(match_glob("docs/work/REQ-0001-login/handoff/prd--dev.md", pat, role="qa"))

        ev_pat = "docs/work/*/evidence/{role}/**"
        self.assertTrue(match_glob("docs/work/REQ-0001-login/evidence/dev/test.log", ev_pat, role="dev"))
        self.assertTrue(match_glob("docs/work/REQ-0001-login/evidence/dev/sub/a.log", ev_pat, role="dev"))
        self.assertFalse(match_glob("docs/work/REQ-0001-login/evidence/qa/test.log", ev_pat, role="dev"))

    def test_match_any_normalizes_dot_slash(self) -> None:
        self.assertTrue(match_any("./src/a/b.ts", ["src/**"]))


class TestTomlIO(unittest.TestCase):
    def test_dump_and_roundtrip_status(self) -> None:
        data = {
            "id": "REQ-0001",
            "type": "req",
            "title": '邮箱 "登录" 测试\n备注',
            "tier": "M",
            "has_ui": True,
            "sensitive": False,
            "inputs": ["prd.md@a1b2c3d", "design.md@d4e5f6a"],
            "verifying": {"review": "pending", "qa": "approved", "security": "na"},
            "rounds": {"rework": 1, "handoff": 2, "reopen": 0},
            "links": {"bugs": ["BUG-0001"], "debts": [], "adrs": [], "parent": ""},
        }
        dumped = dump_toml(data)
        parsed = tomllib.loads(dumped)
        self.assertEqual(parsed, data)

        # 字段顺序稳定
        self.assertLess(dumped.index("id = "), dumped.index("type = "))
        self.assertLess(dumped.index("[verifying]"), dumped.index("[rounds]"))

    def test_array_of_tables_roundtrip(self) -> None:
        data = {
            "work_item": "REQ-0001",
            "artifact": "review",
            "round": 2,
            "evidence": [
                {"cmd": "pytest", "exit_code": 0, "log": "evidence/reviewer/pytest.log"},
            ],
            "findings": [
                {
                    "id": "R-1",
                    "severity": "blocker",
                    "status": "open",
                    "summary": "缺少空指针检查",
                    "link": "",
                }
            ],
        }
        body = "\n## 结论\n\n打回。\n"
        text = format_front_matter(data, body)
        self.assertIn("[[evidence]]", text)
        self.assertIn("[[findings]]", text)
        header, parsed_body = parse_front_matter(text)
        self.assertEqual(header, data)
        self.assertEqual(parsed_body, body)

    def test_invalid_front_matter_raises(self) -> None:
        with self.assertRaises(FrontMatterError):
            parse_front_matter("---\nwork_item: REQ-0001\n---\n")
        with self.assertRaises(FrontMatterError):
            parse_front_matter("+++\nwork_item = 'REQ-0001'\n")


if __name__ == "__main__":
    unittest.main()
