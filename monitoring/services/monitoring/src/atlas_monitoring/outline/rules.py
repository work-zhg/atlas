from __future__ import annotations

import re
from collections.abc import Sequence
from datetime import timedelta
from typing import Any, NotRequired
from uuid import UUID

from atlas_base import iso
from pydantic import ValidationError

from ..access import Member
from ..alerts import Alert
from ..alerts.desk import AlertFilter
from ..authoring.builtin import shown_name
from ..authoring.service import Change, RuleView
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..rules import (
    Column,
    Condition,
    Engine,
    Level,
    RuleDef,
    RuleState,
    Window,
    changes,
    condition_text,
    problems,
)
from ..sight import Sight
from ..wiring import Monitoring
from .links import Links
from .names import ChannelNames
from .shapes import (
    ColumnIn,
    ConditionEditIn,
    ConditionIn,
    ConditionSaidOut,
    NotPublished,
    NotSaved,
    NotSwitched,
    RingingOut,
    RuleEdit,
    RuleNew,
    RuleOutlineOut,
    TrialGiven,
    TrialOut,
)
from .trial import Trials, column_out

__all__ = [
    "RuleChangedOut",
    "RuleCreatedOut",
    "RuleOutlines",
    "RulePublishedOut",
    "RuleSwitchedOut",
]

