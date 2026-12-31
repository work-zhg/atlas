from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from .definition import Engine, RuleDef
from .model import Rule, RuleState, RuleVersion

__all__ = ["LiveRule", "live_rules"]


@dataclass(frozen=True)
class LiveRule:
    rule_uuid: UUID
    tenant_uuid: UUID
    name: str
    builtin_code: str | None
    on: bool
    version: int
    views: str
    definition: RuleDef


async def live_rules(
    s: AsyncSession, rule_uuids: Collection[UUID] | None = None, *, engine: Engine | None = None
) -> dict[UUID, LiveRule]:
    stmt = select(Rule, RuleVersion).join(
        RuleVersion,
        (RuleVersion.rule_uuid == Rule.rule_uuid) & (RuleVersion.version == Rule.live_version),
    )
    if rule_uuids is None:
        stmt = stmt.where(Rule.state == RuleState.ON.value)
    else:
        stmt = stmt.where(Rule.rule_uuid.in_(rule_uuids))
    if engine is not None:
        stmt = stmt.where(Rule.engine == engine.value)
    rows = await s.execute(stmt.order_by(Rule.id))
    return {
        rule.rule_uuid: LiveRule(
            rule.rule_uuid,
            rule.tenant_uuid,
            rule.name,
            rule.builtin_code,
            rule.state == RuleState.ON.value,
            version.version,
            version.views,
            version.read(),
        )
        for rule, version in rows
    }
