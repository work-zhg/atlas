from __future__ import annotations

import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID

from atlas_base import joined, said
from atlas_engine.contracts.mcp_naming import parse_tool_id, tool_id
from atlas_engine.contracts.spec import resolve_summarizer_model
from atlas_skill.schemas import SkillVersionOut

from ..errors import CapabilityUnavailable, DependencyUnavailable, InvalidReference
from ..i18n import t
from ..providers.knowledge import KnowledgeService, KnowledgeUnavailable
from ..providers.llm.model_platform import ModelPlatformUnavailable
from ..providers.mcp import McpCatalog, make_mcp_catalog, mcp_agent_access, platform_catalog
from ..schemas.agent import AgentSpecIn, SkillRefIn, SubAgentSpecIn
from ..skills import SkillServiceUnavailable, skill_directory
from ..skills.directory import SkillKey
from .model_access import ModelManagement

if TYPE_CHECKING:
    from atlas_redis import RedisClient

    from ..auth.principal import Principal
    from ..db.models import Agent
    from ..settings import Settings

logger = logging.getLogger(__name__)

__all__ = [
    "FixedToolScope",
    "KnowledgeScope",
    "McpToolScope",
    "ModelScope",
    "ReferenceGuard",
    "ReferenceScope",
    "ReferenceTarget",
    "SkillScope",
    "skill_keys",
]


def skill_keys(spec: AgentSpecIn | None) -> set[tuple[str, int]]:
    if spec is None:
        return set()
    refs = [*spec.skills, *(r for sub in spec.subagents for r in sub.skills)]
    return {(r.slug, r.version) for r in refs if r.version is not None}


@dataclass(frozen=True)
class _Skills:
    pinned: dict[SkillKey, SkillVersionOut]
    latest: dict[str, SkillVersionOut]

    def of(self, ref: SkillRefIn) -> SkillVersionOut:
        if ref.version is None:
            if (found := self.latest.get(ref.slug)) is None:
                raise InvalidReference(t("skill.noPublished", slug=ref.slug), skill=ref.slug)
            return found
        if (found := self.pinned.get((ref.slug, ref.version))) is None:
            raise InvalidReference(
                t("skill.missingVersion", slug=ref.slug, version=ref.version),
                skill=ref.slug,
            )
        return found


@dataclass(frozen=True)
class ReferenceTarget:
    agent: Agent | None
    subject: UUID | None = None
    internal: bool = False

    @classmethod
    def creating(cls, auth_subject: str, principal: Principal | None) -> ReferenceTarget:
        if principal is None:
            return cls(None, internal=True)
        return cls(None, principal.auth_uid if auth_subject == "user" else None)

    @classmethod
    def saving(cls, agent: Agent, principal: Principal | None) -> ReferenceTarget:
        if principal is None:
            return cls(agent, internal=True)
        return cls(
            agent, agent.digital_employee_uid if agent.acts_as_itself else principal.auth_uid
        )


class ReferenceScope(Protocol):
    async def admit(
        self, spec: AgentSpecIn, previous: AgentSpecIn | None, target: ReferenceTarget
    ) -> None: ...


class SkillScope:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def load(self, refs: Sequence[SkillRefIn]) -> _Skills | None:
        directory = skill_directory(self._settings)
        if not directory.configured:
            missing = [r.slug for r in refs if r.version is None]
            if missing:
                raise InvalidReference(t("skill.versionRequired"), skills=missing)
            return None
        pinned = [(r.slug, r.version) for r in refs if r.version is not None]
        unpinned = [r.slug for r in refs if r.version is None]
        try:
            return _Skills(
                pinned=await directory.get_many(pinned) if pinned else {},
                latest=await directory.latest_many(unpinned) if unpinned else {},
            )
        except SkillServiceUnavailable as exc:
            raise DependencyUnavailable(t("skill.cantSave", exc=exc)) from exc

    def pin(
        self,
        refs: list[SkillRefIn],
        skills: _Skills | None,
        keep: set[SkillKey],
        *,
        owner: str,
    ) -> list[SkillRefIn]:
        if skills is None:
            return refs
        limit = self._settings.fixed_skills_max
        out: list[SkillRefIn] = []
        for ref in refs:
            info = skills.of(ref)
            if info.status == "revoked":
                raise InvalidReference(
                    t(
                        "skill.takenDown",
                        slug=info.slug,
                        version=info.version,
                    ),
                    skill=info.slug,
                    reason=info.status_reason or "",
                )
            if info.status == "disabled" and (info.slug, info.version) not in keep:
                raise InvalidReference(
                    t(
                        "skill.disabled",
                        slug=info.slug,
                        version=info.version,
                    ),
                    skill=info.slug,
                )
            out.append(SkillRefIn(slug=info.slug, version=info.version))
        if len(out) > limit:
            raise InvalidReference(
                t("skill.tooMany", owner=owner, total=len(out), limit=limit), total=len(out)
            )
        return out


