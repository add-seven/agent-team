"""Optional read-only bridge to a configured local delivery authority.

The dashboard does not install a receiver or implement delivery actions. Where the
local-delivery Kit is present, its trusted loader resolves the authority.
"""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any

OID = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
SHA256 = re.compile(r"[0-9a-f]{64}")
WORK_ITEM = re.compile(r"(?:REQ|BUG|DEBT|INC)-[0-9]{4}")


def is_local_delivery(ctx) -> bool:
    mode = getattr(ctx, "delivery_mode", None)
    if mode is not None:
        return mode == "local"
    delivery = ctx.team.get("delivery", {})
    if not isinstance(delivery, dict) or delivery.get("mode", "platform") not in {"platform", "local"}:
        raise ValueError("项目的交付模式配置无效")
    return delivery.get("mode") == "local"


def local_config(ctx):
    try:
        from .local_delivery_work import local_config as trusted_loader
    except ModuleNotFoundError as exc:
        if exc.name == f"{__package__}.local_delivery_work":
            raise ValueError("当前 Kit 没有受信本地接收适配器") from exc
        raise
    return trusted_loader(ctx)


def _unique(pairs):
    output = {}
    for key, value in pairs:
        if key in output:
            raise ValueError("正式回执包含重复 JSON 字段")
        output[key] = value
    return output


def _non_finite(value):
    raise ValueError("正式回执不允许非有限数值")


def read_json(data: bytes) -> dict[str, Any]:
    value = json.loads(data.decode("utf-8"), object_pairs_hook=_unique, parse_constant=_non_finite)
    if not isinstance(value, dict):
        raise ValueError("正式回执必须为 JSON 对象")
    return value


def digest(value: dict[str, Any]) -> str:
    payload = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()
