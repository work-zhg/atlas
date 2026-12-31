from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from atlas_base import dump_text
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from .definition import RuleDef
from .model import Rule, RuleState, RuleVersion

__all__ = ["Author", "Edition", "put_live", "version_of"]


@dataclass(frozen=True)
class Author:
    name: str
    uid: str = ""


@dataclass(frozen=True)
class Edition:
    definition: RuleDef
    views: str
    summary: str
    default_digest: str | None = None


async def put_live(
    s: AsyncSession, rule: Rule, edition: Edition, who: Author, now: datetime
) -> None:
    last = select(func.max(RuleVersion.version)).where(RuleVersion.rule_uuid == rule.rule_uuid)
    body = edition.definition.model_dump(mode="json")
    rule.live_version = (await s.scalar(last) or 0) + 1
    s.add(
        RuleVersion(
            rule_uuid=rule.rule_uuid,
            version=rule.live_version,
            definition=body,
            views=edition.views,
            summary=edition.summary,
            summary_text=dump_text(edition.summary),
            author=who.name,
            author_uid=who.uid,
            created_at=now,
        )
    )
    rule.draft, rule.name = None, edition.definition.name
    rule.views = rule.live_views = edition.views
    if edition.default_digest is not None:
        rule.default_digest = edition.default_digest
    rule.state, rule.problem = RuleState.ON.value, None


async def version_of(s: AsyncSession, rule_uuid: UUID, version: int) -> RuleVersion | None:
    found: RuleVersion | None = await s.scalar(
        select(RuleVersion).where(
            RuleVersion.rule_uuid == rule_uuid, RuleVersion.version == version
        )
    )
    return found