_ID = re.compile(r"[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}", re.IGNORECASE)
_RINGING = 10
_RECENT = timedelta(days=30)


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
    def __init__(self, who: Member, sight: Sight, app: Monitoring, names: ChannelNames) -> None:
        self._who = who
        self._sight = sight
        self._app = app
        self._names = names
        self._links = Links(app.settings)
        self._trials = Trials(who, app, names)

    async def read(self, ref: str) -> RuleOutlineOut:
        return await self._shown(await self._rule(ref))

    async def trial(self, given: TrialGiven) -> TrialOut:
        conditions = self._conditions(given.conditions) or [Condition()]
        d = _made(name="", query=given.query, conditions=conditions)
        return await self._trials.of(given.source, d, whole=False)

    async def create(self, given: RuleNew) -> RuleCreatedOut:
        anytime = given.source is Engine.PROMQL
        d = _made(
            name=given.name,
            query=given.query,
            conditions=self._conditions(given.conditions),
            remind=given.remind,
            window=given.window or (Window.ANYTIME if anytime else Window.DAYTIME),
            tell_recovery=given.tell_recovery,
        )
        d = await self._tried(given.source, d, given.columns)
        try:
            change = Change(d, engine=given.source)
            made = await self._app.rules.save(self._who, self._sight, None, change)
        except Conflict as exc:
            held = await self._named(d.name) if exc.code == "NAME_TAKEN" else None
            if held is None:
                raise
            shown = await self._shown(held)
            same = held.live is None and held.draft == d
            if same and held.rule.updated_by_uid == self._who.uid:
                return {**shown, "saved": True, "already": True}
            return {**shown, "saved": False, "already": False, "reason": "name_taken"}
        return {**await self._shown(await self._get(made)), "saved": True, "already": False}

    async def update(self, ref: str, rev: int, edit: RuleEdit) -> RuleChangedOut:
        view = await self._rule(ref)
        if view.rule.revision != rev:
            return await self._not_saved(view, "draft_changed")
        before, engine = view.draft or view.shown, Engine(view.rule.engine)
        after = self._edited(before, edit)
        if after.query != before.query or edit.columns:
            after = await self._tried(engine, after, edit.columns)
        if after != before:
            uuid = view.rule.rule_uuid
            try:
                change = Change(after, rev, engine=engine)
                await self._app.rules.save(self._who, self._sight, uuid, change)
            except Conflict as exc:
                view = await self._get(uuid)
                if exc.code == "RULE_CHANGED":
                    return await self._not_saved(view, "draft_changed")
                if exc.code == "NAME_TAKEN":
                    return await self._not_saved(view, "name_taken")
                raise
            view = await self._get(uuid)
        return {**await self._shown(view), "saved": True, "changed": changes(before, after)}

    async def _not_saved(self, view: RuleView, why: NotSaved) -> RuleChangedOut:
        return {**await self._shown(view), "saved": False, "reason": why}

    async def publish(self, ref: str, rev: int) -> RulePublishedOut:
        view = await self._rule(ref)
        shown = await self._shown(view)
        if view.rule.revision != rev:
            return {**shown, "published": False, "reason": "draft_changed"}
        if view.draft is None:
            if view.rule.state == RuleState.ON.value:
                return {**shown, "published": True, "already": True}
            return {**shown, "published": False, "reason": "switched_off"}
        if not shown["trial"]["tried"]:
            return {**shown, "published": False, "reason": "cannot_try"}
        if shown["problems"]:
            return {**shown, "published": False, "reason": "has_problems"}
        uuid = view.rule.rule_uuid
        why: NotPublished | None = None
        try:
            change = Change(view.draft, rev, publish=True, engine=Engine(view.rule.engine))
            await self._app.rules.save(self._who, self._sight, uuid, change)
        except Conflict as exc:
            if exc.code != "RULE_CHANGED":
                raise
            why = "draft_changed"
        except Invalid as exc:
            if exc.code != "RULE_INVALID":
                raise
            why = "has_problems"
        latest = await self._shown(await self._get(uuid))
        if why is not None:
            return {**latest, "published": False, "reason": why}
        return {**latest, "published": True, "already": False}

    async def switch(self, ref: str, *, on: bool) -> RuleSwitchedOut:
        view = await self._rule(ref)
        why: NotSwitched | None = None
        if view.rule.live_version is None:
            why = "never_published"
        else:
            try:
                await self._app.rules.switch(self._who, self._sight, view.rule.rule_uuid, on=on)
            except Invalid as exc:
                if exc.code != "RULE_INVALID":
                    raise
                why = "has_problems"
            view = await self._get(view.rule.rule_uuid)
        shown = await self._shown(view)
        if why is not None:
            return {**shown, "switched": False, "reason": why}
        return {**shown, "switched": True}

    async def _get(self, rule_uuid: UUID) -> RuleView:
        sight = await self._app.sights.of(self._who)
        return await self._app.rules.get(sight, rule_uuid)

    async def _named(self, name: str) -> RuleView | None:
        return await self._app.rules.named(self._sight, name)

    async def _rule(self, ref: str) -> RuleView:
        given = _ID.findall(ref)
        try:
            if given:
                return await self._get(UUID(given[-1]))
        except NotFound:
            pass
        view = None if given else await self._named(ref.strip())
        if view is None:
            raise NotFound("RULE_NOT_FOUND", t("outline.noRule", rule=ref))
        return view

    async def _tried(self, engine: Engine, d: RuleDef, columns: Sequence[ColumnIn]) -> RuleDef:
        table = (await self._app.trials.run(self._who, engine, d.query)).table
        d = table.fitted(d)
        given = {c.name: c for c in columns}
        if unknown := sorted(given.keys() - {c.name for c in d.columns}):
            raise Invalid(
                "OUTLINE_UNKNOWN",
                t("outline.noColumn", names=unknown, choices=[c.name for c in d.columns]),
            )
        return d.model_copy(update={"columns": [_named(c, given.get(c.name)) for c in d.columns]})

    def _conditions(self, given: Sequence[ConditionIn]) -> list[Condition]:
        return [
            Condition(
                when=c.when,
                level=c.level,
                channels=self._names.uuids(c.channels),
                hold_minutes=c.hold_minutes,
            )
            for c in given
        ]

    def _edited(self, d: RuleDef, edit: RuleEdit) -> RuleDef:
        new: dict[str, Any] = {
            key: value
            for key in ("name", "query", "remind", "window", "tell_recovery")
            if (value := getattr(edit, key)) is not None
        }
        if edit.conditions is not None:
            same = len(edit.conditions) == len(d.conditions)
            new["conditions"] = [
                self._condition(d, c, d.conditions[i] if same else None)
                for i, c in enumerate(edit.conditions)
            ]
        return _made(**{**{k: getattr(d, k) for k in RuleDef.model_fields}, **new})

    def _condition(self, d: RuleDef, edit: ConditionEditIn, there: Condition | None) -> Condition:
        if edit.channels is None:
            same = (c for c in d.conditions if c.when == edit.when)
            alike = (c for c in d.conditions if c.level is edit.level)
            was = next(same, None) or next(alike, None) or there
            channels = was.channels if was else []
        else:
            channels = self._names.uuids(edit.channels)
        return Condition(
            when=edit.when, level=edit.level, channels=channels, hold_minutes=edit.hold_minutes
        )

    async def _shown(self, view: RuleView) -> RuleOutlineOut:
        rule, d = view.rule, view.draft or view.shown
        engine, now = Engine(rule.engine), self._app.clock()
        ringing, count = await self._app.alerts.page(
            self._sight, AlertFilter(rule_uuid=rule.rule_uuid), offset=0, limit=_RINGING
        )
        trial = await self._trials.tolerant(engine, d, rule.rule_uuid)
        wrong = trial.pop("problems", None) or [
            {"field": p.field, "message": p.message}
            for p in problems(d, engine, self._names.channels)
        ]
        out: RuleOutlineOut = {
            "name": shown_name(rule.builtin_code, d.name),
            "source": engine,
            "builtin": rule.builtin_code is not None,
            "state": RuleState(rule.state),
            "rev": rule.revision,
            "version_no": rule.live_version or 0,
            "query": d.query,
            "columns": [column_out(c) for c in d.columns],
            "conditions": [self._condition_out(d, c) for c in d.conditions],
            "remind": d.remind,
            "window": d.window,
            "tell_recovery": d.tell_recovery,
            "problems": wrong,
            "ringing": [_ringing(a, silenced=a.silenced(now)) for a in ringing],
            "ringing_count": count,
            "rang_in_30_days": await self._app.alerts.began(rule.rule_uuid, now - _RECENT),
            "trial": trial,
            "updated_by": rule.updated_by,
            "link": self._links.rule(rule.rule_uuid),
        }
        if trouble := rule.problem or view.waiting:
            out["trouble"] = trouble
        if view.live is not None and view.draft is not None and view.live != view.draft:
            out["unpublished"] = changes(view.live, view.draft)
        return out

    def _condition_out(self, d: RuleDef, c: Condition) -> ConditionSaidOut:
        out: ConditionSaidOut = {
            "when": c.when,
            "text": condition_text(d, c),
            "level": c.level,
            "hold_minutes": c.hold_minutes,
            "channels": self._names.names(c.channels),
        }
        usable = self._names.usable
        if silent := [u for u in c.channels if usable.get(u) is False]:
            out["unreachable"] = self._names.names(silent)
        return out


def _named(column: Column, given: ColumnIn | None) -> Column:
    if given is None:
        return column
    new = {k: v for k in ("title", "unit") if (v := getattr(given, k)) is not None}
    return column.model_copy(update=new)


def _made(**given: Any) -> RuleDef:
    try:
        return RuleDef.model_validate(
            {
                k: [x.model_dump() for x in v] if k in ("columns", "conditions") else v
                for k, v in given.items()
            }
        )
    except ValidationError as exc:
        raise Invalid("OUTLINE_UNCLEAR", t("outline.tooMuch")) from exc


def _ringing(alert: Alert, *, silenced: bool) -> RingingOut:
    return {
        "object": alert.object_name,
        "level": Level(alert.level),
        "value": alert.said[0],
        "since": iso(alert.started_at),
        "silenced": silenced,
    }
