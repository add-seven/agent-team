"""进度看板数据引擎、静态 HTML 导出、本地交互式 Web API 与打包完整性测试。"""

from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from helpers import FRAMEWORK_ROOT, RepoTestCase, git, run_cli
from lib.board_data import build_board_snapshot, build_item_detail
from lib.board_server import create_board_server
from lib.context import AppContext
from lib.toml_io import format_front_matter, parse_front_matter


def _http_req(
    url: str,
    method: str = "GET",
    payload: dict[str, Any] | None = None,
    headers: dict[str, str] | None = None,
) -> tuple[int, bytes]:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    hdrs = dict(headers or {})
    if payload is not None:
        hdrs.setdefault("Content-Type", "application/json")
    req = urllib.request.Request(url, data=data, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as err:
        return err.code, err.read()


class TestBoardDashboard(RepoTestCase):
    def _ctx(self) -> AppContext:
        return AppContext(kit_root=FRAMEWORK_ROOT, repo_root=self.repo, json_output=False)

    def test_snapshot_rich_aggregation_metrics_todos_and_masking(self) -> None:
        # 1. 在独立分支创建 M 级需求 REQ-0001 并提交（处于 defining + 待批 prd 闸门 + AC/任务）
        code, out, _ = run_cli([
            "--repo", str(self.repo), "new", "req", "checkout",
            "--title", "结账支付优化 </script> 测试", "--tier", "M", "--priority", "P0", "--branch",
        ])
        self.assertEqual(code, 0, out)
        code, out, _ = run_cli([
            "--repo", str(self.repo), "transition", "REQ-0001", "defining",
            "--by", "cto", "--reason", "进入需求定义",
        ])
        self.assertEqual(code, 0, out)

        wdir1 = self.repo / "docs" / "work" / "REQ-0001-checkout"
        # 写入 prd.md、design.md、impl-notes.md、test-report.md 与 handoff
        (wdir1 / "prd.md").write_text(
            format_front_matter(
                {
                    "work_item": "REQ-0001",
                    "artifact": "prd",
                    "author_role": "pm",
                    "status": "approved",
                    "round": 1,
                    "inputs": [],
                },
                (
                    "\n## 验收标准\n\n"
                    "### AC-1：正常支付\nGiven 余额充足 When 提交订单 Then 支付成功\n\n"
                    "### AC-2：余额不足\nGiven 余额不足 When 提交订单 Then 返回 402\n\n"
                    "### AC-3：超时取消\nGiven 超过 15 分钟 When 定时扫描 Then 自动关闭\n"
                ),
            ),
            encoding="utf-8",
        )
        (wdir1 / "design.md").write_text(
            format_front_matter(
                {
                    "work_item": "REQ-0001",
                    "artifact": "design",
                    "author_role": "architect",
                    "status": "in_review",
                    "round": 1,
                    "inputs": [],
                },
                (
                    "\n## 任务拆分\n\n"
                    "| 任务编号 | 描述 | 改动文件范围 | 对应 AC | 前置依赖 |\n"
                    "|---|---|---|---|---|\n"
                    "| T-1 | 支付核心服务 | src/pay.py | AC-1 | 无 |\n"
                    "| T-2 | 余额校验错误码 | src/pay.py | AC-2 | T-1 |\n"
                ),
            ),
            encoding="utf-8",
        )
        (wdir1 / "impl-notes.md").write_text(
            format_front_matter(
                {
                    "work_item": "REQ-0001",
                    "artifact": "impl-notes",
                    "author_role": "dev",
                    "status": "in_review",
                    "round": 1,
                    "inputs": [],
                },
                (
                    "\n## AC 实现映射\n\n"
                    "| AC 编号 | 实现位置（文件:符号） | 自动化测试位置 |\n"
                    "|---|---|---|\n"
                    "| AC-1 | src/pay.py:pay | tests/test_pay.py |\n"
                    "| AC-2 | src/pay.py:check_balance | tests/test_pay.py |\n"
                ),
            ),
            encoding="utf-8",
        )
        (wdir1 / "test-report.md").write_text(
            format_front_matter(
                {
                    "work_item": "REQ-0001",
                    "artifact": "test-report",
                    "author_role": "qa",
                    "status": "changes_requested",
                    "round": 1,
                    "inputs": [],
                    "findings": [
                        {
                            "id": "D-1",
                            "severity": "major",
                            "status": "open",
                            "location": "AC-2",
                            "summary": "余额不足返回 500 而非 402",
                            "link": "",
                        }
                    ],
                },
                (
                    "\n## AC 追溯矩阵\n\n"
                    "| AC 编号 | 用例标题 / 场景 | 结果 | 证据文件 / 关联缺陷 |\n"
                    "|---|---|---|---|\n"
                    "| AC-1 | 正常支付 | 通过 | log1 |\n"
                    "| AC-2 | 余额不足 | 失败 | D-1 |\n"
                ),
            ),
            encoding="utf-8",
        )
        self.commit_all("docs(req): add artifacts for REQ-0001\n\nWork-Item: REQ-0001\nRole: cto")

        # 发起 prd 闸门并提交到分支
        code, out, _ = run_cli(["--repo", str(self.repo), "gate", "request", "REQ-0001", "prd"])
        self.assertEqual(code, 0, out)
        self.commit_all("docs(req): request prd gate\n\nWork-Item: REQ-0001\nRole: cto")

        # 2. 切回 main：创建一个待分诊敏感安全 Bug + 一个已关闭逃逸 Bug + 一个待启动 DEBT
        git(self.repo, "checkout", "main")
        run_cli([
            "--repo", str(self.repo), "new", "bug", "token-leak",
            "--title", "管理后台 JWT 密钥泄露", "--tier", "M",
            "--priority", "P0", "--severity", "S1", "--sensitive",
        ])
        # 给敏感 Bug 塞一条发现项，验证脱敏
        bug1_dir = self.repo / "docs" / "work" / "BUG-0001-token-leak"
        (bug1_dir / "security.md").write_text(
            format_front_matter(
                {
                    "work_item": "BUG-0001",
                    "artifact": "security",
                    "author_role": "security",
                    "status": "in_review",
                    "round": 1,
                    "inputs": [],
                    "findings": [
                        {
                            "id": "S-1",
                            "severity": "blocker",
                            "status": "open",
                            "location": "src/admin/jwt.py:42",
                            "summary": "硬编码生产密钥 SECRET_XYZ",
                            "link": "",
                        }
                    ],
                },
                "\n## 结论\n\n需要修复\n",
            ),
            encoding="utf-8",
        )

        # 创建一个已关闭的逃逸 Bug（用于验证 escaped_from 度量）
        run_cli([
            "--repo", str(self.repo), "new", "bug", "old-bug",
            "--title", "历史回归缺陷", "--tier", "S", "--severity", "S2",
        ])
        bug2_status = self.repo / "docs" / "work" / "BUG-0002-old-bug" / "status.md"
        b2h, b2b = parse_front_matter(bug2_status.read_text(encoding="utf-8"))
        b2h["state"] = "closed"
        b2h["holder"] = "none"
        b2h["escaped_from"] = "dev"
        bug2_status.write_text(format_front_matter(b2h, b2b), encoding="utf-8")

        run_cli([
            "--repo", str(self.repo), "new", "debt", "cleanup",
            "--title", "清理旧接口", "--tier", "S", "--priority", "P2",
        ])

        snap = build_board_snapshot(self._ctx(), include_checks=True)

        # WIP 口径验证：REQ-0001(defining) 占用 1 个 WIP 槽位；BUG-0001(reported) 与 DEBT-0001(triaged) 为未开始队列；BUG-0002 已关闭
        self.assertEqual(snap["wip"]["active"], 3)
        self.assertEqual(snap["wip"]["in_progress"], 1)
        self.assertEqual(snap["summary"]["buckets"]["todo"], 2)
        self.assertEqual(snap["summary"]["buckets"]["in_progress"], 1)
        self.assertEqual(snap["summary"]["buckets"]["done"], 1)

        items_by_id = {it["id"]: it for it in snap["pipeline"]["items"]}
        req1 = items_by_id["REQ-0001"]
        self.assertFalse(req1["can_mutate"])
        self.assertEqual(req1["source"], "wi/REQ-0001-checkout")
        self.assertIn("prd", req1["pending_gates"])
        # AC 进度验证：AC-1 通过(done)，AC-2 失败(in_progress)，AC-3 未开始(todo)
        ac_by_id = {a["id"]: a for a in req1["ac_tasks"]}
        self.assertEqual(ac_by_id["AC-1"]["status"], "done")
        self.assertEqual(ac_by_id["AC-2"]["status"], "in_progress")
        self.assertEqual(ac_by_id["AC-3"]["status"], "todo")
        # Design 任务进度验证：T-1 -> done, T-2 -> in_progress
        dt_by_id = {t["id"]: t for t in req1["design_tasks"]}
        self.assertEqual(dt_by_id["T-1"]["status"], "done")
        self.assertEqual(dt_by_id["T-2"]["status"], "in_progress")
        # 发现项与全局待办验证
        self.assertEqual(req1["findings_summary"]["open_major"], 1)
        self.assertTrue(any(t["work_item"] == "REQ-0001" and t["category"] == "gate" for t in snap["todos"]))

        # 安全脱敏验证
        bug1 = items_by_id["BUG-0001"]
        self.assertEqual(bug1["title"], "安全问题（S1）")
        self.assertTrue(bug1["masked"])
        self.assertNotIn("JWT", json.dumps(bug1, ensure_ascii=False))
        self.assertNotIn("SECRET_XYZ", json.dumps(bug1, ensure_ascii=False))

        # 缺陷逃逸度量与角色矩阵验证
        self.assertEqual(snap["metrics"]["bug_escapes"]["by_role"].get("dev"), 1)
        self.assertEqual(len(snap["roles"]), 9)

        # 静态 HTML 导出测试（含 </script> 转义与脱敏检查）
        code, out, _ = run_cli(["--repo", str(self.repo), "board", "--html"])
        self.assertEqual(code, 0, out)
        html_file = self.repo / "docs" / "work" / "BOARD.html"
        self.assertTrue(html_file.is_file())
        html_txt = html_file.read_text(encoding="utf-8")
        self.assertIn("window.__AGENTTEAM_CONFIG__", html_txt)
        self.assertIn('"mode": "static"', html_txt)
        self.assertIn("<\\/script>", html_txt)
        self.assertNotIn("cdn.jsdelivr.net", html_txt)
        self.assertNotIn("SECRET_XYZ", html_txt)
        self.assertNotIn("JWT 密钥泄露", html_txt)

    def test_serve_api_security_and_semi_interactive_actions(self) -> None:
        # 准备一个在分支上的项（用于测试 409 跨分支保护）
        run_cli([
            "--repo", str(self.repo), "new", "req", "branch-only",
            "--title", "仅在分支上的需求", "--tier", "S", "--branch",
        ])
        self.commit_all("docs(req): create branch-only item\n\nWork-Item: REQ-0001\nRole: cto")
        git(self.repo, "checkout", "main")

        server, token = create_board_server(self._ctx(), host="127.0.0.1", port=0)
        port = server.server_port
        base = f"http://127.0.0.1:{port}"
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            # 1. GET 页面与静态资源
            st, body = _http_req(f"{base}/")
            self.assertEqual(st, 200)
            self.assertIn(token, body.decode("utf-8"))

            st, body = _http_req(f"{base}/assets/styles.css")
            self.assertEqual(st, 200)
            st, body = _http_req(f"{base}/assets/app.js")
            self.assertEqual(st, 200)
            st, _ = _http_req(f"{base}/assets/../agentteam.py")
            self.assertEqual(st, 404)

            st, body = _http_req(f"{base}/api/board")
            self.assertEqual(st, 200)
            board_data = json.loads(body.decode("utf-8"))
            self.assertEqual(len(board_data["pipeline"]["items"]), 1)

            # 2. CSRF 与 Origin 安全拦截
            st, _ = _http_req(
                f"{base}/api/items",
                method="POST",
                payload={"type": "req", "slug": "x", "title": "x"},
            )
            self.assertEqual(st, 403)

            st, _ = _http_req(
                f"{base}/api/items",
                method="POST",
                payload={"type": "req", "slug": "x", "title": "x"},
                headers={"X-AgentTeam-Token": token, "Origin": "https://evil.example.com"},
            )
            self.assertEqual(st, 403)

            auth_hdr = {"X-AgentTeam-Token": token, "Origin": f"http://127.0.0.1:{port}"}

            # 3. 跨分支写保护（REQ-0001 不在 main worktree，必须返回 409）
            st, body = _http_req(
                f"{base}/api/items/REQ-0001/transition",
                method="POST",
                payload={"to": "implementing", "by": "human", "reason": "test"},
                headers=auth_hdr,
            )
            self.assertEqual(st, 409)
            self.assertIn("wi/REQ-0001-branch-only", body.decode("utf-8"))

            # 4. POST /api/items 新建 M 级工作项 REQ-0002（不自动 commit）
            head_before = git(self.repo, "rev-parse", "HEAD").stdout.strip()
            st, body = _http_req(
                f"{base}/api/items",
                method="POST",
                payload={"type": "req", "slug": "export-csv", "title": "导出 CSV", "tier": "M", "priority": "P1"},
                headers=auth_hdr,
            )
            self.assertEqual(st, 201, body.decode("utf-8"))
            resp = json.loads(body.decode("utf-8"))
            self.assertTrue(resp["ok"])
            self.assertEqual(resp["data"]["id"], "REQ-0002")
            self.assertTrue(len(resp["dirty_work_files"]) >= 1)
            self.assertEqual(git(self.repo, "rev-parse", "HEAD").stdout.strip(), head_before)

            # 5. GET /api/items/REQ-0002 钻取详情
            st, body = _http_req(f"{base}/api/items/REQ-0002")
            self.assertEqual(st, 200)
            detail = json.loads(body.decode("utf-8"))
            self.assertEqual(detail["id"], "REQ-0002")
            self.assertTrue(detail["can_mutate"])
            self.assertTrue(any(tr["to"] == "defining" and tr["ok"] for tr in detail["checks"]))

            # 6. 状态迁移：triaged -> defining -> blocked -> resume
            st, body = _http_req(
                f"{base}/api/items/REQ-0002/transition",
                method="POST",
                payload={"to": "defining", "by": "human", "reason": "启动需求"},
                headers=auth_hdr,
            )
            self.assertEqual(st, 200, body.decode("utf-8"))

            # 不满足前置条件直接跳 designing 必须被 states.toml 拦截
            st, body = _http_req(
                f"{base}/api/items/REQ-0002/transition",
                method="POST",
                payload={"to": "designing", "by": "human", "reason": "跳步"},
                headers=auth_hdr,
            )
            self.assertEqual(st, 400)

            # 置为 blocked 再 resume
            st, body = _http_req(
                f"{base}/api/items/REQ-0002/transition",
                method="POST",
                payload={
                    "to": "blocked",
                    "by": "human",
                    "reason": "等待外部接口",
                    "blocked_reason": "缺少测试账号",
                    "unblock_by": "human",
                },
                headers=auth_hdr,
            )
            self.assertEqual(st, 200, body.decode("utf-8"))
            st, body = _http_req(
                f"{base}/api/items/REQ-0002/transition",
                method="POST",
                payload={"to": "resume", "by": "human", "reason": "已拿到账号"},
                headers=auth_hdr,
            )
            self.assertEqual(st, 200, body.decode("utf-8"))
            self.assertEqual(json.loads(body.decode("utf-8"))["data"]["to"], "defining")

            # 7. Gate request & record：chat 闸门批准 + platform 闸门安全校验
            wdir2 = self.repo / "docs" / "work" / "REQ-0002-export-csv"
            run_cli(["--repo", str(self.repo), "scaffold", "REQ-0002", "prd"])
            self.commit_all("docs(req): commit prd draft\n\nWork-Item: REQ-0002\nRole: pm")

            st, body = _http_req(
                f"{base}/api/items/REQ-0002/gate/request",
                method="POST",
                payload={"gate": "prd"},
                headers=auth_hdr,
            )
            self.assertEqual(st, 200, body.decode("utf-8"))

            st, body = _http_req(
                f"{base}/api/items/REQ-0002/gate/record",
                method="POST",
                payload={"gate": "prd", "decision": "approved", "approver": "alice", "quote": "批准 PRD"},
                headers=auth_hdr,
            )
            self.assertEqual(st, 200, body.decode("utf-8"))
            gh, _ = parse_front_matter((wdir2 / "gates" / "prd.md").read_text(encoding="utf-8"))
            self.assertEqual(gh["decision"], "approved")
            self.assertEqual(gh["approver"], "alice")

            # platform 闸门未勾选确认必须拒绝
            st, body = _http_req(
                f"{base}/api/items/REQ-0002/gate/record",
                method="POST",
                payload={
                    "gate": "merge",
                    "decision": "approved",
                    "approver": "platform:alice",
                    "quote": "已合并",
                    "platform_confirmed": False,
                },
                headers=auth_hdr,
            )
            self.assertEqual(st, 400)
            self.assertIn("亲自完成操作", body.decode("utf-8"))

            # 8. validate 与 check 端点
            st, body = _http_req(f"{base}/api/items/REQ-0002/validate", method="POST", payload={}, headers=auth_hdr)
            self.assertEqual(st, 200)
            st, body = _http_req(f"{base}/api/items/REQ-0002/check", method="POST", payload={}, headers=auth_hdr)
            self.assertEqual(st, 200)
        finally:
            server.shutdown()
            server.server_close()
            t.join(timeout=3)

    def test_init_copies_board_ui_into_kit(self) -> None:
        code, out, _ = run_cli(["--repo", str(self.repo), "init", "--kind", "greenfield", "--name", "kit-check", "--force"])
        self.assertEqual(code, 0, out)
        kit_scripts = self.repo / ".agent-team" / "kit" / "scripts"
        self.assertTrue((kit_scripts / "lib" / "board_data.py").is_file())
        self.assertTrue((kit_scripts / "lib" / "board_server.py").is_file())
        self.assertTrue((kit_scripts / "board_ui" / "index.html").is_file())
        self.assertTrue((kit_scripts / "board_ui" / "styles.css").is_file())
        self.assertTrue((kit_scripts / "board_ui" / "app.js").is_file())

        # 用复制后的 kit 执行 doctor
        code, out, _ = run_cli(["--repo", str(self.repo), "doctor"])
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
