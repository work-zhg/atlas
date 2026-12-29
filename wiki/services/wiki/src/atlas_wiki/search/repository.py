from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import PurePosixPath
from typing import Any
from uuid import UUID

from atlas_base import utcnow
from atlas_tenancy import TenantScope
from sqlalchemy import Boolean, case, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import ProjectStatus
from ..content import FileKind, kind_of
from ..projects import Project, visible_to
from ..repo import TreeEntry
from .model import Document, Hit, ProjectFigures, ProjectIndex, SearchQuery
from .snippet import Snippet
from .tokenizer import Tokenizer

__all__ = ["DocumentRepository", "Extracted", "IndexRepository"]

_BEFORE = 300
_WINDOW = 900


@dataclass(frozen=True)
class Extracted:
    entry: TreeEntry
    body: str
    name_words: str
    body_words: str
    whole: bool

    @classmethod
    def of(cls, entry: TreeEntry, body: str, whole: bool) -> Extracted:
        name = Tokenizer.document(PurePosixPath(entry.path).name)
        return cls(entry, body, name, f"{name} {Tokenizer.document(body)}", whole)


def _matches(terms: Any, words: str) -> Any:
    return terms.op("@@", return_type=Boolean)(func.plainto_tsquery("simple", words))


class DocumentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def find(self, query: SearchQuery, *, offset: int, limit: int) -> tuple[list[Hit], int]:
        words = " ".join(query.words)
        where = [
            _matches(Document.body_terms, words),
            Project.status != ProjectStatus.CREATING,
            visible_to(query.visible),
            Project.archived_at.is_(None)
            if query.project is None
            else Document.project_uuid == query.project,
        ]
        source = select(Document.id).join(Project, Project.project_uuid == Document.project_uuid)
        total = await self.session.scalar(
            select(func.count()).select_from(source.where(*where).subquery())
        )
        in_name = _matches(Document.name_terms, words)
        at = func.strpos(func.lower(Document.body), query.longest)
        rows = await self.session.execute(
            select(
                Document.project_uuid,
                Project.name,
                Document.path,
                Document.kind,
                func.substr(Document.body, func.greatest(at - _BEFORE, 1), _WINDOW).label("near"),
                in_name.label("in_name"),
            )
            .join(Project, Project.project_uuid == Document.project_uuid)
            .where(*where)
            .order_by(
                in_name.desc(),
                func.ts_rank(Document.body_terms, func.plainto_tsquery("simple", words)).desc(),
                Document.path,
                Document.id,
            )
            .offset(offset)
            .limit(limit)
        )
        hits = [
            Hit(
                r.project_uuid,
                r.name,
                r.path,
                FileKind(r.kind),
                Snippet.around(FileKind(r.kind), r.near, query.longest),
                bool(r.in_name),
            )
            for r in rows
        ]
        return hits, int(total or 0)

    async def blobs(self, project: UUID) -> dict[str, str]:
        rows = await self.session.execute(
            select(Document.path, Document.blob_id).where(Document.project_uuid == project)
        )
        return {r.path: r.blob_id for r in rows}

    async def without(self, project: UUID, words: Collection[str]) -> dict[str, str]:
        body = func.lower(Document.body)
        rows = await self.session.execute(
            select(Document.path, Document.blob_id).where(
                Document.project_uuid == project,
                Document.kind == FileKind.MARKDOWN,
                Document.whole.is_(True),
                *(func.strpos(body, word.lower()) == 0 for word in words),
            )
        )
        return {r.path: r.blob_id for r in rows}

    async def upsert(self, project: UUID, files: Sequence[Extracted]) -> None:
        if not files:
            return
        now = utcnow()
        rows = [
            {
                "tenant_uuid": TenantScope.require(),
                "project_uuid": project,
                "path": f.entry.path,
                "blob_id": f.entry.blob_id,
                "kind": kind_of(f.entry.path),
                "size": f.entry.size,
                "body": f.body,
                "whole": f.whole,
                "name_terms": func.to_tsvector("simple", f.name_words),
                "body_terms": func.to_tsvector("simple", f.body_words),
                "updated_at": now,
            }
            for f in files
        ]
        new = insert(Document).values(rows)
        kept = (
            "blob_id",
            "kind",
            "size",
            "body",
            "whole",
            "name_terms",
            "body_terms",
            "updated_at",
        )
        await self.session.execute(
            new.on_conflict_do_update(
                index_elements=[Document.project_uuid, Document.path],
                set_={name: new.excluded[name] for name in kept},
            )
        )

    async def drop(self, project: UUID, paths: Collection[str]) -> None:
        if paths:
            await self.session.execute(
                delete(Document).where(
                    Document.project_uuid == project, Document.path.in_(list(paths))
                )
            )

    async def forget(self, project: UUID) -> None:
        await self.session.execute(delete(Document).where(Document.project_uuid == project))
        await self.session.execute(delete(ProjectIndex).where(ProjectIndex.project_uuid == project))


