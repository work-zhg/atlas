from __future__ import annotations

import builtins
import logging
import time
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_base import InvalidCursor, decode_cursor, encode_cursor, said
from atlas_engine.contracts import InvalidSpec
from atlas_engine.contracts.mcp_naming import parse_tool_id
from atlas_engine.runtime.tool_registry import TOOL_REGISTRY
from atlas_ucclient import Level, LevelName
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.agent_access import AgentAccess, Visibility, can_see
from ..browser.plan import check_browser
from ..credentials.repo import RepoAccounts, make_client
from ..credentials.store.service import CredentialService
from ..credentials.store.values import CredentialOwner
from ..db.models import Agent, AgentVersion, AppUser
from ..db.session import fetch_one
from ..domain.cli_adapters import CliImageMissing, UnknownCli, cli_adapter
from ..errors import (
    BadCursor,
    DraftConflict,
    NotFound,
    SlugTaken,
)
from ..i18n import t
from ..repositories.agent import AgentRepository
from ..schemas.agent import (
    AgentArchivedOut,
    AgentBriefOut,
    AgentCreate,
    AgentDetailOut,
    AgentEditorOut,
    AgentIdentityOut,
    AgentListOut,
    AgentOut,
    AgentSpecIn,
    AgentUpdate,
    AgentVersionDetailOut,
    AgentVersionListOut,
    AgentVersionOut,
    SubAgentBriefOut,
)
from ..settings import get_settings
from .agent_events import AgentArchived, AgentArchivedListener
from .agent_identity import IdentityView
from .agent_registrar import AgentRegistrar
from .agent_sharing import AgentSharing
from .spec_refs import ReferenceGuard, ReferenceTarget

if TYPE_CHECKING:
    from atlas_redis import RedisClient

    from ..auth.principal import Principal
    from ..auth.uc import UCClient
    from ..settings import Settings

logger = logging.getLogger(__name__)

_EDITING_KEY = "atlas:agent-editing:{}"
_EDITING_TTL_S = 60
_EDITING_HEARTBEAT = """
redis.call('ZADD', KEYS[1], ARGV[1], ARGV[2])
redis.call('ZREMRANGEBYSCORE', KEYS[1], '-inf', ARGV[1] - ARGV[3])
redis.call('EXPIRE', KEYS[1], ARGV[3] * 2)
return redis.call('ZRANGE', KEYS[1], 0, -1, 'WITHSCORES')
"""
_EDITING_LEAVE = "return redis.call('ZREM', KEYS[1], ARGV[1])"


def _summarize(agent: Agent, version: AgentVersion) -> AgentOut:
    spec: dict[str, Any] = version.spec
    model = (spec.get("model") or {}).get("model", "")
    tools = spec.get("tool_names") or []
    return AgentOut(
        id=agent.agent_uuid,
        slug=agent.slug,
        name=agent.name,
        description=agent.description,
        avatar_key=agent.avatar_key,
        status=agent.status,  # type: ignore[arg-type]
        version=version.version,
        model=model,
        tool_count=len(spec.get("tool_names") or []),
        subagent_count=len(spec.get("subagents") or []),
        kind=spec.get("kind") or "native",
        placement=(spec.get("cli") or {}).get("placement", "pod") if spec.get("cli") else None,
        builtin_tool_count=sum(1 for t in tools if not str(t).startswith("mcp:")),
        skill_count=len(spec.get("skills") or []),
        mcp_servers=sorted({p[0] for t in tools if (p := parse_tool_id(str(t))) is not None}),
        subagents=[
            SubAgentBriefOut(
                name=sub.get("name", ""),
                kind=sub.get("kind") or "native",
                permission_mode=(sub.get("cli") or {}).get("permission_mode"),
                placement=(sub.get("cli") or {}).get("placement", "pod")
                if sub.get("cli")
                else None,
            )
            for sub in spec.get("subagents") or []
            if isinstance(sub, dict)
        ],
        auth_subject=agent.auth_subject or "user",  # type: ignore[arg-type]
        digital_employee_uid=agent.digital_employee_uid,
        created_at=agent.created_at,
        updated_at=agent.updated_at,
        has_draft=agent.draft_spec is not None,
        uses_workspace=(spec.get("kind") == "cli")
        or TOOL_REGISTRY.uses_workspace(str(t) for t in tools),
    )


