"""错误响应：全平台一种格式。

    {"code": "REPORT_NAME_TAKEN", "message": "已经有同名的看板，换个名字", "details": {…},
     "request_id": "7f3a…"}

    code        给程序看；前端按它决定怎么做，不匹配文字
    message     给人看。5xx 用户处理不了，一律只说「系统忙不过来了」，原文进日志
    request_id  用户能复制给运维的编号，一搜就是这次请求在所有服务里的日志

★ 换格式的过渡期：各服务原来的字段（detail、error.kind……）一起给，前端全部切到新的再删 ——
  见 Legacy。
★ 照着别人的协议说话的接口（模型接口、MCP）自己处理，不走这里。
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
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

__all__ = ["ErrorKind", "ErrorTranslator", "Failure", "Legacy", "legacy_detail", "legacy_http"]

logger = logging.getLogger(__name__)


class ErrorKind(StrEnum):
    """这个错误是怎么来的（过渡期的旧字段按它决定写成什么样）。"""

    APP = "app"  # 业务里抛的「有名字的错误」
    HTTP = "http"  # 框架抛的：没有这个地址、方法不对、依赖里直接 raise HTTPException
    VALIDATION = "validation"  # 请求参数不对
    SYSTEM = "system"  # 没料到的，或者下游、数据库连不上


@dataclass(frozen=True)
class Failure:
    status: int
    code: str
    message: str
    details: Mapping[str, Any] = field(default_factory=dict)
    kind: ErrorKind = ErrorKind.APP
    #: HTTPException 原来的 detail（字符串，或者调用方给的结构）
    raw: Any = None
    headers: Mapping[str, str] = field(default_factory=dict)


#: 过渡期：把 Failure 写成这个服务原来的字段，和新格式合在一个响应里
Legacy = Callable[[Failure], Mapping[str, Any]]


def legacy_http(failure: Failure) -> dict[str, Any]:
    """默认：只有直接抛的 HTTPException 还带着 FastAPI 的 detail（运营中心、公共前端组件在读）。"""
    return {"detail": failure.raw} if failure.kind is ErrorKind.HTTP else {}


def legacy_detail(failure: Failure) -> dict[str, Any]:
    """FastAPI 风格的旧格式：detail 放说明（参数不对时放错误列表），context 放细节。"""
    if failure.kind is ErrorKind.VALIDATION:
        return {"detail": failure.details.get("errors", [])}
    if failure.kind is ErrorKind.HTTP:
        return {"detail": failure.raw}
    return {
        "detail": failure.message,
        **({"context": dict(failure.details)} if failure.details else {}),
    }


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
        self, *, legacy: Legacy = legacy_http, unavailable: tuple[type[Exception], ...] = ()
    ) -> None:
        """unavailable：这个服务的依赖连不上时抛的异常（向量库、Redis……），算 503。"""
        self._legacy = legacy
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
        here = current_context()
        body = {
            **self._legacy(failure),
            "code": failure.code,
            "message": failure.message,
            "details": dict(failure.details),
            "request_id": here.request_id if here else "",
        }
        return JSONResponse(
            jsonable_encoder(body), status_code=failure.status, headers=dict(failure.headers)
        )

    def translate(self, exc: Exception, where: str = "") -> Failure:
        if isinstance(exc, AppError):
            return self._app_error(exc, where)
        if isinstance(exc, RequestValidationError):
            # ★ 不回显输入：请求体里可能有口令、密钥
            errors = [
                {"loc": e.get("loc"), "msg": e.get("msg"), "type": e.get("type")}
                for e in exc.errors()
            ]
            return Failure(
                422,
                "VALIDATION_FAILED",
                "请求参数不正确",
                {"errors": errors},
                kind=ErrorKind.VALIDATION,
            )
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
        return Failure(status, code, SYSTEM_BUSY, kind=ErrorKind.SYSTEM, headers=headers)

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
            message, details, raw = SYSTEM_BUSY, {}, SYSTEM_BUSY
        return Failure(
            exc.status_code,
            code,
            message,
            details,
            kind=ErrorKind.HTTP,
            raw=raw,
            headers=dict(exc.headers or {}),
        )
