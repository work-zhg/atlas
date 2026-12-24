"""按登记文件登记一个服务：部署脚本（命令行 service add）和开通新租户时 Atlas 的内部调用
（PUT /internal/services/{name}）共用。

登记文件的格式见 deploy/server/mcp-*.yaml：服务的字段，加上 REST / gRPC 转换要挑的工具（tools）。
★ 已存在就跳过（不改它）：能重做；要改请在管理端上改。
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..db.models import AnyService
from .service import NewTool, ServiceCatalog

__all__ = ["add_service"]


async def add_service(
    catalog: ServiceCatalog, spec: Mapping[str, Any], *, owner: str
) -> AnyService | None:
    """按登记文件登记一个服务（owner 成为所有者）。已存在 → None（不改它）。"""
    if await catalog.find(spec["name"]) is not None:
        return None
    credential = dict(spec.get("credential") or {"type": "none"})
    secret = (credential.pop("secret", None) or "").strip() or None
    row = await catalog.register(
        kind=spec["kind"],
        name=spec["name"],
        display_name=spec.get("display_name") or spec["name"],
        description=spec.get("description") or "",
        visibility=spec.get("visibility") or "private",
        connection=spec.get("connection") or {},
        credential=credential,
        secret=secret,
        pass_identity=bool(spec.get("pass_identity", True)),
        selected=spec.get("selected") or [],
        descriptor=None,
        actor=owner,
    )
    tools = [
        NewTool(t["name"], t["description"], t.get("effect") or "read", t["mapping"])
        for t in spec.get("tools") or []
    ]
    if tools:
        await catalog.add_tools(row.name, tools, actor=owner)
    return row
