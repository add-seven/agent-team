from __future__ import annotations

import json
import os
import threading
from urllib.request import urlopen
from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from helpers import FRAMEWORK_ROOT, RepoTestCase, run_cli
from lib.board_index import BoardIndex, DEVELOP, STATE, apply_receiver_rows, register_execution
from lib.board_server import create_board_server
from lib.context import AppContext, UsageError
from lib.board_receiver import digest, is_local_delivery, local_config, read_json
from lib.toml_io import format_front_matter


class BoardIndexTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix="agentteam-board-index-")
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        self.index = BoardIndex(root / "dashboard.sqlite3")
        self.local = root / "work"
        self.receiver = root / "receiver"
        for repo in (self.local, self.receiver):
            repo.mkdir()
            self.git(repo, "init", "-b", "develop")
            self.git(repo, "config", "user.name", "Index Test")
            self.git(repo, "config", "user.email", "index@example.test")
            self.commit(repo, "initial")
            self.git(repo, "branch", "agent-team/state")
        self.cfg = SimpleNamespace(receiver=self.receiver, repository="fixture/synthetic")
        self.ctx = SimpleNamespace(repo_root=self.local, state_branch="agent-team/state",
                                   state_mode="branch", delivery_mode="local")
        self.builds = 0

    def git(self, repo, *args):
        return subprocess.check_output(["git", "-C", str(repo), *args], stderr=subprocess.DEVNULL, text=True).strip()

    def commit(self, repo, msg):
        self.git(repo, "add", "--", ".")
        self.git(repo, "commit", "--allow-empty", "-m", msg)
        return self.git(repo, "rev-parse", "HEAD")

    def build(self, ctx, include_checks, receiver_closed=None):
        self.builds += 1
        rows = [{"id": "REQ-0001", "data": {"state": "merge_gate"}}]
        items = [{"id": r["id"], "state": r["data"]["state"], "updated": r["data"].get("updated")}
                 for r in apply_receiver_rows(rows, receiver_closed)]
        return {"generated_at": f"build-{self.builds}", "pipeline": {"items": items}, "meta": {}}

    def reload(self, **kwargs):
        with patch("lib.board_index.local_config", return_value=self.cfg):
            return self.index.read(self.ctx, self.build, **kwargs)

    def register_receipt(self, ticket="REQ-0001"):
        self.git(self.receiver, "switch", "develop")
        base = self.git(self.receiver, "rev-parse", DEVELOP)
        result = self.commit(self.receiver, "land product")
        self.git(self.receiver, "switch", "agent-team/state")
        payload = {"target": DEVELOP, "base": base, "result": result, "work_items": [ticket]}
        request = {"repository": self.cfg.repository, "kind": "integrate", "schema": 1, "payload": payload}
        token = digest(request)
        receipt = {"schema": 1, "repository": self.cfg.repository, "request": request, "request_id": token,
                   "operation": "integrate", "payload": payload, "outcome": "succeeded",
                   "approval": {"decision": "approved", "request_id": token, "approver": "test",
                                "quote": "synthetic fixture", "decided_at": "2026-12-13T00:00:00+00:00"},
                   "refs": {DEVELOP: {"old": base, "new": result}}}
        p = self.receiver / "delivery" / "receipts" / f"{token}.json"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(receipt), encoding="utf-8")
        self.commit(self.receiver, "add receipt")
        return token

    def close(self, token):
        self.git(self.receiver, "switch", "agent-team/state")
        p = self.receiver / "work" / "REQ-0001-fixture" / "status.md"
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(format_front_matter({"id": "REQ-0001", "state": "closed", "updated": "2026-12-13T00:00:00+00:00",
                                          "local_delivery_receipt": token}, ""), encoding="utf-8")
        self.commit(self.receiver, "close ticket")

    def state(self, data):
        return data["pipeline"]["items"][0]["state"]

    def test_same_versions_do_not_rebuild(self):
        self.assertEqual(self.state(self.reload()), "merge_gate")
        with patch("lib.board_index._closed_rows", side_effect=AssertionError("must not read markdown")):
            self.assertEqual(self.state(self.reload()), "merge_gate")
        self.assertEqual(self.builds, 1)
        self.reload(force=True)
        self.assertEqual(self.builds, 2)

    def test_receipt_alone_is_not_closed_then_receiver_state_alone_is_enough(self):
        self.reload()
        token = self.register_receipt()
        before = self.reload()
        self.assertEqual(self.state(before), "merge_gate")
        self.close(token)
        after = self.reload()
        self.assertEqual(self.state(after), "closed")
        self.assertEqual(before["meta"]["status_index"]["receiver_develop_version"],
                         after["meta"]["status_index"]["receiver_develop_version"])
        self.assertNotEqual(before["meta"]["status_index"]["receiver_state_version"],
                            after["meta"]["status_index"]["receiver_state_version"])

    def test_other_ticket_receipt_cannot_close_ticket(self):
        token = self.register_receipt("REQ-0002")
        self.close(token)
        self.assertEqual(self.state(self.reload()), "merge_gate")

    def test_receiver_unavailable_retains_last_verification(self):
        token = self.register_receipt()
        self.close(token)
        self.reload()
        last = self.reload()["meta"]["status_index"]["last_successful_source_check_at"]
        self.cfg.receiver = self.receiver / "absent"
        stale = self.reload()
        self.assertEqual(self.state(stale), "closed")
        self.assertTrue(stale["meta"]["status_index"]["stale"])
        self.assertEqual(stale["meta"]["status_index"]["last_successful_source_check_at"], last)
        self.assertEqual(self.builds, 1)

    def test_older_run_completion_does_not_override_and_formal_close_is_unchanged(self):
        self.close(self.register_receipt())
        self.assertEqual(self.state(self.reload()), "closed")
        def event(run, state):
            return register_execution(self.index.path, str(self.local.resolve()), "REQ-0001", run, state)

        event("older", "running")
        event("newer", "running")
        event("older", "failed")
        with patch("lib.board_index._closed_rows", side_effect=AssertionError("must not read markdown")):
            snapshot = self.reload()
            self.assertEqual(self.state(snapshot), "closed")
            self.assertEqual(snapshot["pipeline"]["items"][0]["execution"]["run_id"], "newer")
            self.assertEqual(snapshot["pipeline"]["items"][0]["execution"]["state"], "running")
            event("newer", "passed")
            self.assertEqual(self.reload()["pipeline"]["items"][0]["execution"]["state"], "passed")
        with self.assertRaises(UsageError):
            event("newer", "failed")
        with self.assertRaises(UsageError):
            event("missing-start", "passed")
        self.assertEqual(self.builds, 1)


