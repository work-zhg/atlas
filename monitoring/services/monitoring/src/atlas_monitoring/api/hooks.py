"""/internal/alerts：Alertmanager 把告警转到这里（只在集群内，不经 API 网关）。

★ 要带令牌：集群里别的 Pod 也连得上这个端口，谁都能发的话，就能伪造告警让平台到处发消息。
★ 只记下来就回 200，发通知由定时任务做：回得慢了 Alertmanager 会当成失败重发。
"""

from __future__ import annotations

import secrets
from datetime import datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, SecretStr

from ..alerts import AlertService, Incoming
from ..alerts.alertmanager import summary_of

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
            raise HTTPException(401, "令牌不对")
        await self._alerts.receive(
            [
                Incoming(
                    a.labels,
                    summary_of(a.annotations),
                    a.status == "firing",
                    a.startsAt,
                )
                for a in body.alerts
            ]
        )
