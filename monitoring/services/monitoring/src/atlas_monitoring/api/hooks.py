from __future__ import annotations

import secrets
from typing import Annotated, Any

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, SecretStr

from ..alerts.intake import AlertIntake
from ..i18n import t

__all__ = ["AlertHook"]


class HookIn(BaseModel):
    alerts: list[dict[str, Any]]


class AlertHook:
    def __init__(self, intake: AlertIntake, token: SecretStr | None) -> None:
        self._intake = intake
        self._token = token.get_secret_value() if token else ""
        self.router = APIRouter(prefix="/internal", tags=["internal"])
        self.router.add_api_route("/alerts", self.receive, methods=["POST"], status_code=204)

    async def receive(self, body: HookIn, authorization: Annotated[str, Header()] = "") -> None:
        """有变化了：不看带来的内容，回头向 Alertmanager 问一遍现在有哪些。"""
        scheme, _, given = authorization.partition(" ")
        right = secrets.compare_digest(given.encode(), self._token.encode())
        if not self._token or scheme.lower() != "bearer" or not right:
            raise HTTPException(401, t("hook.badToken"))
        await self._intake.sync()
