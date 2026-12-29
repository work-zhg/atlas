from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from atlas_base import AppError, said
from atlas_engine.contracts import EngineError
from atlas_servicekit import install
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ..device.gateway import GatewayUnavailable
from ..errors import CATALOG, CapabilityUnavailable
from ..i18n import t
from ..providers.filesystem import STORAGE_ERRORS
from ..stream.gate import StreamsBusy

__all__ = ["install_errors"]


class _Translated(AppError):
    def __init__(self, status: int, code: str, message: str, *, retry_after_s: int = 0) -> None:
        super().__init__(code, message)
        self.status_code = status
        self.retry_after_s = retry_after_s


def _engine(exc: EngineError) -> AppError:
    out = _Translated(503 if exc.retryable else 400, exc.kind.upper(), exc.message)
    out.details = dict(exc.details)
    return out


def _streams(exc: StreamsBusy) -> AppError:
    return _Translated(503, "STREAMS_BUSY", said(exc), retry_after_s=5)


def _capability(exc: CapabilityUnavailable) -> AppError | None:
    if not exc.system_fault:
        return None
    return _Translated(503, exc.kind.upper(), said(exc), retry_after_s=5)


def _device(exc: GatewayUnavailable) -> AppError:
    return _Translated(503, "DEVICE_GATEWAY_UNAVAILABLE", t("device.gatewayUnavailable", exc=exc))


def install_errors(app: FastAPI) -> None:
    errors = install(app, catalog=CATALOG, unavailable=STORAGE_ERRORS)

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
