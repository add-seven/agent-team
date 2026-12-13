"""Read-only Git authority reconciliation and a local SQLite dashboard projection."""
from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import threading
from typing import Any

from .context import UsageError
from .git_utils import GitError
from .board_receiver import OID, SHA256, WORK_ITEM, digest, is_local_delivery, local_config, read_json
from .toml_io import FrontMatterError, parse_front_matter

DEVELOP = "refs/heads/develop"
STATE = "refs/heads/agent-team/state"
STATUS_PATH = re.compile(r"work/((?:REQ|BUG|DEBT|INC)-[0-9]{4})-[^/]+/status\.md")
RECEIPT_PATH = re.compile(r"delivery/receipts/([0-9a-f]{64})\.json")
RUN_ID = re.compile(r"[0-9A-Za-z][0-9A-Za-z_.:-]{0,127}")
RUN_STATES = {"running", "passed", "failed"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "--no-replace-objects", "-C", str(repo), *args],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, timeout=15,
        env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"},
    )


def _ref(repo: Path, name: str) -> str | None:
    p = _git(repo, "rev-parse", "--verify", name)
    v = p.stdout.decode("ascii", errors="replace").strip()
    return v if p.returncode == 0 and OID.fullmatch(v) else None


def _closure(repo: Path, develop: str, repository: str, ticket: str, token: str, raw: bytes) -> str | None:
    try:
        receipt = read_json(raw)
        request, approval, payload = (receipt[k] for k in ("request", "approval", "payload"))
        kind = request["kind"]
        base, result = payload["base"], payload["result"]
        work = payload["work_items"]
        valid = (
            type(receipt["schema"]) is int and receipt["schema"] == 1
            and type(request["schema"]) is int and request["schema"] == 1
            and receipt["repository"] == request["repository"] == repository
            and receipt["request_id"] == approval["request_id"] == token == digest(request)
            and receipt["outcome"] == "succeeded" and kind in {"integrate", "backflow"}
            and receipt["operation"] == kind and payload == request["payload"]
            and approval["decision"] == "approved"
            and all(isinstance(approval.get(k), str) and approval[k].strip()
                    for k in ("approver", "quote", "decided_at"))
            and payload["target"] == DEVELOP and isinstance(work, list) and ticket in work
            and all(isinstance(x, str) for x in (base, result))
            and OID.fullmatch(base) and OID.fullmatch(result)
            and receipt["refs"] == {DEVELOP: {"old": base, "new": result}}
        )
        if valid and _git(repo, "merge-base", "--is-ancestor", result, develop).returncode == 0:
            return result
    except (KeyError, TypeError, AttributeError, ValueError):
        pass
    return None


def _closed_rows(repo: Path, state_commit: str, develop: str, repository: str) -> dict[str, dict[str, Any]]:
    # Reuse the existing binary-safe batch protocol, rather than one process per status/receipt.
    from .state_store import _batch_cat_blobs, _parse_ls_tree_z
    tree = _git(repo, "ls-tree", "-rz", state_commit, "--", "work", "delivery/receipts")
    if tree.returncode:
        raise OSError("无法读取正式接收状态对象")
    entries = {
        path: value for path, value in _parse_ls_tree_z(tree.stdout).items()
        if STATUS_PATH.fullmatch(path) or RECEIPT_PATH.fullmatch(path)
    }
    blobs = _batch_cat_blobs(repo, [value[1] for value in entries.values()])
    receipts = {
        match[1]: blobs[value[1]].encode("utf-8")
        for path, value in entries.items()
        if (match := RECEIPT_PATH.fullmatch(path)) and value[1] in blobs
    }
    closed: dict[str, dict[str, Any]] = {}
    seen: set[str] = set()
    for path, value in entries.items():
        match = STATUS_PATH.fullmatch(path)
        if not match or value[1] not in blobs:
            continue
        ticket = match[1]
        if ticket in seen:
            raise ValueError("正式接收仓存在重复工作项 ID")
        seen.add(ticket)
        try:
            data, body = parse_front_matter(blobs[value[1]])
        except FrontMatterError as exc:
            raise ValueError("正式接收状态格式无效") from exc
        token = data.get("local_delivery_receipt")
        if data.get("id") != ticket or data.get("state") != "closed" or not isinstance(token, str):
            continue
        if SHA256.fullmatch(token) and token in receipts:
            result = _closure(repo, develop, repository, ticket, token, receipts[token])
            if result:
                closed[ticket] = {"data": data, "body": body, "receipt": token, "result": result,
                                  "dir_name": path.split("/")[1]}
    return closed


