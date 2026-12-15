"""日志配置：serve、worker 共用。

★ serve --workers N 时 uvicorn 的子进程不经过 __main__.main()，由 api/app.py::app_factory
  各自再配一次（basicConfig 对已配过的进程是空操作）。
"""

from __future__ import annotations

import logging

from .settings import get_settings

__all__ = ["configure_logging"]


def configure_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    level = get_settings().http_log_level.upper()
    for name in ("httpx", "httpcore"):
        logging.getLogger(name).setLevel(level)
