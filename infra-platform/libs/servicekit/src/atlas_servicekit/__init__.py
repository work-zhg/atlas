"""服务底座（c4-model/infra-platform/servicekit/）：每个后端服务都一样的事只做一次。

    settings.py  每个服务的 Settings 都有的几项（继承 ServiceSettings）
    service.py   命令行：serve、migrate、params、config、openapi，加上服务自己的
    logs.py      日志：一件事一行，带请求号
    web.py       装在应用最外层：请求号、访问日志、指标、错误翻译（install）
    errors.py    错误响应的统一格式
    metrics.py   指标，单独一个端口
    http.py      调平台内部的服务
    db.py        连库：引擎、会话、列类型
    params.py    系统参数的刷新（含日志级别）

★ 不认识「不是人人都有」的东西：租户隔离（atlas_tenancy）、运营接口（atlas_opsapi）、
  定时任务（atlas_jobs）、Redis（atlas_redis）由用到的服务自己组装。
"""

from .db import (
    JSONType,
    JSONTypeNullable,
    Sessions,
    UTCDateTime,
    UUIDType,
    make_engine,
    make_sessions,
    transaction,
)
from .errors import ErrorKind, Failure, Legacy, legacy_detail, legacy_http
from .http import internal_client, observed_transport
from .logs import ServiceIdentity, build_version, setup_logging
from .metrics import serve_metrics, watch_engine, watch_jobs
from .params import ServiceParams
from .service import Service
from .settings import Login, ServiceSettings, repo_root
from .web import install

__all__ = [
    "ErrorKind",
    "Failure",
    "JSONType",
    "JSONTypeNullable",
    "Legacy",
    "Login",
    "Service",
    "ServiceIdentity",
    "ServiceParams",
    "ServiceSettings",
    "Sessions",
    "UTCDateTime",
    "UUIDType",
    "build_version",
    "install",
    "internal_client",
    "legacy_detail",
    "legacy_http",
    "make_engine",
    "make_sessions",
    "observed_transport",
    "repo_root",
    "serve_metrics",
    "setup_logging",
    "transaction",
    "watch_engine",
    "watch_jobs",
]
