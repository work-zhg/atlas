from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime
from uuid import UUID

from atlas_tenancy import TenantScope
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from ..db.session import Sessions
from ..i18n import t
from ..notify.channels import add_fixed
from ..rules import Engine, Level, Rule, RuleDef
from ..rules.versions import Author, Edition, put_live
from .builtin import BUILTIN, default_of

__all__ = ["BuiltinSeeding", "Loud", "free_name"]

logger = logging.getLogger(__name__)

type Loud = Mapping[Level, list[UUID]]


class BuiltinSeeding:
    def __init__(
        self,
        sessions: Sessions,
        *,
        platform: Callable[[], Awaitable[UUID | None]],
        clock: Callable[[], datetime],
    ) -> None:
        self._sessions = sessions
        self._platform = platform
        self._clock = clock

    async def ensure(self, loud: Loud | None = None) -> bool:
        tenant = await self._platform()
        if tenant is None:
            return False
        with TenantScope.enter(tenant):
            try:
                return await self._add(loud or {})
            except IntegrityError:
                logger.info("另一个副本正在补内置规则")
                return False

    async def _add(self, loud: Loud) -> bool:
        async with self._sessions() as s, s.begin():
            ops = await add_fixed(s)
            held = {
                *await s.scalars(select(Rule.builtin_code).where(Rule.builtin_code.is_not(None)))
            }
            names = {*await s.scalars(select(Rule.name))}
            fresh = [(b, default_of(b, ops)) for code, b in BUILTIN.items() if code not in held]
            rules = [
                Rule(
                    name=free_name(d.name, names),
                    engine=Engine.PROMQL.value,
                    builtin_code=b.code,
                    updated_by=t("builtin.author"),
                )
                for b, d in fresh
            ]
            s.add_all(rules)
            await s.flush()
            # 逐个：只有第一次部署、升级加了新规则才有，一共十几条
            for rule, (_, d) in zip(rules, fresh, strict=True):
                own = _louder(d.model_copy(update={"name": rule.name}), loud)
                edition = Edition(own, "", t("change.builtin"), d.digest)
                await put_live(s, rule, edition, Author(rule.updated_by), self._clock())
        return bool(fresh)


def _louder(d: RuleDef, loud: Loud) -> RuleDef:
    return d.model_copy(
        update={
            "conditions": [
                c.model_copy(update={"channels": [*c.channels, *loud.get(c.level, [])]})
                for c in d.conditions
            ]
        }
    )


def free_name(name: str, taken: set[str]) -> str:
    n, found = 1, name
    while found in taken:
        n += 1
        found = f"{name} {n}"
    taken.add(found)
    return found
