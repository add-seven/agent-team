"""运行上下文、配置加载、工作项查找与适用性判定。"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .git_utils import file_short_hash, find_repo_root
from .toml_io import load_toml_file, parse_front_matter

WORK_ITEM_ID_RE = re.compile(r"^(REQ|BUG|DEBT|INC)-(\d{4})$")
VALID_TYPES = ("req", "bug", "debt", "inc")
VALID_TIERS = ("S", "M", "L")
VALID_PRIORITIES = ("P0", "P1", "P2", "P3")
VALID_SEVERITIES = ("S1", "S2", "S3", "S4")


class UsageError(RuntimeError):
    """CLI 用法或配置错误（对应退出码 2）。"""


@dataclass
class CheckResult:
    """单条检查结果。"""

    status: str  # "pass" | "fail" | "skip" | "warn"
    label: str
    detail: str = ""

    def format_line(self) -> str:
        icon = {"pass": "✓", "fail": "✗", "skip": "-", "warn": "!"}[self.status]
        if self.detail:
            return f"  {icon} {self.label}: {self.detail}"
        return f"  {icon} {self.label}"

    def to_dict(self) -> dict[str, str]:
        return {"status": self.status, "label": self.label, "detail": self.detail}


@dataclass
class AppContext:
    """CLI 运行上下文。"""

    kit_root: Path
    repo_root: Path
    json_output: bool = False
    _contracts: dict[str, Any] | None = field(default=None, repr=False)
    _states: dict[str, Any] | None = field(default=None, repr=False)
    _team: dict[str, Any] | None = field(default=None, repr=False)
    _role_scopes: dict[str, Any] | None = field(default=None, repr=False)
    _state_store: Any = field(default=None, repr=False)

    @property
    def state_mode(self) -> str:
        """返回状态存储模式：branch（独立状态分支）或 worktree（传统工作树）。未配置 [state] 时回退 worktree 保障旧项目兼容。"""
        st_cfg = self.team.get("state")
        if isinstance(st_cfg, dict) and st_cfg.get("mode"):
            mode = str(st_cfg.get("mode", "worktree")).strip()
            if mode in ("branch", "worktree"):
                return mode
        return "worktree"

    @property
    def state_branch(self) -> str:
        st_cfg = self.team.get("state", {})
        if isinstance(st_cfg, dict) and st_cfg.get("branch"):
            return str(st_cfg["branch"]).strip()
        return "agent-team/state"

    @property
    def state_remote(self) -> str:
        st_cfg = self.team.get("state", {})
        if isinstance(st_cfg, dict) and st_cfg.get("remote"):
            return str(st_cfg["remote"]).strip()
        return "origin"

    @property
    def state_store(self) -> Any:
        if self._state_store is None:
            from .state_store import BranchStateStore, WorktreeStateStore
            if self.state_mode == "branch":
                self._state_store = BranchStateStore(
                    self.repo_root,
                    branch=self.state_branch,
                    remote=self.state_remote,
                )
            else:
                self._state_store = WorktreeStateStore(self.repo_root)
        return self._state_store

    @property
    def contracts(self) -> dict[str, Any]:
        if self._contracts is None:
            path = self.kit_root / "workflows" / "contracts.toml"
            if not path.is_file():
                raise UsageError(f"未找到契约文件: {path}")
            self._contracts = load_toml_file(path)
        return self._contracts

    @property
    def states(self) -> dict[str, Any]:
        if self._states is None:
            path = self.kit_root / "workflows" / "states.toml"
            if not path.is_file():
                raise UsageError(f"未找到状态机文件: {path}")
            self._states = load_toml_file(path)
        return self._states

    @property
    def team(self) -> dict[str, Any]:
        if self._team is None:
            path = self.repo_root / ".agent-team" / "team.toml"
            if path.is_file():
                self._team = load_toml_file(path)
            else:
                # 若尚未 init，回退到模板默认配置
                tpl = self.kit_root / "templates" / "project" / "agent-team" / "team.toml"
                if tpl.is_file():
                    self._team = load_toml_file(tpl)
                else:
                    self._team = {}
        return self._team

    @property
    def role_scopes(self) -> dict[str, Any]:
        if self._role_scopes is None:
            path = self.repo_root / ".agent-team" / "role-scopes.toml"
            if not path.is_file():
                raise UsageError(f"未找到权限配置文件: {path}")
            self._role_scopes = load_toml_file(path)
        return self._role_scopes

    @property
    def kit_version(self) -> str:
        ver_file = self.kit_root / "VERSION"
        if ver_file.is_file():
            return ver_file.read_text(encoding="utf-8").strip()
        return str(self.contracts.get("version", "0.1.0"))

    def valid_roles(self) -> set[str]:
        roles = set(self.contracts.get("roles", {}).keys())
        roles.add("human")
        return roles

    def work_root(self) -> Path:
        return self.repo_root / "docs" / "work"

    def find_work_dir(self, work_id: str) -> Path:
        """按工作项 ID（如 REQ-0001）查找 docs/work/<ID>-<slug>/ 目录。"""
        work_root = self.work_root()
        if not work_root.is_dir():
            raise UsageError(f"工作项目录不存在: {work_root}")
        prefix = f"{work_id}-"
        matches = sorted(
            p for p in work_root.iterdir()
            if p.is_dir() and (p.name == work_id or p.name.startswith(prefix))
        )
        if not matches:
            raise UsageError(f"未找到工作项 {work_id} 的目录（期望在 {work_root} 下）")
        if len(matches) > 1:
            raise UsageError(f"找到多个匹配 {work_id} 的目录: {[m.name for m in matches]}")
        return matches[0]

    def find_work_dir_optional(self, work_id: str) -> Path | None:
        """按工作项 ID 查找工作树中的 docs/work/<ID>-<slug>/，不存在返回 None。"""
        work_root = self.work_root()
        if not work_root.is_dir():
            return None
        prefix = f"{work_id}-"
        matches = sorted(
            p for p in work_root.iterdir()
            if p.is_dir() and (p.name == work_id or p.name.startswith(prefix))
        )
        if not matches:
            return None
        if len(matches) > 1:
            raise UsageError(f"找到多个匹配 {work_id} 的目录: {[m.name for m in matches]}")
        return matches[0]

    def list_work_dirs(self) -> list[Path]:
        work_root = self.work_root()
        if not work_root.is_dir():
            return []
        result: list[Path] = []
        for p in sorted(work_root.iterdir()):
            if p.is_dir() and ((p / "status.md").is_file() or (p / "meta.toml").is_file()):
                result.append(p)
        return result

    def load_status(self, work_dir: Path) -> tuple[dict[str, Any], str]:
        status_path = work_dir / "status.md"
        if not status_path.is_file():
            raise UsageError(f"未找到状态文件: {status_path}")
        return parse_front_matter(status_path.read_text(encoding="utf-8"))

    def load_work_item_status(self, work_id: str) -> tuple[dict[str, Any], str, str, Path | None]:
        """统一读取工作项状态，返回 (status_data, status_body, dir_name, work_dir_or_None)。"""
        if self.state_mode == "branch":
            loaded = self.state_store.load_status(work_id)
            if loaded is None:
                raise UsageError(f"状态分支 '{self.state_branch}' 中未找到工作项 {work_id}")
            sdata, sbody, dir_name = loaded
            wdir = self.find_work_dir_optional(work_id)
            return sdata, sbody, dir_name, wdir
        wdir = self.find_work_dir(work_id)
        sdata, sbody = self.load_status(wdir)
        return sdata, sbody, wdir.name, wdir

    def emit(self, text: str, data: Any = None) -> None:
        if self.json_output:
            print(json.dumps(data if data is not None else {"message": text}, ensure_ascii=False, indent=2))
        else:
            print(text)


def now_iso() -> str:
    """返回带本地时区的 ISO 8601 时间字符串（秒级）。"""
    return datetime.now().astimezone().isoformat(timespec="seconds")


def parse_iso(value: str) -> datetime | None:
    """解析 ISO 8601 时间字符串。"""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        return None


def get_nested(data: dict[str, Any], dotted: str, default: Any = None) -> Any:
    """读取字典中的点分路径字段。"""
    cur: Any = data
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return default
    return cur


def set_nested(data: dict[str, Any], dotted: str, value: Any) -> None:
    """设置字典中的点分路径字段。"""
    parts = dotted.split(".")
    cur = data
    for part in parts[:-1]:
        if part not in cur or not isinstance(cur[part], dict):
            cur[part] = {}
        cur = cur[part]
    cur[parts[-1]] = value


def is_artifact_applicable(
    artifact_id: str,
    status_data: dict[str, Any],
    contracts: dict[str, Any],
) -> bool:
    """判断制品对当前工作项是否适用。

    规则：
    - types（若配置）包含工作项类型
    - only_when 中所有布尔字段在 status 中为 true
    - tiers 包含工作项级别 OR also_when 中任一 status 布尔字段为 true（两者均未配置则视为适用）
    """
    art = contracts.get("artifacts", {}).get(artifact_id)
    if not art:
        return False

    wi_type = status_data.get("type", "req")
    wi_tier = status_data.get("tier", "M")

    types = art.get("types")
    if types and wi_type not in types:
        return False

    only_when = art.get("only_when", [])
    if any(not bool(status_data.get(k)) for k in only_when):
        return False

    tiers = art.get("tiers")
    also_when = art.get("also_when", [])
    if tiers is not None or also_when:
        tier_ok = bool(tiers and wi_tier in tiers)
        also_ok = any(bool(status_data.get(k)) for k in also_when)
        if not (tier_ok or also_ok):
            return False

    return True


def is_gate_applicable(
    gate_id: str,
    status_data: dict[str, Any],
    contracts: dict[str, Any],
    team: dict[str, Any],
) -> bool:
    """判断闸门对当前工作项是否适用：在 team.toml gates[tier] 中且 only_when 满足。"""
    wi_tier = status_data.get("tier", "M")
    tier_gates = team.get("gates", {}).get(wi_tier, [])
    if gate_id not in tier_gates:
        return False

    gate_cfg = contracts.get("gates", {}).get(gate_id)
    if not gate_cfg:
        return False

    only_when = gate_cfg.get("only_when", [])
    if any(not bool(status_data.get(k)) for k in only_when):
        return False

    return True


def get_applicable_consumers(
    artifact_id: str,
    status_data: dict[str, Any],
    contracts: dict[str, Any],
    team: dict[str, Any],
) -> list[dict[str, Any]]:
    """获取制品当前适用的接手方列表。"""
    art = contracts.get("artifacts", {}).get(artifact_id, {})
    consumers = art.get("consumers", [])
    wi_tier = status_data.get("tier", "M")
    enabled_roles = set(team.get("roles", {}).get("enabled", []))

    result: list[dict[str, Any]] = []
    for c in consumers:
        role = c.get("role", "")
        if enabled_roles and role not in enabled_roles:
            continue
        tiers = c.get("tiers")
        if tiers and wi_tier not in tiers:
            continue
        only_when = c.get("only_when", [])
        if any(not bool(status_data.get(k)) for k in only_when):
            continue
        result.append(c)
    return result


def resolve_input_ref(repo: Path, work_dir: Path, ref_str: str) -> tuple[str, str, Path]:
    """解析 '<ref>@<hash>'，返回 (ref_name, recorded_hash, abs_path)。"""
    if "@" not in ref_str:
        raise ValueError(f"inputs 条目格式错误（缺少 @hash）: {ref_str}")
    ref_name, rec_hash = ref_str.rsplit("@", 1)
    if "/" in ref_name:
        abs_path = repo / ref_name
    else:
        abs_path = work_dir / ref_name
        if not abs_path.exists() and (repo / ref_name).exists():
            abs_path = repo / ref_name
    return ref_name, rec_hash, abs_path


def artifact_version_ref(repo: Path, work_dir: Path, abs_path: Path) -> str | None:
    """生成制品的版本引用字符串：<文件名>@<hash> 或 <相对路径>@<hash>。"""
    rel = abs_path.resolve().relative_to(repo.resolve()).as_posix()
    h = file_short_hash(repo, rel)
    if not h:
        return None
    try:
        rel_to_work = abs_path.resolve().relative_to(work_dir.resolve()).as_posix()
        if "/" not in rel_to_work:
            return f"{rel_to_work}@{h}"
    except ValueError:
        pass
    return f"{rel}@{h}"


def resolve_repo_root(repo_arg: str | None) -> Path:
    if repo_arg:
        return Path(repo_arg).resolve()
    try:
        return find_repo_root(Path.cwd())
    except Exception:
        return Path.cwd().resolve()
