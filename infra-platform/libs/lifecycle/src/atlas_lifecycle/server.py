from __future__ import annotations

from typing import Any

__all__ = ["GRACEFUL_S", "serve"]

GRACEFUL_S = 20


def serve(app: Any, *, host: str, port: int, graceful_s: int = GRACEFUL_S, **options: Any) -> None:
    import uvicorn

    uvicorn.run(app, host=host, port=port, timeout_graceful_shutdown=graceful_s, **options)
