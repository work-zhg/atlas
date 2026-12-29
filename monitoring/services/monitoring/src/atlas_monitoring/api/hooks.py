from __future__ import annotations

import secrets
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, SecretStr

from ..alerts import AlertService, Incoming, annotated
from ..alerts.alertmanager import summary_of
from ..i18n import t

__all__ = ["AlertHook"]


class HookAlertIn(BaseModel):
    status: Literal["firing", "resolved"]
    labels: dict[str, str]
    annotations: dict[str, str] = {}
    startsAt: datetime


class HookIn(BaseModel):
    alerts: list[HookAlertIn]


class AlertHook:
    def __init__(self, alerts: AlertService, token: SecretStr | None) -> None:
        self._alerts = alerts
        self._token = token.get_secret_value() if token else ""
        self.router = APIRouter(prefix="/internal", tags=["internal"])
        self.router.add_api_route("/alerts", self.receive, methods=["POST"], status_code=204)

    async def receive(self, body: HookIn, authorization: Annotated[str, Header()] = "") -> None:
        scheme, _, given = authorization.partition(" ")
        right = secrets.compare_digest(given.encode(), self._token.encode())
        if not self._token or scheme.lower() != "bearer" or not right:
            raise HTTPException(401, t("hook.badToken"))
        await self._alerts.receive(
            [
                Incoming(
                    a.labels,
                    annotated(a.annotations, "title", a.labels.get("alertname", "")),
                    summary_of(a.annotations),
                    a.status == "firing",
                    a.startsAt,
                )
                for a in body.alerts
            ]
        )
