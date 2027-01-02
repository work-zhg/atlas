from __future__ import annotations

import logging
import resource
from typing import Any

__all__ = ["GRACEFUL_S", "KEEP_ALIVE_S", "raise_open_files", "serve"]

logger = logging.getLogger(__name__)

GRACEFUL_S = 20
KEEP_ALIVE_S = 100
OPEN_FILES = 65536


def raise_open_files(want: int = OPEN_FILES) -> int:
    soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
    allowed = want if hard == resource.RLIM_INFINITY else min(want, hard)
    if soft == resource.RLIM_INFINITY or soft >= allowed:
        return want if soft == resource.RLIM_INFINITY else soft
    try:
        resource.setrlimit(resource.RLIMIT_NOFILE, (allowed, hard))
    except (OSError, ValueError) as exc:
        logger.warning("同时能打开的文件数没有调高，仍是 %d：%s", soft, exc)
        return soft
    return allowed


def serve(app: Any, *, host: str, port: int, graceful_s: int = GRACEFUL_S, **options: Any) -> None:
    import uvicorn

    options.setdefault("timeout_keep_alive", KEEP_ALIVE_S)
    uvicorn.run(app, host=host, port=port, timeout_graceful_shutdown=graceful_s, **options)
