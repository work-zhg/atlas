from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import timedelta
from typing import Any, NotRequired
from uuid import UUID

from atlas_base import iso
from pydantic import ValidationError

from ...configs import LEVEL_TITLES, Level, Problem
from ...errors import Conflict, Invalid, NotFound
from ...i18n import t
from ..access import Member
from ..catalog import Found, spoken
from ..definition import Picked, RuleDef, Threshold, changed, condition_text, problems
from ..figures import figure
from ..model import BizAlert, RuleState
from ..query import RECENT_DAYS
from ..rules import RuleView, too_many_objects
from ..service import Business
from .links import Links
from .names import Names
from .shapes import (
    LevelEditIn,
    LevelOut,
    NotPublished,
    NotSaved,
    NotSwitched,
    ProblemOut,
    RingingOut,
    RuleEdit,
    RuleNew,
    RuleOutlineOut,
    Subject,
    TrialOut,
    TryIn,
)
from .trial import Trials

__all__ = [
    "RuleChangedOut",
    "RuleCreatedOut",
    "RuleOutlines",
    "RulePublishedOut",
    "RuleSwitchedOut",
]

_ID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", re.IGNORECASE)
_RINGING = 10


class RuleCreatedOut(RuleOutlineOut):
    """saved 为 false 时没有新建，内容是占着这个名称的那一条。

    already 表示同样的草稿刚才已经建好了，没有再建一条。
    """

    saved: bool
    already: bool
    reason: NotRequired[NotSaved]


class RuleChangedOut(RuleOutlineOut):
    """没有保存时 reason 写原因，内容是最新的草稿。changed 是这次改了什么。"""

    saved: bool
    reason: NotRequired[NotSaved]
    changed: NotRequired[str]


class RulePublishedOut(RuleOutlineOut):
    """already 表示没有新的草稿，正在用的就是这一份。"""

    published: bool
    already: NotRequired[bool]
    reason: NotRequired[NotPublished]


class RuleSwitchedOut(RuleOutlineOut):
    switched: bool
    reason: NotRequired[NotSwitched]


