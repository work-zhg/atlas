"""接口的错误翻译：底座的统一格式，加上 Atlas 自己的几种异常。

过渡期还带着原来的 {"error": {"kind", "message", "details"}}：chat-ui（网页、手机）按它分支。
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from atlas_base import AppError
from atlas_engine.contracts import EngineError
from atlas_servicekit import ErrorKind, Failure, install, legacy_detail
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ..device.gateway import GatewayUnavailable
from ..errors import CapabilityUnavailable
from ..providers.filesystem import STORAGE_ERRORS
from ..stream.gate import StreamsBusy

__all__ = ["install_errors"]


def _legacy(failure: Failure) -> dict[str, Any]:
    if failure.kind in (ErrorKind.HTTP, ErrorKind.VALIDATION):  # FastAPI 自带的写法：detail
        return legacy_detail(failure)
    details = {k: str(v) for k, v in failure.details.items()}
    return {"error": {"kind": failure.code.lower(), "message": failure.message, "details": details}}


class _Translated(AppError):
    """不是 AppError 的异常，写成同样的几项。"""

    def __init__(self, status: int, kind: str, message: str, *, retry_after_s: int = 0) -> None:
        super().__init__(kind.upper(), message)
        self.status_code = status
        self.retry_after_s = retry_after_s


def _engine(exc: EngineError) -> AppError:
    """engine 的 InvalidSpec 在这里变成 400 —— 编辑器点保存时就能看到「opus-5 不接受
    temperature」，而不是等到某次 run 才炸（§3 D3）。"""
    out = _Translated(503 if exc.retryable else 400, exc.kind, exc.message)
    out.details = dict(exc.details)
    return out


def _streams(exc: StreamsBusy) -> AppError:
    """★ 明确拒绝，不排队等一个可能几小时才释放的槽位。"""
    return _Translated(503, "streams_busy", str(exc), retry_after_s=5)


def _capability(exc: CapabilityUnavailable) -> AppError | None:
    """请求里用到的依赖服务连不上（模型平台、MCP 网关、知识库……）：503 可重试，一行日志。

    ★ 原先落到 500，每次都打一屏堆栈：运营中心重试开通初始化时，日志里大半是它刷的
      （多人验证 2026-12-14「顺带看到的」）。
    ★ 不是依赖故障的（system_fault 为假，配置、授权一类）是 500 并记堆栈：这里只收依赖故障。
    """
    return _Translated(503, exc.kind, str(exc), retry_after_s=5) if exc.system_fault else None


def _device(exc: GatewayUnavailable) -> AppError:
    return _Translated(503, "device_gateway_unavailable", f"设备网关不可用：{exc}")


def install_errors(app: FastAPI) -> None:
    """放在 create_app 的最后：请求号、访问日志、指标、错误翻译。"""
    errors = install(app, legacy=_legacy, unavailable=STORAGE_ERRORS)

    def handler(
        translate: Callable[[Any], AppError | None],
    ) -> Callable[[Request, Exception], Awaitable[JSONResponse]]:
        async def handle(request: Request, exc: Exception) -> JSONResponse:
            return errors.respond(translate(exc) or exc, f"{request.method} {request.url.path}")

        return handle

    app.add_exception_handler(EngineError, handler(_engine))
    app.add_exception_handler(StreamsBusy, handler(_streams))
    app.add_exception_handler(CapabilityUnavailable, handler(_capability))
    app.add_exception_handler(GatewayUnavailable, handler(_device))
