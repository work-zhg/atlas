from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from pydantic import Field

from ...business import Business
from ...business.access import Member
from ...business.outline.rules import (
    RuleChangedOut,
    RuleCreatedOut,
    RuleOutlines,
    RulePublishedOut,
    RuleSwitchedOut,
)
from ...business.outline.search import FoundOut, MetricsOut, OutlineSearch
from ...business.outline.shapes import (
    Given,
    RuleEdit,
    RuleNew,
    RuleOutlineOut,
    Subject,
    TrialOut,
    TryIn,
)
from ...errors import Forbidden
from ...i18n import t
from .deps import PREFIX, MemberDep

__all__ = ["OutlineRoutes"]


async def _person(request: Request, who: MemberDep) -> Member:
    acting = (request.headers.get("x-auth-uid") or "").strip()
    if acting and acting != who.uid:
        raise Forbidden("PEOPLE_ONLY", t("outline.peopleOnly"))
    return who


PersonDep = Annotated[Member, Depends(_person)]
Ref = Annotated[str, Field(min_length=1, max_length=300)]


class RuleTrialIn(Subject):
    tries: list[TryIn] = Field(default_factory=list, max_length=5)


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
    def __init__(self, business: Business) -> None:
        self._b = business
        self.router = APIRouter(prefix=f"{PREFIX}/outlines", tags=["业务告警（按名称）"])
        add = self.router.add_api_route
        add("/search", self.search, methods=["GET"])
        add("/metrics", self.metrics, methods=["GET"])
        add("/rule", self.read, methods=["GET"])
        add("/trial", self.trial, methods=["POST"])
        add("/rules", self.create, methods=["POST"])
        add("/rule", self.update, methods=["PATCH"])
        add("/rule/publish", self.publish, methods=["POST"])
        add("/rule/switch", self.switch, methods=["POST"])

    async def search(
        self, who: PersonDep, q: Annotated[str, Query(max_length=100)] = ""
    ) -> FoundOut:
        """按关键词找我能看的规则，并列出通知渠道和我能管哪几类；几个词要同时出现。"""
        return await OutlineSearch(who, self._b).search(q)

    async def metrics(
        self,
        who: PersonDep,
        metric: Annotated[str, Query(max_length=100)] = "",
        by: Annotated[str, Query(max_length=100)] = "",
        q: Annotated[str, Query(max_length=100)] = "",
    ) -> MetricsOut:
        """能盯哪些数、数据截至哪天；写了 metric 和 by，再列出有哪些对象，最多 50 个。"""
        return await OutlineSearch(who, self._b).metrics(metric, by, q)

    async def read(
        self, who: PersonDep, rule: Annotated[str, Query(max_length=300)]
    ) -> RuleOutlineOut:
        """读一条规则，rule 是规则的名称或页面的链接；同时用现有的数算一遍。"""
        return await RuleOutlines(who, self._b).read(rule)

    async def trial(self, who: PersonDep, body: RuleTrialIn) -> TrialOut:
        """不保存，用现有的数算一遍：现在是多少，每个阈值过去会怎样。"""
        return await RuleOutlines(who, self._b).trial(body, body.tries)

    async def create(self, who: PersonDep, body: RuleNew) -> RuleCreatedOut:
        """新建规则，存成草稿，不通知任何人。同样的草稿刚才已经建好了，返回那一条。"""
        return await RuleOutlines(who, self._b).create(body)

    async def update(self, who: PersonDep, body: RuleEditIn) -> RuleChangedOut:
        """改草稿，只写要改的。rev 和现在的不一样就不保存，返回最新的内容。"""
        return await RuleOutlines(who, self._b).update(body.rule, body.rev, body)

    async def publish(self, who: PersonDep, body: RuleReleaseIn) -> RulePublishedOut:
        """发布草稿，马上用现有的数算一次。只发布 rev 那一版；不能发布时写明原因。"""
        return await RuleOutlines(who, self._b).publish(body.rule, body.rev)

    async def switch(self, who: PersonDep, body: RuleSwitchIn) -> RuleSwitchedOut:
        """启用或停用。启用的是最后发布的那一版，不是草稿；停用会关闭未恢复的告警。"""
        return await RuleOutlines(who, self._b).switch(body.rule, on=body.enabled)