class IndexRepository:
    def __init__(self, session: AsyncSession) -> None:
        self.session = session

    async def get(self, project: UUID) -> ProjectIndex | None:
        return await self.session.scalar(
            select(ProjectIndex).where(ProjectIndex.project_uuid == project)
        )

    async def wanted(self, projects: Collection[UUID]) -> dict[UUID, str | None]:
        rows = await self.session.execute(
            select(ProjectIndex.project_uuid, ProjectIndex.wanted_commit).where(
                ProjectIndex.project_uuid.in_(list(projects))
            )
        )
        return {r.project_uuid: r.wanted_commit for r in rows}

    async def want(self, project: UUID, commit: str) -> None:
        await self.want_many({project: commit})

    async def want_many(self, commits: Mapping[UUID, str]) -> None:
        if not commits:
            return
        now = utcnow()
        new = insert(ProjectIndex).values(
            [
                {
                    "tenant_uuid": TenantScope.require(),
                    "project_uuid": project,
                    "wanted_commit": commit,
                    "moved_at": now,
                    "updated_at": now,
                }
                for project, commit in commits.items()
            ]
        )
        await self.session.execute(
            new.on_conflict_do_update(
                index_elements=[ProjectIndex.project_uuid],
                set_={
                    "wanted_commit": new.excluded.wanted_commit,
                    "moved_at": case(
                        (
                            ProjectIndex.wanted_commit == new.excluded.wanted_commit,
                            ProjectIndex.moved_at,
                        ),
                        else_=new.excluded.moved_at,
                    ),
                    "updated_at": new.excluded.updated_at,
                },
            )
        )

    async def facts(self, projects: Collection[UUID]) -> dict[UUID, ProjectFigures]:
        ids = list(projects)
        files = await self.session.execute(
            select(Document.project_uuid, func.count().label("files"))
            .where(Document.project_uuid.in_(ids))
            .group_by(Document.project_uuid)
        )
        counts = {r.project_uuid: int(r.files) for r in files}
        rows = await self.session.execute(
            select(ProjectIndex.project_uuid, ProjectIndex.moved_at).where(
                ProjectIndex.project_uuid.in_(ids)
            )
        )
        return {
            r.project_uuid: ProjectFigures(counts.get(r.project_uuid, 0), r.moved_at) for r in rows
        }

    async def behind(self, limit: int) -> list[tuple[UUID, UUID]]:
        rows = await self.session.execute(
            select(ProjectIndex.project_uuid, ProjectIndex.tenant_uuid)
            .where(
                ProjectIndex.wanted_commit.is_distinct_from(ProjectIndex.indexed_commit),
                or_(ProjectIndex.lease_until.is_(None), ProjectIndex.lease_until < utcnow()),
            )
            .order_by(ProjectIndex.updated_at)
            .limit(limit)
        )
        return [(r.project_uuid, r.tenant_uuid) for r in rows]

    async def lease(self, project: UUID, until: datetime) -> ProjectIndex | None:
        row = await self.session.scalar(
            select(ProjectIndex)
            .where(
                ProjectIndex.project_uuid == project,
                or_(ProjectIndex.lease_until.is_(None), ProjectIndex.lease_until < utcnow()),
            )
            .with_for_update(skip_locked=True)
        )
        if row is None or not row.behind():
            return None
        row.lease_until = until
        return row

    async def renew(self, project: UUID, span: timedelta) -> None:
        await self.session.execute(
            update(ProjectIndex)
            .where(ProjectIndex.project_uuid == project)
            .values(lease_until=utcnow() + span)
        )

    async def done(self, project: UUID, commit: str) -> None:
        await self.session.execute(
            update(ProjectIndex)
            .where(ProjectIndex.project_uuid == project)
            .values(indexed_commit=commit, lease_until=None, error=None)
        )

    async def failed(self, project: UUID, reason: str, until: datetime) -> None:
        await self.session.execute(
            update(ProjectIndex)
            .where(ProjectIndex.project_uuid == project)
            .values(error=reason, lease_until=until)
        )