def apply_receiver_rows(records, closed, ctx=None):
    """View-only rows; do not replace a live workflow or change mutation authority."""
    if closed is None:
        return records
    result = []
    for record in records:
        official = closed.get(record["id"])
        if official:
            data = {**record["data"], **official["data"]}
            record = {**record, "data": data, "body": official["body"], "source": "receiver",
                      "can_mutate": False, "formal_state": "verified",
                      "delivery_receipt": official["receipt"], "delivery_result": official["result"]}
        elif record["data"].get("state") == "closed":
            record = {**record, "data": {**record["data"], "state": "closeout_unverified"},
                      "can_mutate": False, "formal_state": "unverified"}
        result.append(record)
    if ctx is not None:
        from .board_data import _WorkItemSource
        known = {record["id"] for record in result}
        for ticket in sorted(set(closed) - known):
            official = closed[ticket]
            data, dirname = official["data"], official["dir_name"]
            source = _WorkItemSource(ctx.repo_root, "", f"docs/work/{dirname}")
            result.append({"id": ticket, "data": data, "body": official["body"], "source": "receiver",
                           "dir_name": dirname, "source_obj": source, "updated": data.get("updated", ""),
                           "in_worktree": False, "can_mutate": False, "formal_state": "verified",
                           "delivery_receipt": official["receipt"], "delivery_result": official["result"]})
    return result


def _default_db() -> Path:
    path = os.environ.get("AGENTTEAM_DASHBOARD_DB")
    if path:
        return Path(path).expanduser()
    state_home = os.environ.get("XDG_STATE_HOME")
    return (Path(state_home) if state_home else Path.home() / ".local" / "state") / "agent-team" / "dashboard-v1.sqlite3"