class McpToolScope:
    def __init__(self, settings: Settings, redis: RedisClient | None) -> None:
        self._settings = settings
        self._redis = redis

    async def load(self) -> McpCatalog:
        try:
            return await make_mcp_catalog(self._settings, self._redis)
        except CapabilityUnavailable as exc:
            raise DependencyUnavailable(t("mcp.cantSave", exc=exc)) from exc

    @staticmethod
    def pin(tool_names: Iterable[str], catalog: McpCatalog | None) -> dict[str, str]:
        wanted: dict[str, list[str]] = {}
        for name in tool_names:
            if parsed := parse_tool_id(name):
                wanted.setdefault(parsed[0], []).append(parsed[1])
        if not wanted or catalog is None:
            return {}
        out: dict[str, str] = {}
        for server, tools in sorted(wanted.items()):
            if catalog.server(server) is None:
                raise InvalidReference(t("mcp.notRegistered", name=server), server=server)
            snap = catalog.snapshot(server)
            for tool in tools:
                found = snap.tool(tool)
                if found is None:
                    raise InvalidReference(
                        t("mcp.noTool", server=server, tool=tool),
                        tool=tool,
                    )
                if not found.usable:
                    raise InvalidReference(
                        t(
                            "mcp.toolUnusable",
                            server=server,
                            tool=tool,
                            issues=joined(found.issues),
                        ),
                        tool=tool,
                    )
                out[f"mcp:{server}:{tool}"] = found.digest
        return out

    async def admit(
        self, spec: AgentSpecIn, previous: AgentSpecIn | None, target: ReferenceTarget
    ) -> None:
        if not self._settings.mcp_gateway_url:
            return
        added = sorted(self._used(spec) - (self._used(previous) if previous else set()))
        if not added:
            return
        agent = target.agent
        try:
            if agent is None:
                allowed = (await make_mcp_catalog(self._settings, self._redis)).public_access()
            else:
                found = await mcp_agent_access(
                    self._settings, agent.agent_uuid, name=agent.name, owner=agent.created_by_uuid
                )
                allowed = dict(found.servers)
        except CapabilityUnavailable as exc:
            raise DependencyUnavailable(t("mcp.cantSave", exc=exc)) from exc
        denied = [f"{s}__{t}" for s, t in added if t not in allowed.get(s, frozenset())]
        if denied:
            raise InvalidReference(
                t(
                    "mcp.privateForNew",
                    denied=denied,
                )
                if agent is None
                else t(
                    "mcp.toolsDeniedList",
                    denied=denied,
                ),
                tools=",".join(denied),
            )

    @staticmethod
    def _used(spec: AgentSpecIn) -> set[tuple[str, str]]:
        names = [*spec.tool_names, *(t for sub in spec.subagents for t in sub.tool_names)]
        return {p for name in names if (p := parse_tool_id(str(name))) is not None}


class FixedToolScope:
    def __init__(self, settings: Settings, redis: RedisClient | None) -> None:
        self._settings = settings
        self._redis = redis

    async def admit(
        self, spec: AgentSpecIn, previous: AgentSpecIn | None, target: ReferenceTarget
    ) -> None:
        if not self._settings.mcp_gateway_url:
            return
        agents: list[tuple[str, AgentSpecIn | SubAgentSpecIn]] = [
            (t("agent.main"), spec),
            *((sub.name, sub) for sub in spec.subagents),
        ]
        brought = self._settings.skill_platform_services
        services = {brought[r.slug] for _, a in agents for r in a.skills if r.slug in brought}
        weights = await self._weights(
            services, any(parse_tool_id(name) for _, a in agents for name in a.tool_names)
        )
        for owner, agent in agents:
            names = {name for name in agent.tool_names if parse_tool_id(name)}
            own = {brought[r.slug] for r in agent.skills if r.slug in brought}
            names |= {name for name in weights if (p := parse_tool_id(name)) and p[0] in own}
            self._check(owner, len(names), sum(weights.get(name, 0) for name in names))

    def _check(self, owner: str, tools: int, tokens: int) -> None:
        most, longest = self._settings.fixed_tools_max, self._settings.fixed_tokens_max
        if tools > most:
            raise InvalidReference(
                t("mcp.tooManyTools", owner=owner, total=tools, limit=most), total=tools
            )
        if tokens > longest:
            raise InvalidReference(
                t("mcp.toolsTooLong", owner=owner, total=tokens, limit=longest), total=tokens
            )

    async def _weights(self, services: set[str], picked: bool) -> dict[str, int]:
        try:
            catalogs = [
                *([await make_mcp_catalog(self._settings, self._redis)] if picked else []),
                *(
                    [await platform_catalog(self._settings, self._redis, services)]
                    if services
                    else []
                ),
            ]
        except CapabilityUnavailable as exc:
            logger.warning("取不到工具的说明，这次保存不核对工具的数量和长度：%s", exc)
            return {}
        return {
            tool_id(server.name, tool.name): tool.tokens
            for catalog in catalogs
            for server in catalog.servers()
            for tool in catalog.snapshot(server.name).tools
            if tool.usable
        }