class RuleOutlines:
    def __init__(self, who: Member, business: Business) -> None:
        self._who = who
        self._b = business
        self._links = Links(business.settings)
        self._trials = Trials(business.previewer, business.settings, business.clock)

    async def read(self, ref: str) -> RuleOutlineOut:
        return await self._shown(await self._names(), await self._rule(ref))

    async def trial(self, about: Subject, tries: Sequence[TryIn]) -> TrialOut:
        names = await self._names()
        bars = [Threshold(op=x.op, value=x.value) for x in tries]
        d = await self._subject(names, about, bars[:1] or [Threshold()])
        return await self._trials.of(self._who, names, d, bars=bars)

    async def create(self, given: RuleNew) -> RuleCreatedOut:
        names = await self._names()
        levels = [
            Threshold(
                level=x.level, op=x.op, value=x.value, channels=names.channel_uuids(x.channels)
            )
            for x in given.levels
        ]
        d = _with(
            await self._subject(names, given, levels),
            name=given.name,
            remind=given.remind,
            window=given.window,
            tell_recovery=given.tell_recovery,
        )
        try:
            made = await self._b.rules.create(self._who, d, publish=False)
        except Conflict as exc:
            held = await self._b.rules.named(self._who, d.name) if _name_taken(exc) else None
            if held is None:
                raise
            same = held.live is None and held.draft == d
            mine = held.rule.updated_by_uid == self._who.uid
            shown = await self._shown(names, held)
            if same and mine:
                return {**shown, "saved": True, "already": True}
            return {**shown, "saved": False, "already": False, "reason": "name_taken"}
        view = await self._b.rules.get(self._who, made)
        return {**await self._shown(names, view), "saved": True, "already": False}

    async def update(self, ref: str, rev: int, edit: RuleEdit) -> RuleChangedOut:
        names = await self._names()
        view = await self._rule(ref)
        self._who.must_manage(*view.rule.categories)
        if view.rule.revision != rev:
            return await self._not_saved(names, view, "draft_changed")
        before = view.draft or view.shown
        after = await self._edited(names, before, edit)
        if after != before:
            uuid = view.rule.rule_uuid
            try:
                await self._b.rules.save(self._who, uuid, after, revision=rev, publish=False)
            except Conflict as exc:
                view = await self._b.rules.get(self._who, uuid)
                if exc.code == "RULE_CHANGED":
                    return await self._not_saved(names, view, "draft_changed")
                if _name_taken(exc):
                    return await self._not_saved(names, view, "name_taken")
                raise
            view = await self._b.rules.get(self._who, uuid)
        said = changed(before, after, names.catalog)
        return {**await self._shown(names, view), "saved": True, "changed": said}

    async def _not_saved(self, names: Names, view: RuleView, why: NotSaved) -> RuleChangedOut:
        return {**await self._shown(names, view), "saved": False, "reason": why}

    async def publish(self, ref: str, rev: int) -> RulePublishedOut:
        names = await self._names()
        view = await self._rule(ref)
        self._who.must_manage(*view.rule.categories)
        shown = await self._shown(names, view)
        if view.rule.revision != rev:
            return {**shown, "published": False, "reason": "draft_changed"}
        if view.draft is None:
            if view.rule.state == RuleState.ON.value:
                return {**shown, "published": True, "already": True}
            return {**shown, "published": False, "reason": "switched_off"}
        if shown["problems"]:
            return {**shown, "published": False, "reason": "has_problems"}
        if not shown["trial"]["tried"]:
            return {**shown, "published": False, "reason": "cannot_try"}
        uuid = view.rule.rule_uuid
        why: NotPublished | None = None
        try:
            await self._b.rules.save(self._who, uuid, view.draft, revision=rev, publish=True)
        except Conflict as exc:
            if exc.code != "RULE_CHANGED":
                raise
            why = "draft_changed"
        except Invalid as exc:
            if exc.code != "RULE_INVALID":
                raise
            why = "has_problems"
        latest = await self._shown(names, await self._b.rules.get(self._who, uuid))
        if why is not None:
            return {**latest, "published": False, "reason": why}
        return {**latest, "published": True, "already": False}

    async def switch(self, ref: str, *, on: bool) -> RuleSwitchedOut:
        names = await self._names()
        view = await self._rule(ref)
        self._who.must_manage(*view.rule.categories)
        why: NotSwitched | None = None
        if view.rule.live_version is None:
            why = "never_published"
        else:
            try:
                await self._b.rules.switch(self._who, view.rule.rule_uuid, on=on)
            except Invalid as exc:
                if exc.code != "RULE_INVALID":
                    raise
                why = "has_problems"
            view = await self._b.rules.get(self._who, view.rule.rule_uuid)
        shown = await self._shown(names, view)
        if why is not None:
            return {**shown, "switched": False, "reason": why}
        return {**shown, "switched": True}

    async def _names(self) -> Names:
        source = await self._b.sources.require()
        catalog = await self._b.catalogs.of(source.provider)
        channels = await self._b.channels.all()
        return Names(self._who, source, catalog, channels, self._b.readings)

    async def _rule(self, ref: str) -> RuleView:
        given = _ID.findall(ref)
        try:
            if given:
                return await self._b.rules.get(self._who, UUID(given[-1]))
        except NotFound:
            pass
        view = None if given else await self._b.rules.named(self._who, ref.strip())
        if view is None:
            raise NotFound("RULE_NOT_FOUND", t("outline.noRule", rule=ref))
        return view

    async def _subject(self, names: Names, about: Subject, levels: Sequence[Threshold]) -> RuleDef:
        found = names.metric(about.metric)
        group = names.dimension(found.table, about.group).key if about.group else ""
        within, only = await self._only(names, found, about.within, about.only)
        return RuleDef(
            metric=found.metric.key,
            span=about.span,
            group=group,
            within=within,
            only=only,
            levels=[*levels],
        )

    async def _only(
        self,
        names: Names,
        found: Found,
        within: str,
        only: Sequence[str],
        was: RuleDef | None = None,
    ) -> tuple[str, list[Picked]]:
        if not within:
            if only:
                raise Invalid("OUTLINE_UNCLEAR", t("outline.onlyNeedsWithin"))
            return "", []
        by = names.dimension(found.table, within)
        if not only:
            raise Invalid("OUTLINE_UNCLEAR", t("business.choose", what=spoken(by.title)))
        held = was.only if was is not None and was.within == by.key else ()
        return by.key, await names.objects(found.table, by, only, held)

    async def _edited(self, names: Names, d: RuleDef, edit: RuleEdit) -> RuleDef:
        new: dict[str, Any] = {
            key: value
            for key in ("name", "span", "remind", "window", "tell_recovery")
            if (value := getattr(edit, key)) is not None
        }
        found = names.metric(edit.metric) if edit.metric else names.catalog.find(d.metric)
        if found is None:
            raise Invalid("OUTLINE_UNKNOWN", t("business.metricGone"))
        new["metric"] = found.metric.key
        if "group" in edit.clear:
            new["group"] = ""
        elif edit.group:
            new["group"] = names.dimension(found.table, edit.group).key
        if "only" in edit.clear:
            new["within"], new["only"] = "", []
        elif edit.only is not None:
            within = edit.within or d.within
            new["within"], new["only"] = await self._only(names, found, within, edit.only, d)
        elif edit.within:
            by = names.dimension(found.table, edit.within)
            if by.key != d.within:
                raise Invalid("OUTLINE_UNCLEAR", t("business.choose", what=spoken(by.title)))
        new["levels"] = self._levels(names, d.levels, edit)
        return _with(d, **new)

    def _levels(self, names: Names, given: Sequence[Threshold], edit: RuleEdit) -> list[Threshold]:
        levels = {x.level: x for x in given}
        for one in edit.levels:
            if (was := levels.get(one.level)) is None and one.value is None:
                title = LEVEL_TITLES[one.level]
                raise Invalid("OUTLINE_UNCLEAR", t("outline.newLevelNeedsValue", level=title))
            levels[one.level] = _level(names, was or Threshold(level=one.level), one)
        for gone in edit.remove_levels:
            levels.pop(gone, None)
        if not levels:
            raise Invalid("OUTLINE_UNCLEAR", t("outline.keepOneLevel"))
        return [*levels.values()]

    async def _shown(self, names: Names, view: RuleView) -> RuleOutlineOut:
        rule, d, catalog = view.rule, view.draft or view.shown, names.catalog
        found = catalog.find(d.metric)
        since = self._b.clock() - timedelta(days=RECENT_DAYS)
        ringing, rang = await self._b.alerts.of_rule(rule.rule_uuid, since=since, limit=_RINGING)
        trial = await self._trials.of(self._who, names, d, rule_uuid=rule.rule_uuid)
        wrong = problems(d, catalog, names.channels)
        objects = trial["figures"].get("objects", 0) if "figures" in trial else 0
        if hit := too_many_objects(d, objects, self._b.settings.biz_max_objects):
            wrong.append(hit)
        out: RuleOutlineOut = {
            "name": d.name,
            "category": catalog.category_title(rule.draft_category or rule.category),
            "can_edit": self._who.manages >= rule.categories,
            "state": RuleState(rule.state),
            "rev": rule.revision,
            "version_no": rule.live_version or 0,
            "metric": spoken(found.metric.title) if found else d.metric,
            "unit": spoken(found.metric.unit) if found else "",
            "span": d.span,
            "levels": [_level_out(names, x, found) for x in d.levels],
            "remind": d.remind,
            "window": d.window,
            "tell_recovery": d.tell_recovery,
            "problems": [_problem(p) for p in wrong],
            "ringing": [_ringing(a, found, silenced=a.silenced(self._b.clock())) for a in ringing],
            "ringing_count": view.firing,
            "rang_in_30_days": rang,
            "trial": trial,
            "updated_by": rule.updated_by,
            "link": self._links.rule(rule.rule_uuid),
        }
        if found is not None and (group := found.table.dimension(d.group)):
            out["group"] = spoken(group.title)
        if found is not None and (within := found.table.dimension(d.within)):
            out["within"], out["only"] = spoken(within.title), [p.name or p.key for p in d.only]
        if rule.problem:
            out["trouble"] = rule.problem
        if view.live is not None and view.draft is not None and view.live != view.draft:
            out["unpublished"] = changed(view.live, view.draft, catalog)
        return out


