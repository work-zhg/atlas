from __future__ import annotations

import re
from collections.abc import Iterable

MCP_PREFIX = "mcp:"
SEP = "__"

SERVER_NAME_PATTERN = r"^[a-z][a-z0-9-]{0,23}$"

_MODEL_NAME = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def tool_id(server: str, tool: str) -> str:
    return f"{MCP_PREFIX}{server}:{tool}"


def parse_tool_id(value: str) -> tuple[str, str] | None:
    if not value.startswith(MCP_PREFIX):
        return None
    rest = value[len(MCP_PREFIX) :]
    server, _, tool = rest.partition(":")
    return (server, tool) if server and tool else None


def model_name(server: str, tool: str) -> str | None:
    name = f"{server}{SEP}{tool}"
    return name if _MODEL_NAME.match(name) else None


def mcp_calls(tool_ids: Iterable[str]) -> dict[str, tuple[str, str]]:
    out: dict[str, tuple[str, str]] = {}
    for value in tool_ids:
        if (parsed := parse_tool_id(value)) and (name := model_name(*parsed)):
            out[name] = parsed
    return out
