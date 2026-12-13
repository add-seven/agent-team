"""本地轻量看板 Web 服务（纯标准库）与单文件静态 HTML 快照导出。"""

from __future__ import annotations

import argparse
import json
import secrets
import threading
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable
from urllib.parse import unquote, urlparse

from .board_data import _collect_latest_sources, build_board_snapshot, build_item_detail
from .board_index import BoardIndex
from .board_receiver import is_local_delivery
from .context import AppContext, UsageError
from .git_utils import GitError, list_dirty_work_files
from .state_cmd import cmd_check, cmd_transition
from .toml_io import FrontMatterError
from .validate_cmd import cmd_validate
from .workitem_cmd import cmd_gate, cmd_new

_MAX_BODY_BYTES = 1024 * 1024  # 1 MiB
_ALLOWED_ASSETS = {
    "styles.css": "text/css; charset=utf-8",
    "app.js": "application/javascript; charset=utf-8",
}


class _CaptureContext(AppContext):
    """线程安全的 CLI 上下文：拦截 emit() 而不触碰全局 stdout。"""

    def __init__(self, kit_root: Path, repo_root: Path) -> None:
        super().__init__(kit_root=kit_root, repo_root=repo_root, json_output=False)
        self.captured_text: list[str] = []
        self.captured_data: Any = None

    def emit(self, text: str, data: Any = None) -> None:
        self.captured_text.append(text)
        self.captured_data = data


def _ui_dir(ctx: AppContext) -> Path:
    return ctx.kit_root / "scripts" / "board_ui"


def _safe_json_for_script(obj: Any) -> str:
    """安全序列化 JSON 以嵌入 HTML <script> 标签，防止 </script> 或 <!-- 注入。"""
    raw = json.dumps(obj, ensure_ascii=False)
    return raw.replace("</", "<\\/").replace("<!--", "<\\!--")


def render_static_html(ctx: AppContext) -> str:
    """生成自包含、离线可打开的静态只读 HTML 看板。"""
    ui = _ui_dir(ctx)
    html_tpl = (ui / "index.html").read_text(encoding="utf-8")
    css_txt = (ui / "styles.css").read_text(encoding="utf-8")
    js_txt = (ui / "app.js").read_text(encoding="utf-8")

    snapshot = build_board_snapshot(ctx, include_checks=True)
    cfg_json = _safe_json_for_script({"mode": "static", "token": ""})
    snap_json = _safe_json_for_script(snapshot)

    html = html_tpl.replace(
        '<link rel="stylesheet" href="/assets/styles.css" />',
        f"<style>\n{css_txt}\n</style>",
    )
    html = html.replace(
        "<!-- AGENTTEAM_BOOTSTRAP -->",
        (
            f"<script>window.__AGENTTEAM_CONFIG__ = {cfg_json};</script>\n"
            f'<script id="agentteam-snapshot" type="application/json">{snap_json}</script>'
        ),
    )
    html = html.replace(
        '<script src="/assets/app.js"></script>',
        f"<script>\n{js_txt}\n</script>",
    )
    return html


def write_static_html(ctx: AppContext, dest_path: Path) -> Path:
    """写出静态单文件 HTML 看板。"""
    html = render_static_html(ctx)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    dest_path.write_text(html, encoding="utf-8")
    return dest_path


def _check_worktree_mutable(ctx: AppContext, work_id: str) -> tuple[bool, int, dict[str, Any]]:
    if ctx.state_mode == "branch":
        it = ctx.state_store.find_item(work_id)
        if it is None:
            return False, 404, {"ok": False, "error": f"状态分支 '{ctx.state_branch}' 中未找到工作项 {work_id}"}
        return True, 200, {}
    recs = _collect_latest_sources(ctx)
    target = next((r for r in recs if r["id"] == work_id), None)
    if target is None:
        return False, 404, {"ok": False, "error": f"未找到工作项 {work_id}"}
    if not target["can_mutate"]:
        src_br = target["source"]
        return False, 409, {
            "ok": False,
            "error": f"工作项 {work_id} 最新状态位于分支 '{src_br}'（非当前 worktree），请先执行 `git checkout {src_br}` 后再操作",
            "source_branch": src_br,
        }
    return True, 200, {}


