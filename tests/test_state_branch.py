"""独立 Git 状态分支（agent-team/state）全流程、迁移、同步、看板与执行门禁测试。"""

from __future__ import annotations

import json
import shutil
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from helpers import FRAMEWORK_ROOT, RepoTestCase, git, run_cli
from lib.board_data import build_board_snapshot
from lib.board_server import create_board_server
from lib.context import AppContext
from lib.toml_io import dump_toml, format_front_matter, parse_front_matter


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


class TestStateBranch(RepoTestCase):
    def _enable_branch_mode(self) -> None:
        team_p = self.repo / ".agent-team" / "team.toml"
        raw = team_p.read_text(encoding="utf-8").replace('mode = "worktree"', 'mode = "branch"', 1)
        team_p.write_text(raw, encoding="utf-8")
        code, out, _ = run_cli(["--repo", str(self.repo), "state", "init"])
        self.assertEqual(code, 0, out)

    def test_init_enables_state_branch_and_cross_branch_consistency(self) -> None:
        # 1. init 默认开启 mode = "branch" 并自动初始化 agent-team/state
        code, out, _ = run_cli(["--repo", str(self.repo), "--json", "init", "--kind", "greenfield", "--name", "sb-demo", "--force"])
        self.assertEqual(code, 0, out)
        self.assertIn("git-branch:agent-team/state", json.loads(out)["created"])
        code, out, _ = run_cli(["--repo", str(self.repo), "doctor"])
        self.assertEqual(code, 0, out)
        self.assertIn("独立状态分支", out)

        # 先由 human 提交 init 生成的框架文件，后续用真正的 commit-msg 钩子校验 Role: cto 提交 meta.toml
        self.commit_all("chore(init): setup agent-team\n\nWork-Item: none\nRole: human")

        # 2. 在业务分支创建工作项并推进状态；工作树只有 meta.toml，不生成 status.md
        code, out, _ = run_cli([
            "--repo", str(self.repo), "new", "req", "login",
            "--title", "登录模块", "--tier", "S", "--branch",
        ])
        self.assertEqual(code, 0, out)
        wdir = self.repo / "docs" / "work" / "REQ-0001-login"
        self.assertTrue((wdir / "meta.toml").is_file())
        self.assertFalse((wdir / "status.md").exists())
        self.assertFalse((wdir / "ledger.md").exists())

        code, out, _ = run_cli([
            "--repo", str(self.repo), "transition", "REQ-0001", "implementing",
            "--by", "cto", "--reason", "进入实现",
        ])
        self.assertEqual(code, 0, out)

        # 切回 main 并创建第二个独立 worktree，两边读到的状态必须完全一致
        self.commit_all("docs(req): add REQ-0001 meta\n\nWork-Item: REQ-0001\nRole: cto")
        git(self.repo, "checkout", "main")

        wt2 = Path(self._tmp.name) / "wt2"
        git(self.repo, "worktree", "add", "-b", "wi/REQ-0002-other", str(wt2), "main")
        try:
            for target_repo in (self.repo, wt2):
                code, out, _ = run_cli(["--repo", str(target_repo), "--json", "state", "show", "REQ-0001"])
                self.assertEqual(code, 0, out)
                st = json.loads(out)
                self.assertEqual(st["header"]["state"], "implementing")
                self.assertEqual(st["header"]["holder"], "dev")

                code, out, _ = run_cli(["--repo", str(target_repo), "--json", "board"])
                self.assertEqual(code, 0, out)
                bd = json.loads(out)
                self.assertEqual(bd["meta"]["state_mode"], "branch")
                self.assertEqual(bd["meta"]["state_branch"], "agent-team/state")
                self.assertEqual(bd["wip"]["in_progress"], 1)
                self.assertEqual(bd["pipeline"]["items"][0]["state"], "implementing")
        finally:
            git(self.repo, "worktree", "remove", "--force", str(wt2), check=False)

    def test_post_merge_closeout_from_unrelated_branch_without_closeout_branch(self) -> None:
        self._enable_branch_mode()
        self.commit_all("chore(state): enable branch mode\n\nWork-Item: none\nRole: human")

        # 走完 S 级流程至 merge_gate
        run_cli(["--repo", str(self.repo), "new", "req", "fix-tz", "--title", "修复时区", "--tier", "S", "--branch"])
        run_cli(["--repo", str(self.repo), "transition", "REQ-0001", "implementing", "--by", "cto", "--reason", "S 级直接开发"])

        wdir = self.repo / "docs" / "work" / "REQ-0001-fix-tz"
        ev_dir = wdir / "evidence" / "dev"
        ev_dir.mkdir(parents=True, exist_ok=True)
        (ev_dir / "test.log").write_text("ok\n", encoding="utf-8")
        (wdir / "impl-notes.md").write_text(
            format_front_matter(
                {
                    "work_item": "REQ-0001",
                    "artifact": "impl-notes",
                    "author_role": "dev",
                    "status": "approved",
                    "round": 1,
                    "inputs": [],
                    "evidence": [{"cmd": "pytest", "exit_code": 0, "log": "evidence/dev/test.log"}],
                },
                "\n## 改动摘要\n\nok\n\n## AC 实现映射\n\nok\n\n## 偏离设计\n\n无\n\n## 自测证据\n\nok\n\n## 遗留事项\n\n无\n",
            ),
            encoding="utf-8",
        )
        self.commit_all("feat(tz): impl\n\nWork-Item: REQ-0001\nRole: dev")

        code, out, _ = run_cli(["--repo", str(self.repo), "transition", "REQ-0001", "verifying", "--by", "cto", "--reason", "进入验证"])
        self.assertEqual(code, 0, out)

        (wdir / "review.md").write_text(
            format_front_matter(
                {"work_item": "REQ-0001", "artifact": "review", "author_role": "reviewer", "status": "approved", "round": 1, "inputs": []},
                "\n## 结论\n\n通过\n\n## 审查范围\n\n全部\n\n## 问题清单\n\n无\n\n## 检查清单结论\n\n通过\n",
            ),
            encoding="utf-8",
        )
        qa_ev = wdir / "evidence" / "qa"
        qa_ev.mkdir(parents=True, exist_ok=True)
        (qa_ev / "e2e.log").write_text("pass\n", encoding="utf-8")
        (wdir / "test-report.md").write_text(
            format_front_matter(
                {
                    "work_item": "REQ-0001",
                    "artifact": "test-report",
                    "author_role": "qa",
                    "status": "approved",
                    "round": 1,
                    "inputs": [],
                    "evidence": [{"cmd": "e2e", "exit_code": 0, "log": "evidence/qa/e2e.log"}],
                },
                "\n## 结论\n\n通过\n\n## 测试环境\n\n本地\n\n## AC 追溯矩阵\n\n全部通过\n\n## 缺陷清单\n\n无\n\n## 未覆盖说明\n\n无\n",
            ),
            encoding="utf-8",
        )
        self.commit_all("docs(qa): approve review and qa\n\nWork-Item: REQ-0001\nRole: cto")

        # 使用 state set 更新 verifying 字段
        self.assertEqual(run_cli(["--repo", str(self.repo), "state", "set", "REQ-0001", "verifying.review", "approved"])[0], 0)
        self.assertEqual(run_cli(["--repo", str(self.repo), "state", "set", "REQ-0001", "verifying.qa", "approved"])[0], 0)
        code, out, _ = run_cli(["--repo", str(self.repo), "transition", "REQ-0001", "merge_gate", "--by", "cto", "--reason", "验证通过"])
        self.assertEqual(code, 0, out)
        code, out, _ = run_cli(["--repo", str(self.repo), "gate", "request", "REQ-0001", "merge"])
        self.assertEqual(code, 0, out)

        # 模拟 PR 合入 main 并删除原分支，然后切到一个完全无关的新分支 other-work
        git(self.repo, "checkout", "main")
        git(self.repo, "merge", "--no-ff", "wi/REQ-0001-fix-tz", "-m", "Merge PR #8")
        git(self.repo, "branch", "-d", "wi/REQ-0001-fix-tz")
        git(self.repo, "checkout", "-b", "wi/unrelated-branch")

        # 在无关分支上直接完成全套结项（无需新建 closeout 分支，且工作区保持 0 改动！）
        code, out, _ = run_cli([
            "--repo", str(self.repo), "gate", "record", "REQ-0001", "merge",
            "--decision", "approved", "--approver", "platform:alice", "--quote", "PR #8 merged",
        ])
        self.assertEqual(code, 0, out)
        self.assertEqual(run_cli(["--repo", str(self.repo), "transition", "REQ-0001", "releasing", "--by", "cto", "--reason", "PR 已合入"])[0], 0)
        self.assertEqual(run_cli(["--repo", str(self.repo), "transition", "REQ-0001", "released", "--by", "cto", "--reason", "S 级发布确认"])[0], 0)
        self.assertEqual(run_cli(["--repo", str(self.repo), "ledger", "REQ-0001", "--write"])[0], 0)
        code, out, _ = run_cli(["--repo", str(self.repo), "transition", "REQ-0001", "closed", "--by", "cto", "--reason", "结项归档"])
        self.assertEqual(code, 0, out)

        # 验证工作区完全干净、没有产生多余文件，且 state show 与 validate 均正常
        self.assertEqual(git(self.repo, "status", "--porcelain").stdout.strip(), "")
        code, out, _ = run_cli(["--repo", str(self.repo), "--json", "state", "show", "REQ-0001"])
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["header"]["state"], "closed")

        # 验证已 closed 项不再污染全局待办，且 impl-notes(in_review)/无返工 handoff 不再误报未完成
        snap_closed = build_board_snapshot(AppContext(FRAMEWORK_ROOT, self.repo), include_checks=False)
        self.assertEqual(snap_closed["todos"], [])
        closed_item = snap_closed["pipeline"]["items"][0]
        self.assertEqual(closed_item["handoffs"], [])
        impl_art = next(a for a in closed_item["artifacts"] if a["id"] == "impl-notes")
        self.assertEqual(impl_art["bucket"], "done")

        # 模拟另一分支或旧工作树存在尚未迁入 state 分支的新工作项 -> 看板兜底发现并标 unmigrated=True
        unmig_dir = self.repo / "docs" / "work" / "REQ-0099-unmigrated"
        unmig_dir.mkdir(parents=True, exist_ok=True)
        (unmig_dir / "status.md").write_text(
            format_front_matter(
                {
                    "id": "REQ-0099",
                    "type": "req",
                    "title": "旧会话测试任务",
                    "slug": "unmigrated",
                    "tier": "S",
                    "priority": "P1",
                    "state": "implementing",
                    "holder": "dev",
                    "branch": "wi/REQ-0099-unmigrated",
                    "has_ui": False,
                    "sensitive": False,
                    "created": "2026-12-01T10:00:00+08:00",
                    "updated": "2026-12-01T10:05:00+08:00",
                },
                "\n## 状态历史\n\n| 时间 | 从 | 到 | 操作者 | 依据 |\n|---|---|---|---|---|\n",
            ),
            encoding="utf-8",
        )
        snap_unmig = build_board_snapshot(AppContext(FRAMEWORK_ROOT, self.repo), include_checks=False)
        by_id = {x["id"]: x for x in snap_unmig["pipeline"]["items"]}
        self.assertIn("REQ-0099", by_id)
        self.assertTrue(by_id["REQ-0099"]["unmigrated"])
        self.assertEqual(by_id["REQ-0099"]["bucket"], "in_progress")
        self.assertTrue(any(t["work_item"] == "REQ-0099" for t in snap_unmig["todos"]))

        code, out, _ = run_cli(["--repo", str(self.repo), "state", "log", "REQ-0001"])
        self.assertEqual(code, 0, out)
        self.assertIn("transition released -> closed", out)

    def test_state_set_whitelist_and_rejects_direct_state(self) -> None:
        self._enable_branch_mode()
        run_cli(["--repo", str(self.repo), "new", "req", "demo", "--title", "示例", "--tier", "S"])

        # 禁止直接修改 state
        code, _, err = run_cli(["--repo", str(self.repo), "state", "set", "REQ-0001", "state", "closed"])
        self.assertEqual(code, 2)
        self.assertIn("transition", err)

        # 允许修改 merge_scope 与 budget.tokens_used，并同步更新工作树 meta.toml
        code, out, _ = run_cli(["--repo", str(self.repo), "state", "set", "REQ-0001", "merge_scope", '["src/**", "tests/**"]'])
        self.assertEqual(code, 0, out)
        code, out, _ = run_cli(["--repo", str(self.repo), "state", "set", "REQ-0001", "budget.tokens_used", "12345"])
        self.assertEqual(code, 0, out)

        meta_txt = (self.repo / "docs" / "work" / "REQ-0001-demo" / "meta.toml").read_text(encoding="utf-8")
        self.assertIn("src/**", meta_txt)

    def test_migrate_converges_multi_branch_drift_and_worktree_board_fix(self) -> None:
        # 复现 gym-system 场景：
        # 1) main 工作树停在 blocked (19:00)
        # 2) wi/REQ-0001-onboarding 停在 merge_gate (20:00)
        # 3) codex/pr8-closeout 停在 closed (21:23)
        run_cli(["--repo", str(self.repo), "new", "req", "onboarding", "--title", "接入 agent-team", "--tier", "S"])
        st_path = self.repo / "docs" / "work" / "REQ-0001-onboarding" / "status.md"

        def _set_st(state_val: str, upd: str, holder: str) -> None:
            h, b = parse_front_matter(st_path.read_text(encoding="utf-8"))
            h["state"] = state_val
            h["updated"] = upd
            h["holder"] = holder
            st_path.write_text(format_front_matter(h, b), encoding="utf-8")

        _set_st("blocked", "2026-11-30T19:00:00+08:00", "human")
        self.commit_all("docs(req): blocked on main\n\nWork-Item: REQ-0001\nRole: cto")

        git(self.repo, "checkout", "-b", "wi/REQ-0001-onboarding")
        _set_st("merge_gate", "2026-11-30T20:00:00+08:00", "human")
        self.commit_all("docs(req): merge_gate\n\nWork-Item: REQ-0001\nRole: cto")

        git(self.repo, "checkout", "-b", "codex/pr8-closeout")
        _set_st("closed", "2026-11-30T21:23:00+08:00", "none")
        self.commit_all("docs(req): closeout\n\nWork-Item: REQ-0001\nRole: cto")

        # 切回 main（工作树停在旧的 blocked）
        git(self.repo, "checkout", "main")

        # 即使还没迁移（仍在 worktree 兼容模式），board 现在也能扫到 codex/pr8-closeout 的 closed 并标出 worktree_behind！
        snap_before = build_board_snapshot(AppContext(FRAMEWORK_ROOT, self.repo), include_checks=False)
        item_before = snap_before["pipeline"]["items"][0]
        self.assertEqual(item_before["state"], "closed")
        self.assertEqual(item_before["source"], "codex/pr8-closeout")
        self.assertTrue(item_before["worktree_behind"])

        # 一键迁移到独立状态分支并清理工作树冗余文件
        code, out, _ = run_cli(["--repo", str(self.repo), "state", "migrate", "--delete-worktree-copies"])
        self.assertEqual(code, 0, out)
        self.assertIn("codex/pr8-closeout", out)
        self.assertFalse(st_path.exists())
        self.assertTrue((self.repo / "docs" / "work" / "REQ-0001-onboarding" / "meta.toml").is_file())

        # 迁移后看板从 agent-team/state 读取，不再滞后
        snap_after = build_board_snapshot(AppContext(FRAMEWORK_ROOT, self.repo), include_checks=False)
        self.assertEqual(snap_after["meta"]["state_mode"], "branch")
        item_after = snap_after["pipeline"]["items"][0]
        self.assertEqual(item_after["state"], "closed")
        self.assertEqual(item_after["source"], "agent-team/state")
        self.assertFalse(item_after["worktree_behind"])

    def test_state_push_and_pull_between_clones(self) -> None:
        self._enable_branch_mode()
        self.commit_all("chore(state): enable branch mode\n\nWork-Item: none\nRole: human")

        bare = Path(self._tmp.name) / "origin.git"
        git(self.repo, "init", "--bare", str(bare))
        git(self.repo, "remote", "add", "origin", str(bare))
        git(self.repo, "push", "-u", "origin", "main")

        run_cli(["--repo", str(self.repo), "new", "req", "sync-test", "--title", "同步测试", "--tier", "S"])
        code, out, _ = run_cli(["--repo", str(self.repo), "state", "push"])
        self.assertEqual(code, 0, out)

        clone_b = Path(self._tmp.name) / "clone_b"
        git(self.repo, "clone", str(bare), str(clone_b))
        code, out, _ = run_cli(["--repo", str(clone_b), "state", "pull"])
        self.assertEqual(code, 0, out)
        code, out, _ = run_cli(["--repo", str(clone_b), "--json", "state", "show", "REQ-0001"])
        self.assertEqual(code, 0, out)
        self.assertEqual(json.loads(out)["header"]["title"], "同步测试")

    def test_board_serve_cross_branch_mutations_in_branch_mode(self) -> None:
        self._enable_branch_mode()
        self.commit_all("chore(state): enable branch mode\n\nWork-Item: none\nRole: human")

        # 在子分支创建工作项，再切回 main
        run_cli(["--repo", str(self.repo), "new", "req", "web-op", "--title", "看板跨分支操作", "--tier", "M", "--branch"])
        self.commit_all("docs(req): meta\n\nWork-Item: REQ-0001\nRole: cto")
        git(self.repo, "checkout", "main")

        ctx = AppContext(kit_root=FRAMEWORK_ROOT, repo_root=self.repo)
        server, token = create_board_server(ctx, host="127.0.0.1", port=0)
        port = server.server_port
        base = f"http://127.0.0.1:{port}"
        auth_hdr = {"X-AgentTeam-Token": token, "Origin": f"http://127.0.0.1:{port}"}
        t = threading.Thread(target=server.serve_forever, daemon=True)
        t.start()
        try:
            # 工作树在 main，但 branch 模式下直接通过看板 API 推进 REQ-0001 -> defining 应返回 200！
            st, body = _http_req(
                f"{base}/api/items/REQ-0001/transition",
                method="POST",
                payload={"to": "defining", "by": "human", "reason": "看板直接推进"},
                headers=auth_hdr,
            )
            self.assertEqual(st, 200, body.decode("utf-8"))
            self.assertEqual(json.loads(body.decode("utf-8"))["data"]["to"], "defining")
        finally:
            server.shutdown()
            server.server_close()
            t.join(timeout=3)

    def test_verify_merge_supports_meta_toml_in_branch_mode(self) -> None:
        self._enable_branch_mode()
        # 创建外置可信 policy 文件（启用 merge_targets = ["main"]）
        policy_path = Path(self._tmp.name) / "trusted-team.toml"
        policy_txt = (
            'framework = "agent-team@0.4.0"\n'
            '[paths]\nsensitive = ["**/auth/**"]\n'
            '[execution_gates]\nrepository = "org/demo"\nmerge_targets = ["main"]\n'
        )
        policy_path.write_text(policy_txt, encoding="utf-8")
        self.commit_all("chore(state): enable branch mode\n\nWork-Item: none\nRole: human")

        base_sha = git(self.repo, "rev-parse", "main").stdout.strip()
        run_cli(["--repo", str(self.repo), "new", "req", "gated", "--title", "门禁测试", "--tier", "S", "--branch"])
        run_cli(["--repo", str(self.repo), "state", "set", "REQ-0001", "merge_scope", '["src/**"]'])

        src_p = self.repo / "src" / "app.py"
        src_p.parent.mkdir(parents=True, exist_ok=True)
        src_p.write_text("x = 1\n", encoding="utf-8")
        self.commit_all("feat(app): change\n\nWork-Item: REQ-0001\nRole: dev")
        reviewed_sha = git(self.repo, "rev-parse", "HEAD").stdout.strip()

        wdir = self.repo / "docs" / "work" / "REQ-0001-gated"
        cand = {"repository": "org/demo", "target": "main", "base": base_sha, "commit": reviewed_sha}
        for role, art, fname in (("reviewer", "review", "review.md"), ("qa", "test-report", "test-report.md")):
            evp = wdir / "evidence" / role / "run.log"
            evp.parent.mkdir(parents=True, exist_ok=True)
            evp.write_text("pass\n", encoding="utf-8")
            secs = (
                "\n## 结论\n\n通过\n\n## 审查范围\n\n全部\n\n## 问题清单\n\n无\n\n## 检查清单结论\n\n通过\n"
                if art == "review"
                else "\n## 结论\n\n通过\n\n## 测试环境\n\n本地\n\n## AC 追溯矩阵\n\n通过\n\n## 缺陷清单\n\n无\n\n## 未覆盖说明\n\n无\n"
            )
            (wdir / fname).write_text(
                format_front_matter(
                    {
                        "work_item": "REQ-0001",
                        "artifact": art,
                        "author_role": role,
                        "status": "approved",
                        "round": 1,
                        "inputs": [],
                        "candidate": cand,
                        "evidence": [{"cmd": "check", "exit_code": 0, "log": f"evidence/{role}/run.log"}],
                    },
                    secs,
                ),
                encoding="utf-8",
            )
        self.commit_all("docs(verify): add reports\n\nWork-Item: REQ-0001\nRole: cto")
        head_sha = git(self.repo, "rev-parse", "HEAD").stdout.strip()

        # 确认工作树里没有 status.md，仅有 meta.toml，verify-merge 应通过！
        self.assertFalse((wdir / "status.md").exists())
        self.assertTrue((wdir / "meta.toml").is_file())
        code, out, _ = run_cli([
            "--repo", str(self.repo), "verify-merge",
            "--policy", str(policy_path),
            "--target", "main",
            "--target-ref", "refs/heads/main",
            "--base", base_sha,
            "--head", head_sha,
            "--result", head_sha,
            "--reviewed", reviewed_sha,
            "--work-item", "REQ-0001",
        ])
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