@contextmanager
def _db(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if not path.exists():
        try:
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            os.close(fd)
        except FileExistsError:
            pass
    with closing(sqlite3.connect(path, timeout=5)) as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS dashboard_snapshots(
                project TEXT PRIMARY KEY, version TEXT NOT NULL, payload TEXT NOT NULL,
                built_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS dashboard_source_checks(
                project TEXT PRIMARY KEY, checked_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS dashboard_items(
                project TEXT NOT NULL, ticket TEXT NOT NULL, state TEXT NOT NULL,
                updated TEXT, PRIMARY KEY(project, ticket));
            CREATE TABLE IF NOT EXISTS dashboard_runs(
                sequence INTEGER PRIMARY KEY,
                project TEXT NOT NULL, ticket TEXT NOT NULL, run_id TEXT NOT NULL,
                state TEXT NOT NULL CHECK (state IN ('running','passed','failed')),
                started_at TEXT NOT NULL, updated_at TEXT NOT NULL,
                UNIQUE(project, ticket, run_id));
            CREATE INDEX IF NOT EXISTS dashboard_runs_latest
                ON dashboard_runs(project, ticket, sequence DESC);
            CREATE TABLE IF NOT EXISTS dashboard_events(
                project TEXT NOT NULL, event_id TEXT NOT NULL, ticket TEXT NOT NULL,
                happened_at TEXT NOT NULL, kind TEXT NOT NULL, state TEXT NOT NULL,
                PRIMARY KEY(project, event_id));
        """)
        yield conn


def _event(conn, project: str, ticket: str, identity: str, at: str, kind: str, state: str):
    eid = hashlib.sha256(f"{ticket}\0{kind}\0{identity}".encode()).hexdigest()
    conn.execute("INSERT OR IGNORE INTO dashboard_events VALUES(?,?,?,?,?,?)",
                 (project, eid, ticket, at, kind, state))


def _record_event(ctx, ticket, identity, at, kind, state):
    try:
        with _db(_default_db()) as conn:
            _event(conn, str(ctx.repo_root.resolve()), ticket, identity, at, kind, state)
            conn.commit()
    except (OSError, sqlite3.Error):
        pass  # Reconcile from committed source versions on the next read.


def record_committed_transition(ctx, ticket: str, state: str, at: str):
    """Best effort event mirror, after the Git state store accepted the transition."""
    if ctx.state_mode == "branch":
        _record_event(ctx, ticket, at, at, "transition", state)


def record_delivery_result(ctx, action: str, result):
    """Mirror successful authoritative command results; receipt alone is not closeout."""
    token = result.get("request_id")
    if not isinstance(token, str) or not SHA256.fullmatch(token):
        return
    if action == "close" and result.get("ok") is True and result.get("state") == "closed":
        ticket = result.get("work_item")
        if isinstance(ticket, str):
            _record_event(ctx, ticket, token, _now(), "verified_receiver_closeout", "closed")
    elif action == "execute" and result.get("outcome") == "succeeded":
        payload = result.get("payload", {})
        if payload.get("target") == DEVELOP and result.get("operation") in {"integrate", "backflow"}:
            for ticket in payload.get("work_items", ()):
                _record_event(ctx, ticket, token, result.get("executed_at") or _now(),
                              "verified_receiver_landing", "landed")


def _run_state(row):
    return {"state": row[0], "run_id": row[1], "started_at": row[2], "updated_at": row[3],
            "source": "registered_local_runner"}


def _with_execution(conn, project, snapshot):
    # Immutable run sequence is assigned at start, not finish. Late completion cannot change latest run.
    rows = conn.execute("""
        SELECT ticket,state,run_id,started_at,updated_at FROM dashboard_runs WHERE sequence IN (
            SELECT MAX(sequence) FROM dashboard_runs WHERE project=? GROUP BY ticket
        )
    """, (project,)).fetchall()
    execution = {row[0]: _run_state(row[1:]) for row in rows}
    for item in snapshot["pipeline"]["items"]:
        item["execution"] = execution.get(item["id"])
    return snapshot


def register_execution(path: Path, project: str, ticket: str, run_id: str, state: str):
    if not WORK_ITEM.fullmatch(ticket) or not RUN_ID.fullmatch(run_id) or state not in RUN_STATES:
        raise UsageError("无效的工作项 ID、运行 ID 或执行状态")
    with _db(path) as conn:
        conn.execute("BEGIN IMMEDIATE")
        existing = conn.execute(
            "SELECT state,run_id,started_at,updated_at FROM dashboard_runs WHERE project=? AND ticket=? AND run_id=?",
            (project, ticket, run_id),
        ).fetchone()
        if existing and existing[0] == state:
            return _run_state(existing)
        if not existing and state != "running":
            raise UsageError("须先登记该运行的 running，再登记测试结果")
        if existing and (existing[0] != "running" or state == "running"):
            raise UsageError("已结束的运行不能改写；重试请使用新的运行 ID")
        now = _now()
        if existing:
            conn.execute(
                "UPDATE dashboard_runs SET state=?,updated_at=? WHERE project=? AND ticket=? AND run_id=?",
                (state, now, project, ticket, run_id),
            )
            started_at = existing[2]
        else:
            conn.execute("INSERT INTO dashboard_runs(project,ticket,run_id,state,started_at,updated_at) VALUES(?,?,?,?,?,?)",
                         (project, ticket, run_id, state, now, now))
            started_at = now
        _event(conn, project, ticket, f"{run_id}:{state}", now, "test_execution", state)
        conn.commit()
        return _run_state((state, run_id, started_at, now))


def cmd_board_event(ctx, args):
    if ctx.state_mode != "branch":
        raise UsageError("测试运行登记只支持分支状态模式")
    if not WORK_ITEM.fullmatch(args.work_item) or ctx.state_store.find_item(args.work_item) is None:
        raise UsageError("工作项不存在于该项目的状态分支")
    try:
        event = register_execution(_default_db(), str(ctx.repo_root.resolve()), args.work_item,
                                   args.run_id, args.execution_state)
    except (OSError, sqlite3.Error) as exc:
        raise UsageError("无法写入看板运行索引") from exc
    ctx.emit(f"{args.work_item} / {args.run_id}: {event['state']}（仅执行状态）",
             {"work_item": args.work_item, "execution": event})
    return 0


def indexed_projects(db_path: Path | None = None):
    """List only already-indexed project snapshots; never discover or read other repositories."""
    path = db_path or _default_db()
    if not path.is_file():
        return []
    with _db(path) as conn:
        rows = conn.execute("""
            SELECT s.project,s.payload,s.built_at,c.checked_at FROM dashboard_snapshots s
            LEFT JOIN dashboard_source_checks c ON c.project=s.project ORDER BY s.project
        """).fetchall()
    projects = []
    for project, raw, built_at, checked_at in rows:
        snap = json.loads(raw)
        projects.append({
            "project_key": project,
            "project_name": snap.get("meta", {}).get("project_name", Path(project).name),
            "snapshot_generated_at": built_at,
            "last_successful_source_check_at": checked_at,
            "verification": "cached_not_live",
            "buckets": snap.get("summary", {}).get("buckets", {}),
        })
    return projects


class BoardIndex:
    """The DB holds a rebuildable view, not workflow or approval authority."""

    def __init__(self, db_path: Path | None = None):
        self.path = db_path or _default_db()
        self.lock = threading.Lock()

    def _source(self, ctx):
        state = _ref(ctx.repo_root, f"refs/heads/{ctx.state_branch}")
        if state is None:
            raise OSError("本地状态分支不可读")
        if not is_local_delivery(ctx):
            return (state,), None
        cfg = local_config(ctx)
        official_state, develop = _ref(cfg.receiver, STATE), _ref(cfg.receiver, DEVELOP)
        if not official_state or not develop:
            raise OSError("正式接收状态或 develop 不可读")
        return (state, str(cfg.receiver), cfg.repository, official_state, develop), cfg

    def execution_for(self, ctx, ticket):
        """Read the newest run for a single drawer without rebuilding the board."""
        with _db(self.path) as conn:
            row = conn.execute(
                "SELECT state,run_id,started_at,updated_at FROM dashboard_runs "
                "WHERE project=? AND ticket=? ORDER BY sequence DESC LIMIT 1",
                (str(ctx.repo_root.resolve()), ticket),
            ).fetchone()
            return _run_state(row) if row else None

    @staticmethod
    def _decorate(snapshot, checked_at, ok, reason=None):
        meta = snapshot.setdefault("meta", {})
        old = meta.get("status_index", {})
        meta["status_index"] = {
            **old, "source_checked_at": checked_at,
            "last_successful_source_check_at": checked_at if ok else old.get("last_successful_source_check_at"),
            "stale": not ok, "reason": reason,
        }
        return snapshot

    @staticmethod
    def _remember_check(conn, project, checked_at):
        conn.execute("INSERT OR REPLACE INTO dashboard_source_checks VALUES (?,?)", (project, checked_at))
        conn.commit()

    def read(self, ctx, build, force: bool = False):
        if ctx.state_mode != "branch":
            if is_local_delivery(ctx):
                raise UsageError("正式接收看板要求项目使用分支状态模式")
            return build(ctx, include_checks=True)
        project = str(ctx.repo_root.resolve())
        checked_at = _now()
        with self.lock, _db(self.path) as conn:
            previous = conn.execute("SELECT version,payload,built_at FROM dashboard_snapshots WHERE project=?",
                                    (project,)).fetchone()
            last_check = conn.execute("SELECT checked_at FROM dashboard_source_checks WHERE project=?",
                                      (project,)).fetchone()
            def cached(ok, reason=None):
                payload = json.loads(previous[1])
                if last_check:
                    payload["meta"]["status_index"]["last_successful_source_check_at"] = last_check[0]
                if ok:
                    self._remember_check(conn, project, checked_at)
                return _with_execution(conn, project, self._decorate(payload, checked_at, ok, reason))

            for _ in range(2):
                try:
                    version, cfg = self._source(ctx)
                    key = _json(version)
                    if previous and previous[0] == key and not force:
                        return cached(True)
                    closed = _closed_rows(cfg.receiver, version[-2], version[-1], cfg.repository) if cfg else None
                    snapshot = build(ctx, include_checks=True, receiver_closed=closed)
                    # Do not cache a mixed view when another actor advances a source mid-read.
                    confirmed, _ = self._source(ctx)
                    if version != confirmed:
                        continue
                except (GitError, OSError, ValueError, subprocess.SubprocessError):
                    if previous:
                        return cached(False, "当前状态源不可读；保留上次核实结果")
                    raise
                snapshot = self._decorate(snapshot, checked_at, True)
                snapshot["meta"]["status_index"].update({
                    "checkout_state_version": version[0],
                    "receiver_state_version": version[-2] if cfg else None,
                    "receiver_develop_version": version[-1] if cfg else None,
                })
                rows = [(project, row["id"], row["state"], row.get("updated"))
                        for row in snapshot["pipeline"]["items"]]
                conn.execute("DELETE FROM dashboard_items WHERE project=?", (project,))
                conn.executemany("INSERT INTO dashboard_items VALUES(?,?,?,?)", rows)
                for ticket, row in (closed or {}).items():
                    _event(conn, project, ticket, row["receipt"], row["data"].get("updated") or checked_at,
                           "verified_receiver_closeout", "closed")
                conn.execute("INSERT OR REPLACE INTO dashboard_snapshots VALUES(?,?,?,?)",
                             (project, key, _json(snapshot), snapshot.get("generated_at", checked_at)))
                self._remember_check(conn, project, checked_at)
                return _with_execution(conn, project, snapshot)
            if previous:
                return cached(False, "状态版本在构建期间发生变化")
            raise OSError("状态版本在构建期间发生变化，无可用上次快照")
