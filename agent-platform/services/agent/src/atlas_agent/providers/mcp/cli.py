from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID

from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.mcp_naming import parse_tool_id

from ...i18n import t
from .admission import McpAdmission
from .catalog import McpCatalog, McpUnavailable
from .gateway import AgentAccess
from .grant import GRANT_HEADER

__all__ = ["cli_mcp_servers", "gateway_entry"]


def gateway_entry(
    name: str, url: str, *, key: str, user_id: UUID, grant: str | None
) -> dict[str, Any]:
    headers = [
        {"name": "Authorization", "value": f"Bearer {key}"},
        {"name": "X-Uid", "value": str(user_id)},
    ]
    if grant:
        headers.append({"name": GRANT_HEADER, "value": grant})
    return {"type": "http", "name": name, "url": url, "headers": headers}


async def cli_mcp_servers(
    tool_names: tuple[str, ...] | list[str],
    catalog: McpCatalog,
    *,
    user_id: UUID,
    digests: Mapping[str, str],
    drift_policy: str,
    access: AgentAccess,
    grant: str | None = None,
) -> tuple[list[dict[str, Any]], list[tuple[EventType, dict[str, Any]]]]:
    wanted: dict[str, list[str]] = {}
    for name in tool_names:
        if parsed := parse_tool_id(name):
            wanted.setdefault(parsed[0], []).append(parsed[1])

    admission = McpAdmission(catalog, access, digests, drift_policy)
    servers: list[dict[str, Any]] = []
    for name in sorted(wanted):
        config = catalog.server(name)
        if config is None:
            raise McpUnavailable(t("mcp.notRegistered", name=repr(name)))
        if not admission.whole_server(name, wanted[name]):
            continue
        assert access.key is not None
        servers.append(
            gateway_entry(name, config.url, key=access.key, user_id=user_id, grant=grant)
        )
    return servers, admission.notices
