from __future__ import annotations

from ..audit import AuditLog
from ..db.models import SkillVersion
from ..store.store import SkillStore
from .repository import SkillRepository

__all__ = ["PublishPipeline"]


class PublishPipeline:
    def __init__(self, repo: SkillRepository, store: SkillStore) -> None:
        self._repo = repo
        self._store = store

    async def publish(self, row: SkillVersion, *, actor: str) -> str:
        await self._repo.lock_skill(row.slug)
        version = await self._repo.max_version(row.skill) + 1
        draft = row.storage_key
        dst = await self._store.publish(draft, row.slug, version, row.file_count)
        row.publish_as(version, dst, actor=actor)
        AuditLog.record(
            self._repo.session,
            actor=actor,
            action="skill.publish",
            target_kind="skill",
            target_id=row.slug,
            version=version,
            content_hash=row.content_hash,
        )
        await self._repo.session.flush()
        return draft