def create_board_server(
    ctx: AppContext,
    host: str = "127.0.0.1",
    port: int = 8765,
) -> tuple[ThreadingHTTPServer, str]:
    """创建本地看板 HTTP 服务器与会话随机 CSRF Token（便于测试与 serve_board 复用）。"""
    token = secrets.token_urlsafe(24)
    write_lock = threading.Lock()
    index = BoardIndex()
    kit_root = ctx.kit_root
    repo_root = ctx.repo_root
    ui_root = _ui_dir(ctx)

    def _fresh_ctx() -> _CaptureContext:
        return _CaptureContext(kit_root=kit_root, repo_root=repo_root)

    def _run_cli(fn: Callable[[AppContext, Any], int], ns: argparse.Namespace) -> tuple[int, dict[str, Any]]:
        c = _fresh_ctx()
        try:
            code = int(fn(c, ns))
            return code, {
                "ok": code == 0,
                "exit_code": code,
                "output": "\n".join(c.captured_text),
                "data": c.captured_data,
                "dirty_work_files": list_dirty_work_files(repo_root),
            }
        except (UsageError, FrontMatterError, GitError) as exc:
            return 2, {
                "ok": False,
                "exit_code": 2,
                "error": str(exc),
                "dirty_work_files": list_dirty_work_files(repo_root),
            }

    class BoardHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, format: str, *args: Any) -> None:
            # 保持控制台输出干净，不刷屏
            return

        def _send_bytes(self, status: int, body: bytes, content_type: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _send_json(self, status: int, payload: Any) -> None:
            raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self._send_bytes(status, raw, "application/json; charset=utf-8")

        def _validate_post_security(self) -> tuple[bool, str]:
            hdr_tok = self.headers.get("X-AgentTeam-Token", "")
            if not hdr_tok or not secrets.compare_digest(hdr_tok, token):
                return False, "缺少或非法的 CSRF Token（X-AgentTeam-Token）"

            allowed_hosts = {"127.0.0.1", "localhost", host}
            srv_port = self.server.server_port
            for hdr_name in ("Origin", "Referer"):
                val = self.headers.get(hdr_name)
                if not val:
                    continue
                parsed = urlparse(val)
                if parsed.hostname not in allowed_hosts:
                    return False, f"非法的 {hdr_name} 来源主机: {parsed.hostname}"
                if parsed.port is not None and parsed.port != srv_port:
                    return False, f"非法的 {hdr_name} 来源端口: {parsed.port}"
            return True, ""

        def _read_json_body(self) -> tuple[dict[str, Any] | None, int, str]:
            raw_len = self.headers.get("Content-Length", "0")
            try:
                length = int(raw_len)
            except ValueError:
                return None, 400, "非法 Content-Length"
            if length < 0 or length > _MAX_BODY_BYTES:
                return None, 413, "请求体过大"
            if length == 0:
                return {}, 200, ""
            raw = self.rfile.read(length)
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except Exception:
                return None, 400, "请求体不是合法 JSON"
            if not isinstance(parsed, dict):
                return None, 400, "JSON 根对象必须为字典"
            return parsed, 200, ""

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path)

            if path in ("/", "/index.html"):
                html_tpl = (ui_root / "index.html").read_text(encoding="utf-8")
                cfg_json = _safe_json_for_script({"mode": "serve", "token": token})
                html = html_tpl.replace(
                    "<!-- AGENTTEAM_BOOTSTRAP -->",
                    f"<script>window.__AGENTTEAM_CONFIG__ = {cfg_json};</script>",
                )
                self._send_bytes(HTTPStatus.OK, html.encode("utf-8"), "text/html; charset=utf-8")
                return

            if path.startswith("/assets/"):
                name = path[len("/assets/"):]
                if name in _ALLOWED_ASSETS:
                    ap = ui_root / name
                    if ap.is_file():
                        self._send_bytes(HTTPStatus.OK, ap.read_bytes(), _ALLOWED_ASSETS[name])
                        return
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "资源不存在"})
                return

            if path == "/api/board":
                try:
                    snap = index.read(_fresh_ctx(), build_board_snapshot)
                    self._send_json(HTTPStatus.OK, snap)
                except Exception as exc:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})
                return

            if path.startswith("/api/items/"):
                work_id = path[len("/api/items/"):].strip("/")
                if not work_id or "/" in work_id:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "非法工作项 ID"})
                    return
                try:
                    fresh = _fresh_ctx()
                    detail = None
                    if is_local_delivery(fresh):
                        snap = index.read(fresh, build_board_snapshot)
                        row = next((item for item in snap["pipeline"]["items"] if item["id"] == work_id), None)
                        fidelity = snap["meta"]["status_index"]
                        if fidelity["stale"] and row is None:
                            self._send_json(HTTPStatus.SERVICE_UNAVAILABLE,
                                            {"ok": False, "error": "接收仓不可读，且上次快照没有这一项"})
                            return
                        if row is not None and (row.get("formal_state") or fidelity["stale"]):
                            detail = {**row, "validation": [], "dirty_work_files": snap["meta"]["dirty_work_files"],
                                      "status_index": fidelity}
                    if detail is None:
                        detail = build_item_detail(fresh, work_id)
                        if detail is not None and fresh.state_mode == "branch":
                            detail["execution"] = index.execution_for(fresh, work_id)
                        # A fresh bare checkout's unverified closed row cannot outrun the indexed authority view.
                        if detail is not None and is_local_delivery(fresh) and detail["state"] == "closed":
                            detail.update(state="closeout_unverified", state_label="待核实结项", bucket="in_progress",
                                          formal_state="unverified", can_mutate=False)
                    if detail is None:
                        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": f"未找到工作项 {work_id}"})
                        return
                    self._send_json(HTTPStatus.OK, detail)
                except Exception as exc:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"ok": False, "error": str(exc)})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "路径不存在"})

        def do_POST(self) -> None:
            ok_sec, sec_err = self._validate_post_security()
            if not ok_sec:
                self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": sec_err})
                return

            body, st_code, body_err = self._read_json_body()
            if body is None:
                self._send_json(st_code, {"ok": False, "error": body_err})
                return

            parsed = urlparse(self.path)
            path = unquote(parsed.path).rstrip("/")
            parts = [p for p in path.split("/") if p]

            # POST /api/items -> 新建 / 分诊工作项
            if parts == ["api", "items"]:
                wi_type = str(body.get("type", "")).strip()
                slug = str(body.get("slug", "")).strip()
                title = str(body.get("title", "")).strip()
                if not wi_type or not slug or not title:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "type、slug、title 为必填项"})
                    return
                ns = argparse.Namespace(
                    type=wi_type,
                    slug=slug,
                    title=title,
                    tier=str(body.get("tier", "M") or "M"),
                    priority=str(body.get("priority", "P1") or "P1"),
                    ui=bool(body.get("ui", False)),
                    sensitive=bool(body.get("sensitive", False)),
                    severity=str(body.get("severity", "") or ""),
                    parent=str(body.get("parent", "") or ""),
                    branch=bool(body.get("branch", False)),
                )
                with write_lock:
                    code, resp = _run_cli(cmd_new, ns)
                self._send_json(HTTPStatus.CREATED if code == 0 else HTTPStatus.BAD_REQUEST, resp)
                return

            # 其余路径：/api/items/<id>/<action...>
            if len(parts) < 4 or parts[0] != "api" or parts[1] != "items":
                self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "路径不存在"})
                return

            work_id = parts[2]
            action = "/".join(parts[3:])

            # POST /api/items/<id>/validate
            if action == "validate":
                with write_lock:
                    mutable, m_status, m_err = _check_worktree_mutable(_fresh_ctx(), work_id)
                    if not mutable:
                        self._send_json(m_status, m_err)
                        return
                    ns = argparse.Namespace(ids=[work_id], all=False, artifact=body.get("artifact") or None)
                    code, resp = _run_cli(cmd_validate, ns)
                self._send_json(HTTPStatus.OK, resp)
                return

            # POST /api/items/<id>/check
            if action == "check":
                with write_lock:
                    mutable, m_status, m_err = _check_worktree_mutable(_fresh_ctx(), work_id)
                    if not mutable:
                        self._send_json(m_status, m_err)
                        return
                    ns = argparse.Namespace(id=work_id, to=body.get("to") or None)
                    code, resp = _run_cli(cmd_check, ns)
                self._send_json(HTTPStatus.OK, resp)
                return

            # POST /api/items/<id>/gate/request
            if action == "gate/request":
                gate_id = str(body.get("gate", "")).strip()
                if not gate_id:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "缺少 gate 参数"})
                    return
                with write_lock:
                    mutable, m_status, m_err = _check_worktree_mutable(_fresh_ctx(), work_id)
                    if not mutable:
                        self._send_json(m_status, m_err)
                        return
                    ns = argparse.Namespace(gate_action="request", id=work_id, gate=gate_id)
                    code, resp = _run_cli(cmd_gate, ns)
                self._send_json(HTTPStatus.OK if code == 0 else HTTPStatus.BAD_REQUEST, resp)
                return

            # POST /api/items/<id>/gate/record
            if action == "gate/record":
                gate_id = str(body.get("gate", "")).strip()
                decision = str(body.get("decision", "")).strip()
                approver = str(body.get("approver", "")).strip()
                quote = str(body.get("quote", "")).strip()
                if not gate_id or decision not in ("approved", "rejected") or not approver or not quote:
                    self._send_json(
                        HTTPStatus.BAD_REQUEST,
                        {"ok": False, "error": "gate、decision(approved/rejected)、approver、quote 均为必填项"},
                    )
                    return
                with write_lock:
                    c_chk = _fresh_ctx()
                    gate_cfg = c_chk.contracts.get("gates", {}).get(gate_id)
                    if not gate_cfg:
                        self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": f"未知闸门: {gate_id}"})
                        return
                    if gate_cfg.get("human_channel") == "platform":
                        if not bool(body.get("platform_confirmed")):
                            self._send_json(
                                HTTPStatus.BAD_REQUEST,
                                {"ok": False, "error": "platform 闸门必须先在代码托管平台/CI 亲自完成操作并勾选确认"},
                            )
                            return
                        if not approver.startswith("platform:"):
                            self._send_json(
                                HTTPStatus.BAD_REQUEST,
                                {"ok": False, "error": "platform 闸门的 approver 必须以 'platform:' 开头"},
                            )
                            return
                    mutable, m_status, m_err = _check_worktree_mutable(c_chk, work_id)
                    if not mutable:
                        self._send_json(m_status, m_err)
                        return
                    ns = argparse.Namespace(
                        gate_action="record",
                        id=work_id,
                        gate=gate_id,
                        decision=decision,
                        approver=approver,
                        quote=quote,
                    )
                    code, resp = _run_cli(cmd_gate, ns)
                self._send_json(HTTPStatus.OK if code == 0 else HTTPStatus.BAD_REQUEST, resp)
                return

            # POST /api/items/<id>/transition
            if action == "transition":
                to_state = str(body.get("to", "")).strip()
                by_role = str(body.get("by", "human") or "human").strip()
                reason = str(body.get("reason", "")).strip()
                if not to_state or not reason:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "to 与 reason 为必填项"})
                    return
                if by_role not in ("human", "cto"):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "by 仅允许 human 或 cto"})
                    return
                with write_lock:
                    mutable, m_status, m_err = _check_worktree_mutable(_fresh_ctx(), work_id)
                    if not mutable:
                        self._send_json(m_status, m_err)
                        return
                    ns = argparse.Namespace(
                        id=work_id,
                        to=to_state,
                        by=by_role,
                        reason=reason,
                        dry_run=bool(body.get("dry_run", False)),
                        blocked_reason=str(body.get("blocked_reason", "") or ""),
                        unblock_by=str(body.get("unblock_by", "") or ""),
                    )
                    code, resp = _run_cli(cmd_transition, ns)
                self._send_json(HTTPStatus.OK if code == 0 else HTTPStatus.BAD_REQUEST, resp)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": f"未知操作: {action}"})

    server = ThreadingHTTPServer((host, port), BoardHandler)
    return server, token


def serve_board(
    ctx: AppContext,
    host: str = "127.0.0.1",
    port: int = 8765,
    open_browser: bool = True,
) -> int:
    """启动本地交互式看板 Web 服务，按 Ctrl+C 退出。"""
    server, _token = create_board_server(ctx, host=host, port=port)
    actual_port = server.server_port
    url = f"http://{host}:{actual_port}/"
    print(f"✓ agent-team 进度看板已启动: {url}")
    if host not in ("127.0.0.1", "localhost"):
        print("! 警告: 当前监听非回环地址，请注意本地写操作权限边界。")
    print("  按 Ctrl+C 停止服务（写操作仅修改当前 worktree，不自动 git commit/push）。")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止看板服务。")
    finally:
        server.server_close()
    return 0
