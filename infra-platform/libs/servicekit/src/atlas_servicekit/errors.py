"""错误响应：全平台一种格式。

    {"code": "REPORT_NAME_TAKEN", "message": "已经有同名的看板，换个名字", "details": {…},
     "request_id": "7f3a…"}

    code        给程序看；前端按它决定怎么做，不匹配文字
    message     给人看。5xx 用户处理不了，一律只说「系统忙不过来了」，原文进日志
    request_id  用户能复制给运维的编号，一搜就是这次请求在所有服务里的日志

写的一方（ErrorTranslator）和读的一方（调内部服务的客户端）都用 ErrorBody。
★ 每个服务会回哪些错误码登记在它的 ErrorCatalog 里（errors.py 的 CATALOG），接口说明里列得出来。
★ 照着别人的协议说话的应用（模型接口）用 protocol 说明自己的写法，不用平台的格式。
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from http import HTTPStatus
from types import MappingProxyType
from typing import Any, ClassVar

import httpx
from atlas_base import SYSTEM_BUSY, AppError, current_context
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import exc as sa_exc
from starlette.exceptions import HTTPException

__all__ = ["ErrorBody", "ErrorCatalog", "ErrorTranslator", "Failure", "KnownError"]

logger = logging.getLogger(__name__)

#: 对方回的不是统一格式时，最多带这么多字的原文（进日志、进错误说明）
_RAW_CHARS = 200


@dataclass(frozen=True)
class ErrorBody:
    """错误响应的内容。"""

    code: str
    message: str
    details: Mapping[str, Any] = field(default_factory=dict)
    request_id: str = ""

    @classmethod
    def new(cls, code: str, message: str, details: Mapping[str, Any] | None = None) -> ErrorBody:
        """自己要回的错误：编号就是当前请求的。"""
        here = current_context()
        return cls(code, message, details or {}, here.request_id if here else "")

    @classmethod
    def read(cls, response: httpx.Response) -> ErrorBody:
        """平台内部的服务回的错误。中间某一层自己回的（不是统一格式）：code 写 HTTP_<状态码>。"""
        try:
            body = response.json()
        except ValueError:
            body = None
        if not isinstance(body, dict) or not isinstance(body.get("code"), str):
            return cls(f"HTTP_{response.status_code}", response.text[:_RAW_CHARS])
        details = body.get("details")
        return cls(
            body["code"],
            str(body.get("message") or ""),
            details if isinstance(details, dict) else {},
            str(body.get("request_id") or ""),
        )

    def json(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "message": self.message,
            "details": dict(self.details),
            "request_id": self.request_id,
        }

    def response(self, status: int, headers: Mapping[str, str] | None = None) -> JSONResponse:
        return JSONResponse(jsonable_encoder(self.json()), status_code=status, headers=headers)


@dataclass(frozen=True)
class KnownError:
    """登记过的一个错误码。同一件事在不同接口上可以是不同的状态码，所以可能有几个。"""

    statuses: tuple[int, ...]
    meaning: str


#: 底座自己回的，每个服务都有
_COMMON: Mapping[str, tuple[int | tuple[int, ...], str]] = {
    "BAD_REQUEST": (400, "请求读不出来（不是合法的 JSON、表单）"),
    "VALIDATION_FAILED": (422, "请求参数不正确；details.errors 是哪几个字段"),
    "UNAUTHORIZED": (401, "没有登录，或登录已失效"),
    "FORBIDDEN": (403, "没有权限"),
    "NOT_FOUND": (404, "没有这个地址，或没有这个对象"),
    "METHOD_NOT_ALLOWED": (405, "这个地址不支持这种请求方法"),
    "CONFLICT": (409, "和现在的状态冲突，见 message"),
    "DB_BUSY": (503, "数据库连接占满了，过几秒重试"),
    "DEPENDENCY_UNAVAILABLE": ((502, 503), "依赖的服务连不上，过几秒重试"),
    "INTERNAL": (500, "服务内部出错"),
}


class ErrorCatalog:
    """一个服务会回哪些错误码：code → (状态码, 含义)。写在服务的 errors.py，名字叫 CATALOG。

    ★ 码发出去以后不改名、不改含义：前端和调用方按它决定怎么做。
    ★ 抛了没登记的码：运行时照常回，只记一条错误日志；单元测试里算失败
      （infra-platform/testing/unit_env.py 换掉 report）。代码里写的码另由
      scripts/check_errors.py 对一遍。
    """

    #: 发现没登记的码时怎么办
    report: ClassVar[Callable[[str], None]] = logger.error

    def __init__(
        self, codes: Mapping[str, tuple[int | tuple[int, ...], str]] = MappingProxyType({})
    ) -> None:
        self.codes: dict[str, KnownError] = {
            code: KnownError(status if isinstance(status, tuple) else (status,), meaning)
            for code, (status, meaning) in {**_COMMON, **codes}.items()
        }

    def check(self, code: str, status: int, where: str = "") -> None:
        known = self.codes.get(code)
        if known is None:
            type(self).report(f"{where}：错误码 {code} 没有登记在 CATALOG 里")
        elif status not in known.statuses:
            type(self).report(
                f"{where}：错误码 {code} 登记的状态码是 {known.statuses}，回的是 {status}"
            )

    def document(self, app: FastAPI) -> None:
        """写进接口说明：每个接口出错时回什么，这个服务有哪些错误码。前端的类型由它生成。"""
        plain = app.openapi

        def openapi() -> dict[str, Any]:
            if app.openapi_schema is None:
                self._describe(plain())
            return plain()

        app.openapi = openapi  # type: ignore[method-assign]

    def _describe(self, document: dict[str, Any]) -> None:
        schemas = document.setdefault("components", {}).setdefault("schemas", {})
        # 框架默认说参数不对时回它自己的格式，实际回的是统一格式
        for name in ("HTTPValidationError", "ValidationError"):
            schemas.pop(name, None)
        listed = sorted(self.codes.items())
        schemas["ErrorCode"] = {
            "type": "string",
            "enum": [code for code, _ in listed],
            "description": "\n".join(
                f"{code}（{'、'.join(map(str, e.statuses))}）：{e.meaning}" for code, e in listed
            ),
        }
        schemas["ErrorBody"] = {
            "type": "object",
            "required": ["code", "message", "details", "request_id"],
            "properties": {
                "code": {"$ref": "#/components/schemas/ErrorCode"},
                "message": {"type": "string", "description": "给人看的说明"},
                "details": {"type": "object", "additionalProperties": True},
                "request_id": {"type": "string", "description": "报给运维就能查到这次请求"},
            },
        }
        failed = {
            "description": "出错",
            "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorBody"}}},
        }
        for methods in document.get("paths", {}).values():
            for operation in methods.values():
                responses = operation["responses"]
                responses.pop("422", None)
                responses["default"] = failed


@dataclass(frozen=True)
class Failure:
    status: int
    code: str
    message: str
    details: Mapping[str, Any] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)


#: 框架和共享库抛的 HTTPException 只有状态码：对应哪个错误码、没写说明时怎么说
_HTTP = {
    400: ("BAD_REQUEST", "请求读不出来"),
    401: ("UNAUTHORIZED", "请先登录"),
    403: ("FORBIDDEN", "没有权限"),
    404: ("NOT_FOUND", "没有这个地址"),
    405: ("METHOD_NOT_ALLOWED", "这个地址不支持这种请求方法"),
    409: ("CONFLICT", "和现在的状态冲突"),
    422: ("VALIDATION_FAILED", "请求参数不正确"),
    500: ("INTERNAL", SYSTEM_BUSY),
    502: ("DEPENDENCY_UNAVAILABLE", SYSTEM_BUSY),
    503: ("DEPENDENCY_UNAVAILABLE", SYSTEM_BUSY),
}


def _phrase(status: int) -> str:
    try:
        return HTTPStatus(status).phrase
    except ValueError:
        return ""


class ErrorTranslator:
    """异常 → 响应。每个应用一个，web.install 建。"""

    def __init__(
        self,
        *,
        catalog: ErrorCatalog,
        unavailable: tuple[type[Exception], ...] = (),
        protocol: Callable[[ErrorBody], dict[str, Any]] = ErrorBody.json,
    ) -> None:
        """catalog：这个服务的错误码。
        unavailable：这个服务的依赖连不上时抛的异常（向量库、Redis……），算 503。
        protocol：响应体怎么写；只有照着别人的协议说话的应用要给。"""
        self.catalog = catalog
        self._protocol = protocol
        self._unavailable = (
            httpx.TransportError,
            sa_exc.OperationalError,
            sa_exc.InterfaceError,
            ConnectionError,
            TimeoutError,
            *unavailable,
        )

    def install(self, app: FastAPI) -> None:
        async def handle(request: Request, exc: Exception) -> JSONResponse:
            return self.respond(exc, f"{request.method} {request.url.path}")

        # 照着别人的协议说话的应用，出错时回什么由那份协议说明
        if self._protocol is ErrorBody.json:
            self.catalog.document(app)
        for kind in (
            AppError,
            HTTPException,
            RequestValidationError,
            sa_exc.TimeoutError,
            *self._unavailable,
        ):
            app.add_exception_handler(kind, handle)

    def respond(self, exc: Exception, where: str) -> JSONResponse:
        failure = self.translate(exc, where)
        body = ErrorBody.new(failure.code, failure.message, failure.details)
        content = jsonable_encoder(self._protocol(body))
        return JSONResponse(content, status_code=failure.status, headers=failure.headers)

    def translate(self, exc: Exception, where: str = "") -> Failure:
        if isinstance(exc, AppError):
            return self._app_error(exc, where)
        if isinstance(exc, RequestValidationError):
            # ★ 不回显输入：请求体里可能有口令、密钥
            errors = [
                {"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")}
                for e in exc.errors()
            ]
            return Failure(422, "VALIDATION_FAILED", "请求参数不正确", {"errors": errors})
        if isinstance(exc, HTTPException):
            return self._http(exc, where)
        if isinstance(exc, sa_exc.TimeoutError):
            logger.warning("%s：数据库连接池占满：%s", where, exc)
            return self._busy(503, "DB_BUSY", retry_after_s=2)
        if isinstance(exc, self._unavailable):
            logger.warning("%s：依赖连不上：%r", where, exc)
            return self._busy(503, "DEPENDENCY_UNAVAILABLE", retry_after_s=2)
        logger.error("%s 失败", where, exc_info=exc)
        return self._busy(500, "INTERNAL")

    @staticmethod
    def _busy(status: int, code: str, *, retry_after_s: int = 0) -> Failure:
        headers = {"Retry-After": str(retry_after_s)} if retry_after_s else {}
        return Failure(status, code, SYSTEM_BUSY, headers=headers)

    def _app_error(self, exc: AppError, where: str) -> Failure:
        self.catalog.check(exc.code, exc.status_code, where)
        message, details = exc.message, exc.details
        if exc.status_code >= 500 and not exc.public:
            logger.warning(
                "%s：%s", where, exc.message, extra={"code": exc.code, "details": details}
            )
            message, details = SYSTEM_BUSY, {}
        headers = {"Retry-After": str(exc.retry_after_s)} if exc.retry_after_s else {}
        return Failure(exc.status_code, exc.code, message, details, headers=headers)

    def _http(self, exc: HTTPException, where: str) -> Failure:
        unlisted = f"HTTP_{exc.status_code}"
        code, message = _HTTP.get(exc.status_code, (unlisted, unlisted))
        self.catalog.check(code, exc.status_code, where)
        raw = exc.detail
        details = dict(raw) if isinstance(raw, Mapping) else {}
        if isinstance(raw, str) and raw != _phrase(exc.status_code):
            message = raw
        if exc.status_code >= 500:
            logger.warning("%s：%s", where, raw)
            message, details = SYSTEM_BUSY, {}
        return Failure(exc.status_code, code, message, details, dict(exc.headers or {}))