class ModelScope:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def admit(
        self, spec: AgentSpecIn, previous: AgentSpecIn | None, target: ReferenceTarget
    ) -> None:
        added = sorted(self._used(spec) - (self._used(previous) if previous else set()))
        if not added:
            return
        agent = target.agent
        try:
            choices = await ModelManagement(self._settings).options(
                agent.agent_uuid if agent else None, agent.name if agent else ""
            )
        except ModelPlatformUnavailable as exc:
            raise DependencyUnavailable(t("model.cantSave", exc=exc)) from exc
        allowed = {m.name for m in choices.models}
        denied = [m for m in added if m not in allowed]
        if denied:
            raise InvalidReference(
                t(
                    "model.notInKey",
                    denied=denied,
                )
                if choices.assigned
                else t("model.notOnPlatform", denied=denied),
                models=",".join(denied),
            )

    @staticmethod
    def _used(spec: AgentSpecIn) -> set[str]:
        names = {spec.model.model, *(sub.model.model for sub in spec.subagents)}
        if spec.compaction.enabled and spec.compaction.summarizer_model:
            names.add(resolve_summarizer_model(spec.compaction.summarizer_model, spec.model.model))
        return names


class KnowledgeScope:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def admit(
        self, spec: AgentSpecIn, previous: AgentSpecIn | None, target: ReferenceTarget
    ) -> None:
        if target.internal:
            return
        before = set(previous.knowledge.selected_set_ids()) if previous else set()
        added = [d for d in spec.knowledge.selected_set_ids() if d not in before]
        if not added:
            return
        if target.subject is None:
            raise InvalidReference(
                t("knowledge.saveFirst"),
                set_ids=",".join(added),
            )
        try:
            readable = await KnowledgeService(self._settings).readable(target.subject, added)
        except KnowledgeUnavailable as exc:
            raise DependencyUnavailable(said(exc)) from exc
        if readable is None:
            raise InvalidReference(t("knowledge.notConnected"))
        ok = {d["id"] for d in readable}
        missing = [d for d in added if d not in ok]
        if missing:
            raise InvalidReference(
                t("knowledge.setsDenied"),
                set_ids=",".join(missing),
            )


class ReferenceGuard:
    def __init__(self, settings: Settings, redis: RedisClient | None) -> None:
        self._skills = SkillScope(settings)
        self._mcp = McpToolScope(settings, redis)
        self._admission: tuple[ReferenceScope, ...] = (
            KnowledgeScope(settings),
            self._mcp,
            FixedToolScope(settings, redis),
            ModelScope(settings),
        )

    async def settle(
        self, spec: AgentSpecIn, previous: AgentSpecIn | None, target: ReferenceTarget
    ) -> AgentSpecIn:
        spec = await self.pin(spec, previous=previous)
        # 逐个：一种引用问一个来源，报错按固定的先后
        for scope in self._admission:
            await scope.admit(spec, previous, target)
        return spec

    async def pin(self, spec: AgentSpecIn, *, previous: AgentSpecIn | None = None) -> AgentSpecIn:
        agents: list[AgentSpecIn | SubAgentSpecIn] = [spec, *spec.subagents]
        skills = await self._skills.load([r for a in agents for r in a.skills])
        tools = [t for a in agents for t in a.tool_names if parse_tool_id(t)]
        catalog = await self._mcp.load() if tools else None
        keep = skill_keys(previous)

        def resolved(agent: AgentSpecIn | SubAgentSpecIn, owner: str) -> dict[str, Any]:
            return {
                "skills": self._skills.pin(agent.skills, skills, keep, owner=owner),
                "mcp_tool_digests": self._mcp.pin(agent.tool_names, catalog),
            }

        subs = [sub.model_copy(update=resolved(sub, sub.name)) for sub in spec.subagents]
        return spec.model_copy(update={**resolved(spec, t("agent.main")), "subagents": subs})
