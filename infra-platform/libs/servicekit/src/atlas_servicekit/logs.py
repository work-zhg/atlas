"""日志：一件事一行，写到标准输出；收集、保存都在外面，日志库坏了不影响服务。

每行都有：时间（毫秒、UTC）、级别、服务、版本、哪个副本、哪个模块、说明；在请求里还有请求号，
后台活还有任务名、是哪次请求引起的。logger.info("…", extra={"rows": 3}) 里的 extra 也会写进去。

级别的意思固定：ERROR 要有人处理；WARNING 自己恢复了，多了就有问题；INFO 发生了一件业务上的事；
DEBUG 平时不开。用户填错了不算错误。

★ 不记口令、令牌、请求正文、用户和智能体说了什么。机密用 SecretStr，打出来就是 ***。
"""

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

#: 每行日志另外带上的字段（比如现在是哪个企业）：由服务交进来，底座不认识租户
LogFields = Callable[[], Mapping[str, Any]]

#: 镜像里的版本文件（构建时写：日期 + 提交号）
_VERSION_FILE = Path("/etc/atlas-release")

#: 默认就调低的：httpx 每次调用打一行 INFO，次数、耗时已经在指标里
_QUIET = {
    "httpx": "WARNING",
    "httpcore": "WARNING",
    "aiobotocore": "WARNING",
    "botocore": "WARNING",
}

#: LogRecord 自带的属性；其余的是调用方用 extra 给的
_STANDARD = frozenset(vars(logging.makeLogRecord({}))) | {
    "message",
    "asctime",
    "taskName",
    "color_message",  # uvicorn 给终端准备的带颜色的那一份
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
    #: 哪种进程：serve、worker……
    process: str = "serve"
    version: str = "dev"
    instance: str = ""

    @classmethod
    def here(cls, service: str, process: str = "serve") -> ServiceIdentity:
        # K8s 里主机名就是 Pod 名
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
        # 留头也留尾：最外层在哪里进来、最里层是什么错，两头都有用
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
    """进程一起来就调：之后每一步失败都看得到。重复调用以最后一次为准。stream 默认标准输出。"""
    stream = stream or sys.stdout
    as_text = settings.log_format == "text" or (settings.log_format == "auto" and stream.isatty())
    handler = logging.StreamHandler(stream)
    handler.setFormatter((TextFormatter if as_text else JsonFormatter)(identity, fields))
    root = logging.getLogger()
    for old in list(root.handlers):
        root.removeHandler(old)
    root.addHandler(handler)
    # uvicorn 自己的日志也走这一个出口，同一种格式
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logger = logging.getLogger(name)
        logger.handlers.clear()
        logger.propagate = True
    apply_levels(settings)


_tuned: set[str] = set()


def apply_levels(settings: ServiceSettings) -> None:
    """把系统参数 log.level、log.modules 用上。改了以后几秒内由 params.ServiceParams 再调一次。"""
    logging.getLogger().setLevel(settings.log_level)
    wanted = {**_QUIET, **settings.log_modules}
    for name in _tuned - set(wanted):  # 上次单独调过、这次不调了的：跟回上级
        logging.getLogger(name).setLevel(logging.NOTSET)
    for name, level in wanted.items():
        if level.upper() in logging.getLevelNamesMapping():
            logging.getLogger(name).setLevel(level.upper())
        else:
            logging.getLogger(__name__).warning("log.modules 里 %s 的级别 %r 不认识", name, level)
    _tuned.clear()
    _tuned.update(wanted)
