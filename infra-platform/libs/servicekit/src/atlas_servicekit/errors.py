from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from http import HTTPStatus
from types import MappingProxyType
from typing import Any, ClassVar

import httpx
from atlas_base import SYSTEM_BUSY, AppError, current_context, localize, localize_all
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import exc as sa_exc
from starlette.exceptions import HTTPException

from .i18n import t
from .validation import said_fields

__all__ = ["ErrorBody", "ErrorCatalog", "ErrorTranslator", "Failure", "KnownError"]

logger = logging.getLogger(__name__)

_RAW_CHARS = 200


@dataclass(frozen=True)
class ErrorBody:
    code: str
    message: str
    details: Mapping[str, Any] = field(default_factory=dict)
    request_id: str = ""

    @classmethod
    def new(cls, code: str, message: str, details: Mapping[str, Any] | None = None) -> ErrorBody:
        here = current_context()
        request_id = here.request_id if here else ""
        return cls(code, localize(message), localize_all(details or {}), request_id)

    @classmethod
    def read(cls, response: httpx.Response) -> ErrorBody:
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
    statuses: tuple[int, ...]
    meaning: str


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
        plain = app.openapi

        def openapi() -> dict[str, Any]:
            if app.openapi_schema is None:
                self._describe(plain())
            return plain()

        app.openapi = openapi  # type: ignore[method-assign]

    def _describe(self, document: dict[str, Any]) -> None:
        schemas = document.setdefault("components", {}).setdefault("schemas", {})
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


_HTTP = {
    400: ("BAD_REQUEST", t("request.unreadable")),
    401: ("UNAUTHORIZED", t("common.signInFirst")),
    403: ("FORBIDDEN", t("common.noPermission")),
    404: ("NOT_FOUND", t("request.noSuchAddress")),
    405: ("METHOD_NOT_ALLOWED", t("request.methodNotAllowed")),
    409: ("CONFLICT", t("request.conflict")),
    422: ("VALIDATION_FAILED", t("request.invalid")),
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
    def __init__(
        self,
        *,
        catalog: ErrorCatalog,
        unavailable: tuple[type[Exception], ...] = (),
        protocol: Callable[[ErrorBody], dict[str, Any]] = ErrorBody.json,
    ) -> None:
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
            errors = said_fields(exc.errors())
            return Failure(422, "VALIDATION_FAILED", t("request.invalid"), {"errors": errors})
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
