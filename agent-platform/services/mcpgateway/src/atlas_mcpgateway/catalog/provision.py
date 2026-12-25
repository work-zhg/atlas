from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ..db.models import AnyService
from .service import NewTool, ServiceCatalog

__all__ = ["add_service"]


async def add_service(
    catalog: ServiceCatalog, spec: Mapping[str, Any], *, owner: str
) -> AnyService | None:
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
