"""错误响应：全平台一种格式。

    {"code": "REPORT_NAME_TAKEN", "message": "已经有同名的看板，换个名字", "details": {…},
     "request_id": "7f3a…"}

    code        给程序看；前端按它决定怎么做，不匹配文字
    message     给人看。5xx 用户处理不了，一律只说「系统忙不过来了」，原文进日志
    request_id  用户能复制给运维的编号，一搜就是这次请求在所有服务里的日志

写的一方（ErrorTranslator）和读的一方（调内部服务的客户端）都用 ErrorBody。
★ 照着别人的协议说话的应用（模型接口）用 protocol 说明自己的写法，不用平台的格式。
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from http import HTTPStatus
from typing import Any

import httpx
from atlas_base import SYSTEM_BUSY, AppError, current_context
from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy import exc as sa_exc
from starlette.exceptions import HTTPException

__all__ = ["ErrorBody", "ErrorTranslator", "Failure"]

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
class Failure:
    status: int
    code: str
    message: str
    details: Mapping[str, Any] = field(default_factory=dict)
    headers: Mapping[str, str] = field(default_factory=dict)


#: 框架自己抛的、没写说明的
_PHRASES = {
    401: "请先登录",
    403: "没有权限",
    404: "没有这个地址",
    405: "这个地址不支持这种请求方法",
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
        unavailable: tuple[type[Exception], ...] = (),
        protocol: Callable[[ErrorBody], dict[str, Any]] = ErrorBody.json,
    ) -> None:
        """unavailable：这个服务的依赖连不上时抛的异常（向量库、Redis……），算 503。
        protocol：响应体怎么写；只有照着别人的协议说话的应用要给。"""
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

    @staticmethod
    def _app_error(exc: AppError, where: str) -> Failure:
        message, details = exc.message, exc.details
        if exc.status_code >= 500 and not exc.public:
            logger.warning(
                "%s：%s", where, exc.message, extra={"code": exc.code, "details": details}
            )
            message, details = SYSTEM_BUSY, {}
        headers = {"Retry-After": str(exc.retry_after_s)} if exc.retry_after_s else {}
        return Failure(exc.status_code, exc.code, message, details, headers=headers)

    @staticmethod
    def _http(exc: HTTPException, where: str) -> Failure:
        try:
            code = HTTPStatus(exc.status_code).name
        except ValueError:
            code = f"HTTP_{exc.status_code}"
        raw = exc.detail
        details = dict(raw) if isinstance(raw, Mapping) else {}
        message = _PHRASES.get(exc.status_code, code)
        if isinstance(raw, str) and raw != _phrase(exc.status_code):
            message = raw
        if exc.status_code >= 500:
            logger.warning("%s：%s", where, raw)
            message, details = SYSTEM_BUSY, {}
        return Failure(exc.status_code, code, message, details, dict(exc.headers or {}))
