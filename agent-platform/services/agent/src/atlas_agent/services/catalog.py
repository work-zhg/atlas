from __future__ import annotations

import logging
import time
from collections import Counter
from datetime import UTC, date, datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_engine.contracts.mcp_naming import parse_tool_id, tool_id
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from ..db.models import Agent, AgentVersion, Thread
from ..errors import CapabilityUnavailable, DependencyUnavailable, NotFound
from ..i18n import t
from ..providers.mcp import GatewayCatalog, make_mcp_catalog, platform_catalog, review_status
from ..providers.mcp.catalog import McpToolDef, ServerSnapshot
from ..providers.mcp.config import McpServerConfig
from ..repositories.skill_usage import SkillUsageRepository
from ..schemas.catalog import (
    McpReferenceOut,
    McpServerDetailOut,
    McpServerListOut,
    McpServerState,
    McpServerSummary,
    McpToolChange,
    McpToolOut,
    SkillListItem,
    SkillListOut,
    SkillReference,
    SkillReferencesOut,
    SkillUsageItem,
    SkillUsageOut,
)
from ..skills import SkillServiceUnavailable, skill_directory

if TYPE_CHECKING:
    from atlas_redis import RedisClient

    from ..settings import Settings

__all__ = ["CatalogService"]

logger = logging.getLogger(__name__)

_CHANGED_WINDOW_S = 7 * 24 * 3600


def _today() -> date:
    return datetime.now(UTC).date()


def _ts(value: float | None) -> datetime | None:
    return datetime.fromtimestamp(value, UTC) if value else None


