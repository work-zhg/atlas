from __future__ import annotations

from typing import Any

import pytest
import uvicorn
from atlas_lifecycle.server import KEEP_ALIVE_S, serve

TRAEFIK_IDLE_S, HTTPX_IDLE_S = 90, 5


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    seen: dict[str, Any] = {}
    monkeypatch.setattr(uvicorn, "run", lambda app, **options: seen.update(options))
    return seen


def test_callers_drop_idle_connections_first(started: dict[str, Any]) -> None:
    serve(object(), host="127.0.0.1", port=1)
    assert started["timeout_keep_alive"] == KEEP_ALIVE_S
    assert max(TRAEFIK_IDLE_S, HTTPX_IDLE_S) < KEEP_ALIVE_S


def test_a_service_can_keep_them_longer(started: dict[str, Any]) -> None:
    serve(object(), host="127.0.0.1", port=1, timeout_keep_alive=300)
    assert started["timeout_keep_alive"] == 300
