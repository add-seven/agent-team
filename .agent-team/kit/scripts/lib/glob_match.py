"""路径 glob 匹配（遵循 CONVENTIONS.md §5）。

规则：
- `*` 匹配单个路径段内的任意字符（不含 `/`）
- `**` 匹配任意层级（含零层）
- `{role}` 在加载时替换为当前角色 ID
- 路径相对仓库根目录
"""

from __future__ import annotations

import functools
import re


def normalize_path(path: str) -> str:
    """规范化相对路径：统一分隔符并去除前导 ./ 或 /。"""
    p = path.replace("\\", "/")
    while p.startswith("./"):
        p = p[2:]
    p = p.lstrip("/")
    while "//" in p:
        p = p.replace("//", "/")
    return p


@functools.lru_cache(maxsize=512)
def _compile_segment(seg: str) -> re.Pattern[str]:
    parts: list[str] = ["^"]
    for ch in seg:
        if ch == "*":
            parts.append("[^/]*")
        elif ch == "?":
            parts.append("[^/]")
        else:
            parts.append(re.escape(ch))
    parts.append("$")
    return re.compile("".join(parts))


def match_glob(path: str, pattern: str, role: str | None = None) -> bool:
    """判断相对路径 path 是否匹配 pattern。"""
    if role is not None:
        pattern = pattern.replace("{role}", role)

    norm_path = normalize_path(path)
    norm_pat = normalize_path(pattern)
    if not norm_pat:
        return False

    path_segs = norm_path.split("/") if norm_path else []
    pat_segs = norm_pat.split("/")

    @functools.lru_cache(maxsize=None)
    def dp(pi: int, si: int) -> bool:
        if pi == len(pat_segs) and si == len(path_segs):
            return True
        if pi == len(pat_segs):
            return False

        seg = pat_segs[pi]
        if seg == "**":
            # 匹配 0 层
            if dp(pi + 1, si):
                return True
            # 匹配 1 层并继续保持在 **
            if si < len(path_segs) and dp(pi, si + 1):
                return True
            return False

        if si == len(path_segs):
            return False

        if _compile_segment(seg).match(path_segs[si]):
            return dp(pi + 1, si + 1)
        return False

    return dp(0, 0)


def match_any(path: str, patterns: list[str], role: str | None = None) -> bool:
    """判断路径是否匹配任一 pattern。"""
    return any(match_glob(path, pat, role=role) for pat in patterns)
