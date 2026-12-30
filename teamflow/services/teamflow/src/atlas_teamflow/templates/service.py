from __future__ import annotations

from collections.abc import Collection
from typing import Any
from uuid import UUID

from atlas_tenancy import TenantScope
from sqlalchemy.ext.asyncio import AsyncSession

from ..audit import record
from ..errors import Conflict, Invalid, NotFound
from ..i18n import t
from ..market.service import MarketService
from ..structure import FlowStructure, Issue
from .models import FlowTemplate, TemplateDraft, TemplateOrigin, TemplateVersion
from .repository import TemplateRepository

__all__ = ["TemplateService"]


class TemplateService:
    def __init__(self, session: AsyncSession, market: MarketService) -> None:
        self.session = session
        self.repo = TemplateRepository(session)
        self.market = market

    async def get(self, template_uuid: UUID) -> FlowTemplate:
        template = await self.repo.get(template_uuid)
        if template is None:
            raise NotFound("TEMPLATE_NOT_FOUND", t("template.missing"))
        return template

    async def get_many(self, template_uuids: Collection[UUID]) -> dict[UUID, FlowTemplate]:
        return await self.repo.get_many(template_uuids)

    async def of_team(
        self, team_uuid: UUID, *, include_archived: bool = False
    ) -> list[FlowTemplate]:
        return await self.repo.of_team(team_uuid, include_archived=include_archived)

    async def named(self, name: str) -> FlowTemplate | None:
        return await self.repo.named(name.strip())

    async def find(
        self, only: Collection[UUID] | None, words: Collection[str], *, limit: int
    ) -> list[FlowTemplate]:
        return await self.repo.find(only, words, limit=limit)

    async def from_thread(self, team_uuid: UUID, thread: str) -> list[FlowTemplate]:
        return await self.repo.from_thread(team_uuid, thread)

    async def _free_name(self, name: str) -> str:
        base, n, candidate = name[:58], 1, name
        while await self.repo.by_name(candidate):
            n += 1
            candidate = f"{base}（{n}）"
        return candidate

    async def _check_name(self, name: str, exclude: UUID | None = None) -> str:
        name = (name or "").strip()
        if not name or len(name) > 64:
            raise Invalid("VALIDATION_FAILED", t("template.badName"))
        if await self.repo.by_name(name, exclude=exclude):
            raise Conflict("NAME_CONFLICT", t("template.nameTaken"))
        return name

    async def create_blank(
        self,
        team_uuid: UUID,
        name: str,
        *,
        actor: UUID,
        description: str | None = None,
        structure: dict[str, Any] | None = None,
        source_thread: str | None = None,
    ) -> FlowTemplate:
        template = FlowTemplate(
            team_uuid=team_uuid,
            name=await self._check_name(name),
            description=(description or "").strip() or None,
            created_by=actor,
            updated_by=actor,
            source_thread=source_thread,
        )
        self.repo.add(template)
        await self.session.flush()
        self.repo.add(
            TemplateDraft(
                template_uuid=template.uuid,
                structure=structure or FlowStructure.blank().raw,
                editor=actor,
            )
        )
        record(
            self.session, actor, "template.create", "flow_template", template.uuid, template.name
        )
        await self.session.flush()
        return template

    async def copy_from_market(
        self,
        team_uuid: UUID,
        market_uuid: UUID,
        *,
        actor: UUID,
        name: str | None = None,
        source_thread: str | None = None,
    ) -> FlowTemplate:
        pkg = await self.market.export(market_uuid)
        template = FlowTemplate(
            team_uuid=team_uuid,
            name=await (self._check_name(name) if name else self._free_name(pkg.name)),
            description=pkg.description or None,
            origin=TemplateOrigin(pkg.template_uuid, pkg.version),
            created_by=actor,
            updated_by=actor,
            source_thread=source_thread,
        )
        self.repo.add(template)
        await self.session.flush()
        self.repo.add(
            TemplateDraft(template_uuid=template.uuid, structure=pkg.structure, editor=actor)
        )
        await self.market.record_copy(
            pkg, tenant=TenantScope.require(), team=team_uuid, actor=actor
        )
        record(
            self.session,
            actor,
            "template.copy",
            "flow_template",
            template.uuid,
            template.name,
            market=pkg.template_uuid,
            version=pkg.version,
        )
        await self.session.flush()
        return template

    async def update(
        self, template_uuid: UUID, meta: dict[str, Any], *, actor: UUID
    ) -> FlowTemplate:
        template = await self.get(template_uuid)
        if "name" in meta and meta["name"] != template.name:
            template.name = await self._check_name(meta["name"], exclude=template.uuid)
        if "description" in meta:
            template.description = (meta["description"] or "").strip() or None
        if "icon" in meta:
            template.icon = meta["icon"] or None
        if "archived" in meta:
            template.status = "archived" if meta["archived"] else "active"
        template.version += 1
        template.updated_by = actor
        record(
            self.session, actor, "template.update", "flow_template", template.uuid, template.name
        )
        await self.session.flush()
        return template

    async def drafts(self, template_uuids: Collection[UUID]) -> dict[UUID, TemplateDraft]:
        return await self.repo.drafts(template_uuids)

    async def draft(self, template_uuid: UUID) -> TemplateDraft:
        d = (await self.drafts([template_uuid])).get(template_uuid)
        if d is None:
            raise NotFound("DRAFT_NOT_FOUND", t("template.noDraft"))
        return d

    async def locked_draft(self, template_uuid: UUID) -> TemplateDraft:
        d = await self.repo.locked_draft(template_uuid)
        if d is None:
            raise NotFound("DRAFT_NOT_FOUND", t("template.noDraft"))
        return d

    async def save_draft(
        self, template_uuid: UUID, raw: dict[str, Any], *, rev: int, actor: UUID
    ) -> TemplateDraft:
        await self.get(template_uuid)
        d = await self.locked_draft(template_uuid)
        if rev != d.rev:
            raise Conflict("DRAFT_CONFLICT", t("template.draftChanged"))
        s = FlowStructure.normalized(raw).raw
        ids = FlowStructure(s).node_ids()
        if len(ids) != len(set(ids)):
            raise Invalid("STRUCTURE_INVALID", t("structure.duplicateId"))
        d.structure = s
        d.rev += 1
        d.editor = actor
        await self.session.flush()
        return d

    async def validate(self, template_uuid: UUID) -> tuple[list[Issue], list[Issue]]:
        return FlowStructure((await self.draft(template_uuid)).structure).validate()

    async def publish(
        self, template_uuid: UUID, note: str | None, *, actor: UUID, rev: int | None = None
    ) -> TemplateVersion:
        d = await self.locked_draft(template_uuid)
        if rev is not None and rev != d.rev:
            raise Conflict("DRAFT_CONFLICT", t("template.draftChanged"))
        errors, _ = FlowStructure(d.structure).validate()
        if errors:
            raise Invalid("TEMPLATE_INVALID", t("template.hasErrors"), errors=errors)
        template = await self.repo.locked(template_uuid)
        if template is None:
            raise NotFound("TEMPLATE_NOT_FOUND", t("template.missing"))
        template.latest_version_no += 1
        v = TemplateVersion(
            template_uuid=template.uuid,
            version_no=template.latest_version_no,
            structure=d.structure,
            note=(note or "").strip()[:500] or None,
            published_by=actor,
        )
        self.repo.add(v)
        d.base_version_no = template.latest_version_no
        record(
            self.session,
            actor,
            "template.publish",
            "flow_template",
            template.uuid,
            template.name,
            version=v.version_no,
        )
        await self.session.flush()
        return v

    async def latest_published_many(
        self, template_uuids: Collection[UUID]
    ) -> dict[UUID, TemplateVersion]:
        return await self.repo.latest_published(template_uuids)

    async def latest_published(self, template_uuid: UUID) -> TemplateVersion | None:
        return (await self.latest_published_many([template_uuid])).get(template_uuid)

    async def versions_by_uuid(
        self, version_uuids: Collection[UUID]
    ) -> dict[UUID, TemplateVersion]:
        return await self.repo.versions_by_uuid(version_uuids)

    async def version(self, version_uuid: UUID) -> TemplateVersion:
        v = (await self.versions_by_uuid([version_uuid])).get(version_uuid)
        if v is None:
            raise NotFound("TEMPLATE_VERSION_NOT_FOUND", t("template.versionMissing"))
        return v

    async def versions(self, template_uuid: UUID) -> list[TemplateVersion]:
        return await self.repo.versions(template_uuid)
