from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING

from atlas_engine.contracts.mcp_naming import tool_id

from ..capability.candidates import Candidates, SkillCandidate, ToolCandidate
from ..providers.mcp.gateway import make_mcp_catalog, platform_catalog
from ..skills import skill_directory
from .material import Overlay

if TYPE_CHECKING:
    from atlas_redis import RedisClient

    from ..settings import Settings

__all__ = ["CompanyCandidates"]


class CompanyCandidates:
    def __init__(self, settings: Settings, redis: RedisClient | None) -> None:
        self._settings = settings
        self._redis = redis

    async def overlay(self) -> Overlay:
        skills, (tools, purposes) = await asyncio.gather(self._skills(), self._tools())
        return Overlay(Candidates(skills=skills, tools=tools, purposes=purposes))

    async def _skills(self) -> tuple[SkillCandidate, ...]:
        directory = skill_directory(self._settings)
        if not directory.configured:
            return ()
        catalog, titles = await asyncio.gather(directory.catalog(), self._platform_titles())
        by_skill = self._settings.skill_platform_services
        return tuple(
            SkillCandidate(
                item.slug,
                item.latest,
                item.description or "",
                title=titles.get(by_skill.get(item.slug, ""), ""),
            )
            for item in catalog
            if item.latest is not None
            and (item.slug not in by_skill or by_skill[item.slug] in titles)
        )

    async def _platform_titles(self) -> dict[str, str]:
        names = set(self._settings.skill_platform_services.values())
        if not names or not self._settings.mcp_gateway_url:
            return {}
        catalog = await platform_catalog(self._settings, self._redis, names)
        return {config.name: catalog.title(config.name) for config in catalog.servers()}

    async def _tools(self) -> tuple[tuple[ToolCandidate, ...], dict[str, str]]:
        if not self._settings.mcp_gateway_url:
            return (), {}
        catalog = await make_mcp_catalog(self._settings, self._redis)
        names = [c.name for c in catalog.servers() if not catalog.is_platform(c.name)]
        tools = tuple(
            ToolCandidate(
                id=tool_id(name, tool.name),
                server=name,
                title=catalog.title(name),
                name=tool.name,
                about=tool.description,
            )
            for name in names
            for tool in catalog.snapshot(name).tools
            if tool.usable
        )
        return tools, {name: catalog.purpose(name) for name in names}
