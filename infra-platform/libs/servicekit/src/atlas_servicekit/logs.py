from __future__ import annotations

import json
import logging
import socket
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Any, TextIO

from atlas_base import current_context

from .settings import ServiceSettings

__all__ = ["LogFields", "ServiceIdentity", "apply_levels", "build_version", "setup_logging"]

LogFields = Callable[[], Mapping[str, Any]]

_VERSION_FILE = Path("/etc/atlas-release")

_QUIET = {
    "httpx": "WARNING",
    "httpcore": "WARNING",
    "aiobotocore": "WARNING",
    "botocore": "WARNING",
}

_STANDARD = frozenset(vars(logging.makeLogRecord({}))) | {
    "message",
    "asctime",
    "taskName",
    "color_message",
}

_TRACEBACK_LIMIT = 16_000


@lru_cache
def build_version() -> str:
    try:
        return _VERSION_FILE.read_text(encoding="utf-8").strip() or "dev"
    except OSError:
        return "dev"


@dataclass(frozen=True)
class ServiceIdentity:
    service: str
    process: str = "serve"
    version: str = "dev"
    instance: str = ""

    @classmethod
    def here(cls, service: str, process: str = "serve") -> ServiceIdentity:
        return cls(service, process, build_version(), socket.gethostname())


class _Formatter(logging.Formatter):
    def __init__(self, identity: ServiceIdentity, fields: LogFields | None) -> None:
        super().__init__()
        self._identity = identity
        self._fields = fields

    def _context(self, record: logging.LogRecord) -> dict[str, Any]:
        out: dict[str, Any] = {}
        here = current_context()
        if here is not None:
            out["request_id"] = here.request_id
            if here.task:
                out["task"] = here.task
            if here.caused_by:
                out["caused_by"] = here.caused_by
        if self._fields is not None:
            out.update(self._fields())
        out.update({k: v for k, v in vars(record).items() if k not in _STANDARD})
        return out

    def _traceback(self, record: logging.LogRecord) -> str:
        if not record.exc_info:
            return ""
        text = self.formatException(record.exc_info)
        if len(text) > _TRACEBACK_LIMIT:
            half = _TRACEBACK_LIMIT // 2
            text = f"{text[:half]}\n…（省略 {len(text) - 2 * half} 个字）…\n{text[-half:]}"
        return text


class JsonFormatter(_Formatter):
    def format(self, record: logging.LogRecord) -> str:
        line: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "service": self._identity.service,
            "process": self._identity.process,
            "version": self._identity.version,
            "instance": self._identity.instance,
            "logger": record.name,
            "msg": record.getMessage(),
            **self._context(record),
        }
        if exc := self._traceback(record):
            line["exc"] = exc
        return json.dumps(line, ensure_ascii=False, default=str)


class TextFormatter(_Formatter):
    def format(self, record: logging.LogRecord) -> str:
        at = datetime.fromtimestamp(record.created).strftime("%H:%M:%S.%f")[:-3]
        context = self._context(record)
        if "request_id" in context:
            context["request_id"] = f"{context['request_id'][:8]}…"
        tail = " ".join(f"{k}={v}" for k, v in context.items())
        text = f"{at} {record.levelname:<7} {record.name}: {record.getMessage()}"
        text += f"  [{tail}]" if tail else ""
        return f"{text}\n{exc}" if (exc := self._traceback(record)) else text


def setup_logging(
    identity: ServiceIdentity,
    settings: ServiceSettings,
    *,
    fields: LogFields | None = None,
    stream: TextIO | None = None,
) -> None:
    stream = stream or sys.stdout
    as_text = settings.log_format == "text" or (settings.log_format == "auto" and stream.isatty())
    handler = logging.StreamHandler(stream)
    handler.setFormatter((TextFormatter if as_text else JsonFormatter)(identity, fields))
    root = logging.getLogger()
    for old in list(root.handlers):
        root.removeHandler(old)
    root.addHandler(handler)
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    apply_levels(settings)


_tuned: set[str] = set()


def apply_levels(settings: ServiceSettings) -> None:
    logging.getLogger().setLevel(settings.log_level)
    wanted = {**_QUIET, **settings.log_modules}
    for name in _tuned - set(wanted):
        logging.getLogger(name).setLevel(logging.NOTSET)
    for name, level in wanted.items():
        if level.upper() in logging.getLevelNamesMapping():
            logging.getLogger(name).setLevel(level.upper())
        else:
            logging.getLogger(__name__).warning("log.modules 里 %s 的级别 %r 不认识", name, level)
    _tuned.clear()
    _tuned.update(wanted)
