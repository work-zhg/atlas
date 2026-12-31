from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field

from ..access import Member
from ..errors import Forbidden
from ..i18n import t
from ..outline.names import ChannelNames
from ..outline.rules import (
    RuleChangedOut,
    RuleCreatedOut,
    RuleOutlines,
    RulePublishedOut,
    RuleSwitchedOut,
)
from ..outline.search import FoundOut, OutlineSearch, ViewsFoundOut
from ..outline.shapes import Given, RuleEdit, RuleNew, RuleOutlineOut, TrialGiven, TrialOut
from ..wiring import Monitoring
from .deps import PREFIX, MemberDep

__all__ = ["OutlineRoutes"]


async def _person(request: Request, who: MemberDep) -> Member:
    acting = (request.headers.get("x-auth-uid") or "").strip()
    if acting and acting != who.uid:
        raise Forbidden("PEOPLE_ONLY", t("outline.peopleOnly"))
    return who


PersonDep = Annotated[Member, Depends(_person)]
Ref = Annotated[str, Field(min_length=1, max_length=300)]


class RuleEditIn(RuleEdit):
    rule: Ref
    rev: Annotated[int, Field(ge=1)]


class RuleReleaseIn(Given):
    rule: Ref
    rev: Annotated[int, Field(ge=1)]


class RuleSwitchIn(Given):
    rule: Ref
    enabled: bool


class OutlineRoutes:
    def __init__(self, app: Monitoring) -> None:
        self._app = app
        self.router = APIRouter(prefix=f"{PREFIX}/outlines", tags=["告警规则（按名称）"])
        add = self.router.add_api_route
        add("/search", self.search, methods=["GET"])
        add("/views", self.views, methods=["GET"])
        add("/rule", self.read, methods=["GET"])
        add("/trial", self.trial, methods=["POST"])
        add("/rules", self.create, methods=["POST"])
        add("/rule", self.update, methods=["PATCH"])
        add("/rule/publish", self.publish, methods=["POST"])
        add("/rule/switch", self.switch, methods=["POST"])

    async def _names(self) -> ChannelNames:
        return ChannelNames(await self._app.channels.all())

    async def _searching(self, who: Member) -> OutlineSearch:
        sight = await self._app.sights.of(who)
        return OutlineSearch(who, sight, self._app, await self._names())

    async def _rules(self, who: Member) -> RuleOutlines:
        sight = await self._app.sights.of(who)
        return RuleOutlines(who, sight, self._app, await self._names())

    async def search(
        self, who: PersonDep, q: Annotated[str, Query(max_length=100)] = ""
    ) -> FoundOut:
        """按关键词找我能看的规则，并列出通知渠道；几个词要同时出现。"""
        return await (await self._searching(who)).search(q)

    async def views(
        self, who: PersonDep, view: Annotated[str, Query(max_length=100)] = ""
    ) -> ViewsFoundOut:
        """能用哪些数据视图、数据截至什么时候；写了 view 就只回那一张，带上它的字段。"""
        return await (await self._searching(who)).views(view.strip())

    async def read(
        self, who: PersonDep, rule: Annotated[str, Query(max_length=300)]
    ) -> RuleOutlineOut:
        """读一条规则，rule 是规则的名称或页面的链接；同时用现有的数算一遍。"""
        return await (await self._rules(who)).read(rule)

    async def trial(self, who: PersonDep, body: TrialGiven) -> TrialOut:
        """不保存，用现有的数算一遍：查出来是什么，照这些条件会触发哪几个。"""
        return await (await self._rules(who)).trial(body)

    async def create(self, who: PersonDep, body: RuleNew) -> RuleCreatedOut:
        """先试运行，查得出来才存成草稿，不通知任何人。同样的草稿刚才已经建好了，返回那一条。"""
        return await (await self._rules(who)).create(body)

    async def update(self, who: PersonDep, body: RuleEditIn) -> RuleChangedOut:
        """改草稿，只写要改的。rev 和现在的不一样就不保存，返回最新的内容。"""
        return await (await self._rules(who)).update(body.rule, body.rev, body)

    async def publish(self, who: PersonDep, body: RuleReleaseIn) -> RulePublishedOut:
        """发布草稿。只发布 rev 那一版；不能发布时写明原因。"""
        return await (await self._rules(who)).publish(body.rule, body.rev)

    async def switch(self, who: PersonDep, body: RuleSwitchIn) -> RuleSwitchedOut:
        """启用或停用。启用的是最后发布的那一版，不是草稿；停用会关闭未恢复的告警。"""
        return await (await self._rules(who)).switch(body.rule, on=body.enabled)