class BoardReceiverCompatibilityTest(unittest.TestCase):
    def test_legacy_main_does_not_require_delivery_modules(self):
        self.assertFalse(is_local_delivery(SimpleNamespace(team={})))
        self.assertTrue(is_local_delivery(SimpleNamespace(team={"delivery": {"mode": "local"}})))
        ctx = SimpleNamespace(team={"delivery": {"mode": "local"}})
        with patch.dict("sys.modules", {"lib.local_delivery_work": None}):
            with self.assertRaisesRegex(ValueError, "没有受信本地接收适配器"):
                local_config(ctx)

    def test_receiver_json_must_be_canonicalizable(self):
        for malformed in ('{"a":1,"a":2}', '{"a":NaN}', '["not an object"]'):
            with self.assertRaises(ValueError):
                read_json(malformed.encode())


class BoardEventHttpTest(RepoTestCase):
    def test_cli_event_reaches_existing_board_http_on_warm_read(self):
        cfg = self.repo / ".agent-team" / "team.toml"
        cfg.write_text(cfg.read_text().replace('mode = "worktree"', 'mode = "branch"', 1))
        db = str(self.repo.parent / "events.sqlite3")
        with patch.dict(os.environ, {"AGENTTEAM_DASHBOARD_DB": db}):
            code, out, err = run_cli(["--repo", str(self.repo), "new", "req", "fixture",
                                      "--title", "Synthetic", "--tier", "M"])
            self.assertEqual(code, 0, (out, err))
            ctx = AppContext(kit_root=FRAMEWORK_ROOT, repo_root=self.repo)
            httpd, _ = create_board_server(ctx, port=0)
            thread = threading.Thread(target=httpd.serve_forever, daemon=True)
            thread.start()
            try:
                base = f"http://127.0.0.1:{httpd.server_port}"
                def api(path):
                    with urlopen(base + path, timeout=8) as response:
                        return json.load(response)

                before = api("/api/board")
                item = before["pipeline"]["items"][0]
                self.assertIsNone(item["execution"])
                for status in ("running", "passed"):
                    code, out, err = run_cli(["--repo", str(self.repo), "board-event", "--work-item", item["id"],
                                              "--run-id", "synthetic-ci-1", "--execution-state", status])
                    self.assertEqual(code, 0, (out, err))
                    with patch("lib.board_server.build_board_snapshot", side_effect=AssertionError("snapshot rebuilt")):
                        after = api("/api/board")["pipeline"]["items"][0]
                        self.assertEqual(after["execution"]["state"], status)
                        self.assertEqual(after["state"], item["state"])
                with patch("lib.board_data._collect_latest_sources", side_effect=AssertionError("full scan")):
                    detail = api("/api/items/" + item["id"])
                    self.assertEqual(detail["execution"]["state"], "passed")
                    self.assertEqual(detail["state"], item["state"])
                    self.assertEqual(detail["gates"], item["gates"])
                    self.assertEqual(detail["artifacts"], item["artifacts"])
                with patch("lib.board_data._target_branch_source", return_value=None):
                    legacy = api("/api/items/" + item["id"])
                    for field in ("history", "checks", "validation", "gates", "state", "execution"):
                        self.assertEqual(detail[field], legacy[field])
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join(2)


if __name__ == "__main__":
    unittest.main()