class CatalogService:
    def __init__(
        self, session: AsyncSession, settings: Settings, redis: RedisClient | None
    ) -> None:
        self._session = session
        self._settings = settings
        self._redis = redis

    async def list_skills(self) -> SkillListOut:
        directory = skill_directory(self._settings)
        try:
            catalog = await directory.catalog()
        except SkillServiceUnavailable as exc:
            raise DependencyUnavailable(t("skill.catalogDown", exc=exc)) from exc
        refs = Counter(r.skill for r in await self._skill_refs())
        loads: Counter[str] = Counter()
        for row in await SkillUsageRepository(self._session).summary(days=7, today=_today()):
            loads[row["slug"]] += row["loads"]
        brought = await self._brought([item.slug for item in catalog])
        return SkillListOut(
            directory_configured=directory.configured,
            data=[
                SkillListItem(
                    slug=item.slug,
                    source=item.source,
                    latest=item.latest,
                    description=item.description,
                    has_scripts=item.has_scripts,
                    versions=item.versions,
                    references=refs.get(item.slug, 0),
                    loads_7d=loads.get(item.slug, 0),
                    tools=len(brought.get(item.slug, ())),
                    tool_tokens=sum(brought.get(item.slug, ())),
                )
                for item in catalog
            ],
        )

    async def _brought(self, slugs: list[str]) -> dict[str, list[int]]:
        services = {
            slug: service
            for slug, service in self._settings.skill_platform_services.items()
            if slug in slugs
        }
        if not services or not self._settings.mcp_gateway_url:
            return {}
        try:
            catalog = await platform_catalog(self._settings, self._redis, services.values())
        except CapabilityUnavailable:
            logger.warning("取不到技能自带的工具，列表里先不显示个数", exc_info=True)
            return {}
        installed = {server.name for server in catalog.servers()}
        return {
            slug: [tool.tokens for tool in catalog.snapshot(service).tools if tool.usable]
            for slug, service in services.items()
            if service in installed
        }

    async def skill_references(self, slug: str) -> SkillReferencesOut:
        return SkillReferencesOut(data=[r.out for r in await self._skill_refs() if r.skill == slug])

    async def skill_usage(self, days: int) -> SkillUsageOut:
        rows = await SkillUsageRepository(self._session).summary(days=days, today=_today())
        return SkillUsageOut(days=days, data=[SkillUsageItem(**r) for r in rows])

    async def list_mcp_servers(self) -> McpServerListOut:
        configs, catalog = await self._mcp_configs()
        reviews = self._reviews(catalog)
        refs = Counter(server for server, _ in await self._mcp_refs())
        out = []
        for config in configs:
            snap = catalog.cached(config.name) if config.enabled else None
            out.append(self._summary(config, snap, reviews, refs.get(config.name, 0)))
        return McpServerListOut(registry="gateway", data=out)

    async def mcp_server(self, name: str) -> McpServerDetailOut:
        configs, catalog = await self._mcp_configs()
        config = next((c for c in configs if c.name == name), None)
        if config is None:
            raise NotFound(t("mcp.noServer", name=name), server=name)
        reviews = self._reviews(catalog)
        snap = catalog.cached(name) if config.enabled else None
        refs = [r for r in await self._mcp_refs() if r[0] == name]
        detail = McpServerDetailOut(
            **self._summary(config, snap, reviews, len(refs)).model_dump(),
            referenced_by=[ref for _, ref in refs],
        )
        if snap is not None:
            previous = {t.name: t for t in snap.previous}
            detail.tools = [self._tool(config, t, previous, reviews) for t in snap.tools]
            current = {t.name for t in snap.tools}
            detail.removed_tools = sorted(
                {n for n in previous if n not in current} | set(snap.removed)
            )
        return detail

    async def _mcp_configs(self) -> tuple[list[McpServerConfig], GatewayCatalog]:
        try:
            catalog = await make_mcp_catalog(self._settings, self._redis)
        except CapabilityUnavailable as exc:
            raise DependencyUnavailable(t("mcp.gatewayDown", reason=exc)) from exc
        return catalog.all_servers(), catalog

    @staticmethod
    def _reviews(catalog: GatewayCatalog) -> Any:
        return catalog.reviews()

    def _summary(
        self,
        config: McpServerConfig,
        snap: ServerSnapshot | None,
        reviews: Any,
        references: int,
    ) -> McpServerSummary:
        statuses = [review_status(config, t, reviews) for t in snap.tools] if snap else []
        status: McpServerState = "ok"
        error: str | None = None
        if not config.enabled:
            status = "disabled"
        elif snap is None:
            status, error = "error", t("mcp.noToolsYet")
        elif snap.error:
            status, error = "stale", snap.error
        elif snap.changed_at and time.time() - snap.changed_at < _CHANGED_WINDOW_S:
            status = "changed"
        return McpServerSummary(
            name=config.name,
            url=config.url,
            transport="streamable_http",
            credential_scope="subject",
            headers={},
            call_timeout_s=config.call_timeout_s,
            enabled=config.enabled,
            review_required=config.review_required,
            status=status,
            error=error,
            tools_count=len(snap.tools) if snap else 0,
            invalid_tools=statuses.count("invalid"),
            pending_review=statuses.count("pending_review"),
            content_hash=snap.content_hash if snap else None,
            fetched_at=_ts(snap.fetched_at) if snap else None,
            changed_at=_ts(snap.changed_at) if snap else None,
            references=references,
        )

    @staticmethod
    def _tool(
        config: McpServerConfig,
        tool: McpToolDef,
        previous: dict[str, McpToolDef],
        reviews: Any,
    ) -> McpToolOut:
        change: McpToolChange | None = None
        before = previous.get(tool.name)
        if previous and before is None:
            change = "added"
        elif before is not None and before.digest != tool.digest:
            change = "description" if before.description != tool.description else "schema"
        return McpToolOut(
            name=tool.name,
            id=tool_id(config.name, tool.name),
            model_name=tool.model_name,
            description=tool.description,
            digest=tool.digest,
            issues=list(tool.issues),
            review_status=review_status(config, tool, reviews),
            change=change,
            previous_description=before.description if change == "description" and before else None,
        )

    async def _current_specs(self) -> list[tuple[Agent, AgentVersion]]:
        cv = aliased(AgentVersion)
        rows = await self._session.execute(
            select(Agent, cv)
            .join(cv, cv.agent_version_uuid == Agent.current_version_uuid)
            .where(Agent.status != "archived")
            .order_by(Agent.slug)
        )
        return [(a, v) for a, v in rows.all()]

    async def _active_threads(self) -> dict[UUID, int]:
        rows = await self._session.execute(
            select(Thread.agent_uuid, func.count())
            .where(Thread.status == "active", Thread.parent_thread_uuid.is_(None))
            .group_by(Thread.agent_uuid)
        )
        return {agent_id: int(n) for agent_id, n in rows.all()}

    async def _skill_refs(self) -> list[_SkillRef]:
        threads = await self._active_threads()
        out: list[_SkillRef] = []
        for agent, version in await self._current_specs():
            spec = version.spec or {}
            owners = [(None, spec)] + [
                (sub.get("name"), sub)
                for sub in spec.get("subagents") or []
                if isinstance(sub, dict)
            ]
            for sub_name, part in owners:
                for ref in part.get("skills") or []:
                    if not isinstance(ref, dict) or not ref.get("slug"):
                        continue
                    out.append(
                        _SkillRef(
                            skill=ref["slug"],
                            out=SkillReference(
                                agent_id=agent.agent_uuid,
                                agent_slug=agent.slug,
                                agent_name=agent.name,
                                agent_version=version.version,
                                subagent=sub_name,
                                skill_version=int(ref.get("version") or 0),
                                active_threads=threads.get(agent.agent_uuid, 0),
                            ),
                        )
                    )
        return out

    async def _mcp_refs(self) -> list[tuple[str, McpReferenceOut]]:
        out: list[tuple[str, McpReferenceOut]] = []
        for agent, version in await self._current_specs():
            spec = version.spec or {}
            owners = [(None, spec)] + [
                (sub.get("name"), sub)
                for sub in spec.get("subagents") or []
                if isinstance(sub, dict)
            ]
            for sub_name, part in owners:
                tools_by_server: dict[str, list[str]] = {}
                for name in part.get("tool_names") or []:
                    if parsed := parse_tool_id(str(name)):
                        tools_by_server.setdefault(parsed[0], []).append(parsed[1])
                for server, tools in tools_by_server.items():
                    out.append(
                        (
                            server,
                            McpReferenceOut(
                                agent_id=agent.agent_uuid,
                                agent_slug=agent.slug,
                                agent_name=agent.name,
                                agent_version=version.version,
                                subagent=sub_name,
                                tools=sorted(tools),
                            ),
                        )
                    )
        return out


class _SkillRef:
    __slots__ = ("out", "skill")

    def __init__(self, skill: str, out: SkillReference) -> None:
        self.skill = skill
        self.out = out