def _with(d: RuleDef, **new: Any) -> RuleDef:
    try:
        return RuleDef.model_validate(d.model_copy(update=new).model_dump())
    except ValidationError as exc:
        raise Invalid("OUTLINE_UNCLEAR", t("outline.tooMuch")) from exc


def _name_taken(exc: Conflict) -> bool:
    return exc.code == "NAME_TAKEN"


def _level(names: Names, was: Threshold, edit: LevelEditIn) -> Threshold:
    gone = set(names.channel_uuids(edit.remove_channels))
    kept = [c for c in was.channels if c not in gone]
    added = names.channel_uuids(edit.add_channels)
    return was.model_copy(
        update={
            "op": edit.op or was.op,
            "value": was.value if edit.value is None else edit.value,
            "channels": [*dict.fromkeys([*kept, *added])],
        }
    )


def _level_out(names: Names, level: Threshold, found: Found | None) -> LevelOut:
    held = [names.channels[c] for c in level.channels if c in names.channels]
    out: LevelOut = {
        "level": level.level,
        "op": level.op,
        "value": level.value,
        "condition": condition_text(level, found.metric) if found else "",
        "channels": [c.row.name for c in held],
    }
    if silent := [c.row.name for c in held if not c.usable]:
        out["unreachable"] = silent
    return out


def _problem(problem: Problem) -> ProblemOut:
    return {"field": problem.field, "message": problem.message}


def _ringing(alert: BizAlert, found: Found | None, *, silenced: bool) -> RingingOut:
    metric = found.metric if found else None
    value = figure(alert.value, spoken(metric.unit), metric.digits) if metric else str(alert.value)
    return {
        "object": alert.object_name,
        "level": Level(alert.level),
        "value": value,
        "since": iso(alert.started_at),
        "silenced": silenced,
    }
