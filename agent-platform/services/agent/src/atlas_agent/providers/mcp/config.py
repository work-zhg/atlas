from __future__ import annotations

from collections.abc import Awaitable, Callable, Mapping
from typing import Any

from atlas_engine.contracts.mcp_naming import SERVER_NAME_PATTERN
from pydantic import BaseModel, Field

ResponseHook = Callable[[Any], Awaitable[None]]


class McpServerConfig(BaseModel):
    name: str = Field(pattern=SERVER_NAME_PATTERN)
    url: str
    enabled: bool = True
    call_timeout_s: float | None = Field(default=None, gt=0)
    review_required: bool = False


def client_for(
    server: McpServerConfig,
    *,
    headers: Mapping[str, str] | None = None,
    on_response: ResponseHook | None = None,
    auth: Any = None,
) -> Any:
    from fastmcp import Client
    from fastmcp.client.transports import StreamableHttpTransport

    transport = StreamableHttpTransport(
        server.url,
        headers=dict(headers or {}),
        auth=auth,
        httpx_client_factory=_client_factory(on_response),
    )
    return Client(transport, mode="legacy")


_transport: Any = None


def _client_factory(hook: ResponseHook | None) -> Callable[..., Any] | None:
    if hook is None and _transport is None:
        return None
    from mcp.shared._httpx_utils import create_mcp_http_client

    def make(headers: Any = None, timeout: Any = None, auth: Any = None, **_: Any) -> Any:
        if _transport is not None:
            import httpx2

            client = httpx2.AsyncClient(
                transport=_transport, headers=headers, timeout=timeout, auth=auth
            )
        else:
            client = create_mcp_http_client(headers=headers, timeout=timeout, auth=auth)
        if hook is not None:
            client.event_hooks.setdefault("response", []).append(hook)
        return client

    return make
