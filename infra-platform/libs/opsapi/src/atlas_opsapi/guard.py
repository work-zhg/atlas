from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi import HTTPException, Request

from .i18n import t
from .signature import SignatureError, verify
from .stamp import OperatorStamp

__all__ = ["OpsGuard"]


class OpsGuard:
    def __init__(self, key: bytes | str | None, *, window: int = 300) -> None:
        self._key = key.encode() if isinstance(key, str) else key
        self._window = window

    @property
    def enabled(self) -> bool:
        return bool(self._key)

    async def verify(self, request: Request) -> OperatorStamp:
        if not self._key:
            raise HTTPException(403, t("ops.notEnabled"))
        path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
        body = await request.body()
        try:
            verify(self._key, request.method, path, body, request.headers, window=self._window)
        except SignatureError as exc:
            raise HTTPException(401, t("ops.notFromCenter", exc=exc)) from exc
        return OperatorStamp.from_headers(request.headers)

    async def view(self, request: Request) -> str:
        return (await self.verify(request)).who

    async def edit(self, request: Request) -> str:
        return (await self.verify(request)).who

    def dependency(self) -> Callable[..., Any]:
        async def _verify(request: Request) -> OperatorStamp:
            return await self.verify(request)

        return _verify
