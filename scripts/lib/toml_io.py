"""TOML 读取、最小序列化与 +++ front matter 读写。仅使用标准库。"""

from __future__ import annotations

import re
import tomllib
from typing import Any


class FrontMatterError(ValueError):
    """制品头部解析错误。"""


_BARE_KEY_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _escape_str(value: str) -> str:
    out: list[str] = []
    for ch in value:
        if ch == "\\":
            out.append("\\\\")
        elif ch == '"':
            out.append('\\"')
        elif ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 0x20:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
    return '"' + "".join(out) + '"'


def _format_key(key: str) -> str:
    if _BARE_KEY_RE.match(key):
        return key
    return _escape_str(key)


def _format_scalar(value: Any) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, str):
        return _escape_str(value)
    if isinstance(value, list):
        items = ", ".join(_format_scalar(v) for v in value)
        return f"[{items}]"
    raise TypeError(f"不支持的 TOML 值类型: {type(value).__name__}")


def _is_array_of_tables(value: Any) -> bool:
    return isinstance(value, list) and len(value) > 0 and all(isinstance(x, dict) for x in value)


def dump_toml(data: dict[str, Any]) -> str:
    """将字典序列化为可读且字段顺序稳定的 TOML。

    支持：字符串、整数、布尔、标量数组、一层子表、[ [数组表] ]。
    """
    scalar_lines: list[str] = []
    aot_blocks: list[str] = []
    table_blocks: list[str] = []

    for key, value in data.items():
        if value is None:
            continue
        k = _format_key(key)
        if isinstance(value, dict):
            lines = [f"[{k}]"]
            for sub_k, sub_v in value.items():
                if sub_v is None:
                    continue
                if isinstance(sub_v, dict):
                    raise TypeError(f"不支持多层嵌套子表: {key}.{sub_k}")
                lines.append(f"{_format_key(sub_k)} = {_format_scalar(sub_v)}")
            table_blocks.append("\n".join(lines))
        elif _is_array_of_tables(value):
            for item in value:
                lines = [f"[[{k}]]"]
                for sub_k, sub_v in item.items():
                    if sub_v is None:
                        continue
                    lines.append(f"{_format_key(sub_k)} = {_format_scalar(sub_v)}")
                aot_blocks.append("\n".join(lines))
        else:
            scalar_lines.append(f"{k} = {_format_scalar(value)}")

    sections: list[str] = []
    if scalar_lines:
        sections.append("\n".join(scalar_lines))
    if aot_blocks:
        sections.extend(aot_blocks)
    if table_blocks:
        sections.extend(table_blocks)

    if not sections:
        return ""
    return "\n\n".join(sections) + "\n"


def load_toml_file(path: str | Any) -> dict[str, Any]:
    """从文件路径读取 TOML。"""
    with open(path, "rb") as f:
        return tomllib.load(f)


def parse_front_matter(text: str) -> tuple[dict[str, Any], str]:
    """解析以 +++ 包围的 TOML front matter，返回 (header_dict, body_str)。"""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].strip() != "+++":
        raise FrontMatterError("文件未以 '+++' TOML 头部开头")

    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "+++":
            end_idx = idx
            break

    if end_idx is None:
        raise FrontMatterError("未找到 TOML 头部结束标记 '+++'")

    toml_str = "".join(lines[1:end_idx])
    body = "".join(lines[end_idx + 1 :])
    try:
        header = tomllib.loads(toml_str)
    except tomllib.TOMLDecodeError as exc:
        raise FrontMatterError(f"TOML 头部解析失败: {exc}") from exc

    return header, body


def format_front_matter(header: dict[str, Any], body: str) -> str:
    """将头部字典与正文组合为带 +++ 的文档内容。"""
    toml_text = dump_toml(header)
    if body and not body.startswith("\n"):
        return f"+++\n{toml_text}+++\n{body}"
    return f"+++\n{toml_text}+++\n{body}"
