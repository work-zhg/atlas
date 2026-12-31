from __future__ import annotations

from typing import TypedDict

from atlas_dataviews import Asker
from fastapi import APIRouter, Request

from ..rules import CONDITIONS_MAX
from ..wiring import Monitoring
from .deps import PREFIX, AnyoneDep

__all__ = ["MeRoutes", "ViewReaders"]


class MeOut(TypedDict):
    """configures 为 false 是没有角色，只显示「没有访问权限」。views 是有没有接分析库。"""

    name: str
    configures: bool
    platform: bool
    views: bool
    max_rules: int
    max_conditions: int
    max_rows: int
    max_channels: int
    notify_hours: str


class ViewReaders:
    def __init__(self, app: Monitoring) -> None:
        self._access = app.access

    async def asker(self, request: Request) -> Asker:
        who = await self._access.member(request.headers)
        who.must_configure()
        return who.asker

    async def platform(self, request: Request) -> None:
        (await self._access.member(request.headers)).must_run_platform()


class MeRoutes:
    def __init__(self, app: Monitoring) -> None:
        self._app = app
        self.router = APIRouter(prefix=PREFIX, tags=["我"])
        self.router.add_api_route("/me", self.me, methods=["GET"])

    async def me(self, who: AnyoneDep) -> MeOut:
        """我是谁、能做什么；没有角色也能调。"""
        s = self._app.settings
        return {
            "name": who.name,
            "configures": who.configures,
            "platform": who.platform,
            "views": self._app.views.connected,
            "max_rules": s.biz_max_rules,
            "max_conditions": CONDITIONS_MAX,
            "max_rows": s.biz_max_objects,
            "max_channels": s.biz_max_channels,
            "notify_hours": s.notify_hours,
        }