def _level_of(vis: Visibility | None, agent: Agent) -> LevelName | None:
    if vis is None:
        return None
    if vis.all_:
        return "OWNER"
    own = vis.levels.get(agent.agent_uuid, "NONE")
    return max(Level.of(own), Level.of(vis.type_level)).code


class AgentService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings | None = None,
        redis: RedisClient | None = None,
        uc: UCClient | None = None,
    ) -> None:
        self._session = session
        self._repo = AgentRepository(session)
        self._settings = settings
        self._redis = redis
        self._uc = uc
        self.access = AgentAccess(uc)
        self._registrar = AgentRegistrar(uc, settings)
        self.sharing = AgentSharing(session, uc)
        self._identity_view = IdentityView(uc, settings)
        self._on_archived: AgentArchivedListener | None = None

    def subscribe(self, listener: AgentArchivedListener) -> None:
        self._on_archived = listener

    def _archived_listener(self) -> AgentArchivedListener:
        if self._on_archived is None:
            raise RuntimeError("归档智能体要先 subscribe 会话领域（AgentArchivedListener）")
        return self._on_archived

    async def list(
        self,
        *,
        q: str | None,
        status: str | None,
        model: str | None,
        limit: int,
        principal: Principal | None = None,
        scope: str | None = None,
        cursor: str | None = None,
    ) -> AgentListOut:
        vis = await self.access.visibility(principal) if principal else None
        uid = principal.uid if principal else None
        try:
            after = decode_cursor(cursor) if cursor else None
        except InvalidCursor as exc:
            raise BadCursor(said(exc)) from exc
        rows = await self._repo.list(
            q=q,
            status=status,
            model=model,
            limit=limit + 1,
            visible=vis.condition() if vis else None,
            created_by=uid if scope == "mine" else None,
            not_created_by=uid if scope == "shared" else None,
            cursor=after,
        )
        more, rows = len(rows) > limit, rows[:limit]
        owners = await self._repo.owner_names([a.created_by_uuid for a, _ in rows])
        used = (
            await self._repo.last_used([a.agent_uuid for a, _ in rows], user_id=uid) if uid else {}
        )
        out: builtins.list[AgentOut] = []
        for a, v in rows:
            item = _summarize(a, v)
            item.my_level = _level_of(vis, a)
            item.mine = uid is not None and a.created_by_uuid == uid
            item.owner_name = owners.get(a.created_by_uuid)
            item.last_used_at = used.get(a.agent_uuid)
            out.append(item)
        last = rows[-1][0] if more and rows else None
        return AgentListOut(
            data=out, next_cursor=encode_cursor(last.updated_at, last.agent_uuid) if last else None
        )

    async def get(self, agent_id: UUID, *, principal: Principal | None = None) -> AgentDetailOut:
        agent, version = await self._require(agent_id)
        level = await self.access.require(principal, agent) if principal else None
        out = AgentDetailOut(
            **_summarize(agent, version).model_dump(),
            spec=version.spec,
            draft_spec=agent.draft_spec,
            draft_updated_at=agent.draft_updated_at,
            draft_rev=agent.draft_rev,
        )
        out.my_level = Level.of(level).code
        out.mine = principal is not None and agent.created_by_uuid == principal.uid
        return out

    async def briefs(
        self, agent_ids: builtins.list[UUID], *, principal: Principal
    ) -> builtins.list[AgentBriefOut]:
        found = await self._repo.get_many(agent_ids)
        levels = await self.access.levels(principal, [a for a, _ in found.values()])
        out = []
        for agent_id in dict.fromkeys(agent_ids):
            row = found.get(agent_id)
            if row is None or not can_see(row[0], levels[agent_id]):
                continue
            agent, version = row
            item = AgentBriefOut(
                **_summarize(agent, version).model_dump(),
                skills=[
                    str(s.get("name") or s.get("slug"))
                    for s in version.spec.get("skills") or []
                    if s.get("name") or s.get("slug")
                ],
            )
            item.my_level = Level.of(levels[agent_id]).code
            item.mine = agent.created_by_uuid == principal.uid
            out.append(item)
        return out

    async def agent(self, agent_id: UUID) -> Agent:
        return (await self._require(agent_id))[0]

    async def list_versions(
        self, agent_id: UUID, *, limit: int, before: int | None = None
    ) -> AgentVersionListOut:
        rows = await self._repo.list_versions(agent_id, limit=limit + 1, before=before)
        more, rows = len(rows) > limit, rows[:limit]
        return AgentVersionListOut(
            data=[
                AgentVersionOut(
                    id=v.agent_version_uuid, version=v.version, created_at=v.created_at, note=v.note
                )
                for v in rows
            ],
            next_cursor=rows[-1].version if more else None,
        )

    async def get_version(self, agent_id: UUID, version: int) -> AgentVersionDetailOut:
        found = await self._repo.release(agent_id, version)
        if found is None:
            raise NotFound(t("agent.noVersion", version=version), agent_id=str(agent_id))
        return AgentVersionDetailOut(
            id=found.agent_version_uuid,
            version=found.version,
            created_at=found.created_at,
            note=found.note,
            spec=found.spec,
        )

    async def create(
        self, payload: AgentCreate, *, user_id: UUID, principal: Principal | None = None
    ) -> AgentDetailOut:
        if await self._repo.get_by_slug(payload.slug):
            raise SlugTaken(t("agent.slugTaken", slug=repr(payload.slug)), slug=payload.slug)

        if payload.auth_subject == "agent":
            self._registrar.require()
        _check_device_subject(payload.spec, payload.auth_subject)
        spec = await self._settle(
            payload.spec, None, ReferenceTarget.creating(payload.auth_subject, principal)
        )
        self._validate(spec, slug=payload.slug, name=payload.name)

        agent, version = await self._repo.create(
            slug=payload.slug,
            name=payload.name,
            description=payload.description,
            avatar_key=payload.avatar_key,
            spec=spec.model_dump(mode="json"),
            created_by=user_id,
            auth_subject=payload.auth_subject,
        )
        await self._registrar.on_created(agent, owner=user_id)
        await self._session.flush()
        await self._session.refresh(agent)
        out = AgentDetailOut(**_summarize(agent, version).model_dump(), spec=version.spec)
        out.my_level, out.mine = "OWNER", True
        return out

    async def update(
        self,
        agent_id: UUID,
        payload: AgentUpdate,
        *,
        user_id: UUID,
        principal: Principal | None = None,
        note: str = "",
        in_place: bool = False,
    ) -> AgentDetailOut:
        agent, current = await self._require(agent_id)
        renamed = payload.name is not None and payload.name != agent.name

        if payload.name is not None:
            agent.name = payload.name
        if payload.description is not None:
            agent.description = payload.description
        if payload.avatar_key is not None:
            agent.avatar_key = payload.avatar_key

        version = current
        if payload.spec is not None:
            previous = AgentSpecIn.model_validate(current.spec)
            _check_placement_kept(payload.spec, previous)
            _check_device_subject(payload.spec, agent.auth_subject)
            spec = await self._settle(
                payload.spec, previous, ReferenceTarget.saving(agent, principal)
            )
            self._validate(spec, slug=agent.slug, name=agent.name)
            keep = self._repo.rewrite_version if in_place else self._repo.add_version
            version = await keep(
                agent=agent, spec=spec.model_dump(mode="json"), created_by=user_id, note=note
            )
        else:
            await self._session.flush()
        if renamed:
            await self._registrar.on_renamed(agent)

        await self._session.refresh(agent)
        return AgentDetailOut(**_summarize(agent, version).model_dump(), spec=version.spec)

    async def save_draft(
        self,
        agent_id: UUID,
        spec: AgentSpecIn,
        *,
        rev: int | None = None,
        user_id: UUID | None = None,
    ) -> int:
        agent = await self._at_rev(agent_id, rev)
        await self._repo.save_draft(agent, spec.model_dump(mode="json"), by=user_id)
        return agent.draft_rev

    async def discard_draft(
        self, agent_id: UUID, *, rev: int | None = None, user_id: UUID | None = None
    ) -> None:
        agent = await self._at_rev(agent_id, rev)
        await self._repo.save_draft(agent, None, by=user_id)

    async def editing(self, agent_id: UUID, user_id: UUID) -> builtins.list[AgentEditorOut]:
        if self._redis is None:
            return []
        now = time.time()
        flat = await self._redis.eval(
            _EDITING_HEARTBEAT,
            1,
            _EDITING_KEY.format(agent_id),
            now,
            str(user_id),
            _EDITING_TTL_S,
            key_pattern=_EDITING_KEY,
        )
        members = zip(flat[::2], flat[1::2], strict=True)
        others = {UUID(str(m)): float(at) for m, at in members if str(m) != str(user_id)}
        if not others:
            return []
        rows = await self._session.scalars(select(AppUser).where(AppUser.user_uuid.in_(others)))
        names = {u.user_uuid: u.name for u in rows}
        return [
            AgentEditorOut(
                user_id=uid, name=names.get(uid, t("agent.someoneElse")), seen_s=int(now - at)
            )
            for uid, at in sorted(others.items(), key=lambda x: -x[1])
        ]

    async def stop_editing(self, agent_id: UUID, user_id: UUID) -> None:
        if self._redis is not None:
            await self._redis.eval(
                _EDITING_LEAVE,
                1,
                _EDITING_KEY.format(agent_id),
                str(user_id),
                key_pattern=_EDITING_KEY,
            )

    async def _at_rev(self, agent_id: UUID, rev: int | None) -> Agent:
        agent, version = await self._require(agent_id)
        await self._repo.lock(agent)
        if rev is None or rev == agent.draft_rev:
            return agent
        who = agent.draft_updated_by_uuid or version.created_by_uuid
        user = await fetch_one(self._session, AppUser, AppUser.user_uuid == who)
        name = user.name if user is not None else t("agent.someoneElse")
        raise DraftConflict(
            t("agent.justChanged", name=name),
            rev=agent.draft_rev,
            by=name,
        )

    async def publish(
        self,
        agent_id: UUID,
        *,
        note: str,
        user_id: UUID,
        principal: Principal | None = None,
        rev: int | None = None,
    ) -> AgentDetailOut:
        agent = await self._at_rev(agent_id, rev)
        _, current = await self._require(agent_id)
        first = agent.status == "draft" and current.version == 1
        spec = AgentSpecIn.model_validate(agent.draft_spec or current.spec)
        ready = self._with_cli_defaults(spec)
        _check_cli_image(ready)
        if agent.draft_spec is not None or ready != spec:
            await self.update(
                agent_id,
                AgentUpdate(spec=ready),
                user_id=user_id,
                principal=principal,
                note=note,
                in_place=first,
            )
            await self._repo.save_draft(agent, None, by=user_id)
        if agent.status == "draft":
            await self.set_status(agent_id, "enabled")
        return await self.get(agent_id, principal=principal)

    async def preview_version(self, agent_id: UUID, *, user_id: UUID) -> UUID:
        agent, current = await self._require(agent_id)
        if agent.draft_spec is None:
            return current.agent_version_uuid
        previous = AgentSpecIn.model_validate(current.spec)
        spec = self._with_cli_defaults(AgentSpecIn.model_validate(agent.draft_spec))
        _check_cli_image(spec)
        if self._settings is not None:
            spec = await ReferenceGuard(self._settings, self._redis).pin(spec, previous=previous)
        self._validate(spec, slug=agent.slug, name=agent.name)
        version = await self._repo.preview_version(
            agent=agent, spec=spec.model_dump(mode="json"), created_by=user_id
        )
        return version.agent_version_uuid

    async def set_status(self, agent_id: UUID, status: str) -> AgentDetailOut:
        agent, version = await self._require(agent_id)
        before, agent.status = agent.status, status
        await self._session.flush()
        await self._registrar.on_status_changed(agent, before=before)
        await self._session.refresh(agent)
        return AgentDetailOut(**_summarize(agent, version).model_dump(), spec=version.spec)

    async def delete(self, agent_id: UUID, *, actor: UUID | None = None) -> AgentArchivedOut:
        agent, _ = await self._require(agent_id)
        before = agent.status
        archived = await self._archived_listener().on_agent_archived(
            AgentArchived(agent.agent_uuid, archived_by=actor)
        )
        if agent.digital_employee_uid is not None:
            who = actor or agent.created_by_uuid
            store = CredentialService(self._session)
            store.subscribe(RepoAccounts(self._session, make_client(get_settings()), store))
            await store.purge_owner(CredentialOwner.employee(agent), who)
        await self._repo.soft_delete(agent)
        await self._registrar.on_status_changed(agent, before=before)
        return {"archived": True, "archived_threads": archived}

    async def set_auth_subject(
        self, agent_id: UUID, auth_subject: str, *, user_id: UUID
    ) -> AgentDetailOut:
        agent, version = await self._require(agent_id)
        _check_device_subject(AgentSpecIn.model_validate(version.spec), auth_subject)
        if agent.draft_spec is not None:
            _check_device_subject(AgentSpecIn.model_validate(agent.draft_spec), auth_subject)
        if auth_subject == "agent":
            self._registrar.require()
            await self._registrar.ensure_digital_employee(agent, owner=agent.created_by_uuid)
        if agent.auth_subject != auth_subject:
            logger.info(
                "agent=%s 权限类型 %s → %s（操作人 %s）",
                agent.agent_uuid,
                agent.auth_subject,
                auth_subject,
                user_id,
            )
            agent.auth_subject = auth_subject
        await self._session.flush()
        await self._session.refresh(agent)
        return AgentDetailOut(**_summarize(agent, version).model_dump(), spec=version.spec)

    def _validate(self, spec: AgentSpecIn, *, slug: str, name: str) -> None:
        engine_spec = spec.to_engine(slug=slug, name=name)
        engine_spec.validate()
        for cli in (engine_spec.cli, *(sub.cli for sub in engine_spec.subagents)):
            if cli is not None:
                try:
                    cli_adapter(cli.cli_type)
                except UnknownCli as exc:
                    raise InvalidSpec(said(exc)) from exc
        if self._settings is not None:
            check_browser(engine_spec, self._settings)

    def _with_cli_defaults(self, spec: AgentSpecIn) -> AgentSpecIn:
        if self._settings is None:
            return spec
        cli = spec.cli
        if spec.kind != "cli" or cli is None or cli.placement != "pod":
            return spec
        if cli.image and cli.adapter:
            return spec
        adapters = self._settings.cli_default_adapters
        filled = cli.model_copy(
            update={
                "image": cli.image or self._settings.cli_default_image,
                "adapter": cli.adapter or adapters.get(cli.cli_type, ""),
            }
        )
        return spec.model_copy(update={"cli": filled})

    async def _settle(
        self, spec: AgentSpecIn, previous: AgentSpecIn | None, target: ReferenceTarget
    ) -> AgentSpecIn:
        if self._settings is None:
            return spec
        guard = ReferenceGuard(self._settings, self._redis)
        return await guard.settle(self._with_cli_defaults(spec), previous, target)

    async def identity(self, agent_id: UUID) -> AgentIdentityOut:
        return await self._identity_view.of(*await self._require(agent_id))

    async def _require(self, agent_id: UUID) -> tuple[Agent, AgentVersion]:
        found = await self._repo.get(agent_id)
        if found is None:
            raise NotFound(t("agent.missing", agent_id=agent_id), agent_id=str(agent_id))
        return found


__all__ = ["AgentService", "AgentSpecIn"]


def _check_device_subject(spec: AgentSpecIn, auth_subject: str) -> None:
    if auth_subject == "agent" and spec.uses_device:
        raise InvalidSpec(t("agent.localPersonOnly"))


def _check_cli_image(spec: AgentSpecIn) -> None:
    cli = spec.cli
    if spec.kind == "cli" and cli is not None and cli.placement == "pod" and not cli.image:
        raise InvalidSpec(str(CliImageMissing()))


def _check_placement_kept(spec: AgentSpecIn, previous: AgentSpecIn) -> None:
    before = previous.cli.placement if previous.cli is not None else None
    after = spec.cli.placement if spec.cli is not None else None
    if before is not None and after is not None and before != after:
        raise InvalidSpec(t("agent.placementFixed"))
