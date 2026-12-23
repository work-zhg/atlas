"""MarketService：流程市场的唯一入口（c4-model/teamflow/code-market.html）。

    浏览      按分类列上架的、看详情（谁都能看）
    维护      新建、存草稿、发布、上下架、拷贝统计（运营管理员：系统租户 + 流程市场读写，入口判）
    给团队    导出某一版的结构、记一笔拷贝（流程模板领域 copy_from_market 调）

★ 不属于任何租户：表不按租户过滤；拷贝记录带租户和团队，只用来统计。
★ 拷贝而不是引用：市场之后发新版本、下架都不影响已经拷走的。
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import Conflict, Invalid, NotFound
from ..structure import FlowStructure
from .models import Category, MarketCopy, MarketTemplate, MarketVersion
from .repository import MarketRepository

__all__ = ["MarketPackage", "MarketService"]


@dataclass(frozen=True)
class MarketPackage:
    template_uuid: UUID
    version: int
    name: str
    description: str
    structure: dict[str, Any]


class MarketService:
    def __init__(self, session: AsyncSession) -> None:
        self.repo = MarketRepository(session)

    async def get(self, template_uuid: UUID) -> MarketTemplate:
        t = await self.repo.get(template_uuid)
        if t is None:
            raise NotFound("MARKET_TEMPLATE_NOT_FOUND", "市场模板不存在")
        return t

    # ───────────────────────────── 浏览

    async def listing(
        self, category: str | None = None, *, maintainer: bool = False
    ) -> list[MarketTemplate]:
        """普通人只看上架的；运营管理员看全部（含草稿、下架）。

        ★ 不分页：市场模板由平台运营人员逐个维护，几十个；页面按分类一屏看完。
        """
        return await self.repo.listed(category, everything=maintainer)

    async def latest(self, t: MarketTemplate) -> MarketVersion | None:
        if t.latest_version == 0:
            return None
        return await self.repo.version(t.uuid, t.latest_version)

    async def detail(
        self, template_uuid: UUID, *, maintainer: bool = False
    ) -> tuple[MarketTemplate, MarketVersion | None]:
        t = await self.get(template_uuid)
        if t.status != "listed" and not maintainer:
            raise NotFound("MARKET_TEMPLATE_NOT_FOUND", "市场模板不存在")
        return t, await self.latest(t)

    # ───────────────────────────── 维护

    async def create(self, name: str, category: str, *, actor: UUID) -> MarketTemplate:
        name = (name or "").strip()
        if not name or len(name) > 64:
            raise Invalid("VALIDATION_FAILED", "名称必填，最多 64 个字")
        if await self.repo.by_name(name):
            raise Conflict("NAME_CONFLICT", "市场里已经有同名的模板")
        t = MarketTemplate(
            name=name,
            category=Category.parse(category),
            description="",
            draft=FlowStructure.blank().raw,
            created_by=actor,
            updated_by=actor,
        )
        self.repo.add(t)
        await self.repo.flush()
        return t

    async def save_draft(
        self,
        template_uuid: UUID,
        draft: dict[str, Any] | None,
        meta: dict[str, Any],
        *,
        actor: UUID,
    ) -> MarketTemplate:
        t = await self.get(template_uuid)
        if draft is not None:
            t.draft = FlowStructure.normalized(draft).raw
        for key in ("description", "who", "icon", "color"):
            if key in meta:
                setattr(t, key, meta[key] if key == "description" else (meta[key] or None))
        if "category" in meta:
            t.category = Category.parse(meta["category"])
        if "name" in meta and meta["name"] != t.name:
            name = (meta["name"] or "").strip()
            if not name or len(name) > 64:
                raise Invalid("VALIDATION_FAILED", "名称必填，最多 64 个字")
            if await self.repo.by_name(name, exclude=t.uuid):
                raise Conflict("NAME_CONFLICT", "市场里已经有同名的模板")
            t.name = name
        t.version += 1
        t.updated_by = actor
        await self.repo.flush()
        return t

    async def publish(self, template_uuid: UUID, note: str | None, *, actor: UUID) -> MarketVersion:
        """发布前用流程结构校验，有错误不能发布；第一次发布即上架。"""
        t = await self.get(template_uuid)
        errors, _ = FlowStructure(t.draft).validate()
        if errors:
            raise Invalid("TEMPLATE_INVALID", "模板还有错误，不能发布", errors=errors)
        t.latest_version += 1
        v = MarketVersion(
            market_template_uuid=t.uuid,
            version=t.latest_version,
            structure=t.draft,
            note=(note or "").strip()[:500] or None,
            published_by=actor,
        )
        self.repo.add(v)
        if t.status == "draft":
            t.status = "listed"
        t.updated_by = actor
        await self.repo.flush()
        return v

    async def set_listed(self, template_uuid: UUID, on: bool, *, actor: UUID) -> MarketTemplate:
        t = await self.get(template_uuid)
        if t.latest_version == 0:
            raise Conflict("NOT_PUBLISHED", "还没发布过，不能上下架")
        t.status = "listed" if on else "unlisted"
        t.updated_by = actor
        await self.repo.flush()
        return t

    async def stats(self, template_uuids: Collection[UUID]) -> dict[UUID, tuple[int, int]]:
        """{市场模板: （拷贝次数，租户数）}；没人拷过的是 (0, 0)。"""
        return await self.repo.count_copies(template_uuids)

    # ───────────────────────────── 给团队拷贝

    async def export(self, template_uuid: UUID) -> MarketPackage:
        """只能拷上架模板的最新发布版。"""
        t = await self.get(template_uuid)
        if t.status != "listed":
            raise Conflict("MARKET_TEMPLATE_UNLISTED", "这个模板已经下架，不能再拷贝")
        v = await self.latest(t)
        assert v is not None
        return MarketPackage(t.uuid, v.version, t.name, t.description, v.structure)

    async def record_copy(
        self, pkg: MarketPackage, *, tenant: UUID, team: UUID, actor: UUID
    ) -> None:
        self.repo.add_copy(
            MarketCopy(
                market_template_uuid=pkg.template_uuid,
                version=pkg.version,
                tenant_uuid=tenant,
                team_uuid=team,
                copied_by=actor,
            )
        )
