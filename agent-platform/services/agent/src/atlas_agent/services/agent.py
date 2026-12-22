"""智能体服务（文档 §11.1）。

核心语义：**保存即产生新版本**。PATCH 从不原地改 spec，而是写一条
agent_version 并切换 current_version_id —— 这样每条历史 run 都能指回
"当时用的哪份配置"（§5.4）。
"""

from __future__ import annotations

import builtins
import logging
import time
from typing import TYPE_CHECKING, Any
from uuid import UUID

from atlas_engine.contracts import InvalidSpec
from atlas_engine.contracts.mcp_naming import parse_tool_id
from atlas_engine.contracts.spec import resolve_summarizer_model
from atlas_engine.runtime.tool_registry import uses_workspace
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.agent_access import AgentAccess, Visibility, can_see
from ..auth.catalog import AGENT_DATA
from ..auth.digital import AgentIdentity
from ..auth.principal import LEVEL_RANK
from ..auth.uc import UCError
from ..browser.plan import check_browser
from ..config import get_settings
from ..credentials.repo import RepoAccounts, make_client
from ..credentials.store.service import CredentialService
from ..credentials.store.values import CredentialOwner
from ..db.models import Agent, AgentVersion, AppUser
from ..db.session import fetch_one
from ..errors import (
    BadCursor,
    CapabilityUnavailable,
    DependencyUnavailable,
    DraftConflict,
    Forbidden,
    InvalidReference,
    NotFound,
    SlugTaken,
)
from ..pagination import InvalidCursor, decode_cursor, encode_cursor
from ..providers.knowledge import KnowledgeUnavailable, readable_sets_as
from ..providers.llm.model_platform import (
    ModelPlatformUnavailable,
    agent_key,
    platform_catalog,
    register_agent,
    rename_agent,
)
from ..providers.mcp import make_mcp_catalog, mcp_agent_access
from ..providers.mcp.gateway import delete_agent_key, register_agent_key, rename_agent_key
from ..repositories.agent import AgentRepository
from ..schemas.agent import (
    AgentBriefOut,
    AgentCreate,
    AgentDetailOut,
    AgentEditorOut,
    AgentGrantCreate,
    AgentGrantPatch,
    AgentIdentityOut,
    AgentListOut,
    AgentOut,
    AgentSpecIn,
    AgentUpdate,
    AgentVersionListOut,
    AgentVersionOut,
    DigitalEmployeeOut,
    KnowledgeAccessOut,
)
from .spec_refs import resolve_spec_refs

if TYPE_CHECKING:
    import redis.asyncio as aioredis

    from ..auth.principal import Principal
    from ..auth.uc import UCClient
    from ..config import Settings

logger = logging.getLogger(__name__)

#: 谁开着哪个智能体的编辑器（有序集合：成员 = 用户，分数 = 最近一次心跳）
_EDITING_KEY = "atlas:agent-editing:{}"
#: 多久没心跳算离开（编辑器每 20 秒一次）
_EDITING_TTL_S = 60
#: 心跳：记下自己、清掉过期的、续期，回全部（成员、分数交替）。一个脚本原子地做完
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
            {
                "name": sub.get("name", ""),
                "kind": sub.get("kind") or "native",
                "permission_mode": (sub.get("cli") or {}).get("permission_mode"),
                "placement": (sub.get("cli") or {}).get("placement", "pod")
                if sub.get("cli")
                else None,
            }
            for sub in spec.get("subagents") or []
            if isinstance(sub, dict)
        ],
        auth_subject=agent.auth_subject or "user",  # type: ignore[arg-type]
        digital_employee_uid=agent.digital_employee_uid,
        created_at=agent.created_at,
        updated_at=agent.updated_at,
        has_draft=agent.draft_spec is not None,
        uses_workspace=(spec.get("kind") == "cli") or uses_workspace(str(t) for t in tools),
    )


def _level_of(vis: Visibility | None, agent: Agent) -> str | None:
    """列表里每个智能体的有效级别：单条授权与编码级授权取大（与 AgentAccess.level 同一口径）。"""
    if vis is None:
        return None
    if vis.all_:
        return "OWNER"
    own = vis.levels.get(agent.agent_uuid, "NONE")
    return max(own, vis.type_level, key=lambda lv: LEVEL_RANK.get(lv, 0))


class AgentService:
    def __init__(
        self,
        session: AsyncSession,
        settings: Settings | None = None,
        redis: aioredis.Redis | None = None,
        uc: UCClient | None = None,
    ) -> None:
        self._session = session
        self._repo = AgentRepository(session)
        #: 保存时解析外部引用要用（技能目录、MCP 目录）。None = 不解析 ——
        #: 只给不经 API 的内部调用（迁移种子等）留的口子。
        self._settings = settings
        self._redis = redis
        #: 用户中心（数字员工、AtlasAgent 数据权限）。None = 不经接口的内部调用，没有这些
        self._uc = uc
        self.access = AgentAccess(uc)
        self._identity = AgentIdentity(uc)

    # ------------------------------------------------------------------ 读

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
        """只列看得到的（数字员工设计 §8.1）：已启用要 READ、草稿要 WRITE、已归档要 OWNER。

        scope：mine = 我创建的；shared = 别人创建、共享给我的。每条带上我的级别、创建者、
        我最近一次用它的时间 —— 列表按「和我的关系」组织，不按类型。
        按最近更新倒序，一页 limit 个，还有就给 next_cursor（原先没有游标，超过一页的看不到；
        多人验证 2026-12-14 #9）。
        """
        vis = await self.access.visibility(principal) if principal else None
        uid = principal.uid if principal else None
        try:
            after = decode_cursor(cursor) if cursor else None
        except InvalidCursor as exc:
            raise BadCursor(str(exc)) from exc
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
        out.my_level = level
        out.mine = principal is not None and agent.created_by_uuid == principal.uid
        return out

    async def briefs(
        self, agent_ids: builtins.list[UUID], *, principal: Principal
    ) -> builtins.list[AgentBriefOut]:
        """按 id 批量取（业务系统显示一批智能体的卡片）。看不到的、不存在的不给，顺序同传入。"""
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
            item.my_level = levels[agent_id]
            item.mine = agent.created_by_uuid == principal.uid
            out.append(item)
        return out

    async def share_use(
        self,
        agent_ids: builtins.list[UUID],
        user_ids: builtins.list[UUID],
        *,
        principal: Principal,
    ) -> int:
        """让这些人都能用这些智能体（READ）→ 补了几条授权。要补授权的智能体得是我的（OWNER），
        有一个不是就都不授。

        ★ 已经有授权的人跳过：用户中心对已有的行是改级别，直接授会把 Owner 降成「使用」。
        """
        uc = self._uc_or_conflict()
        wanted = list(dict.fromkeys(agent_ids))
        found = await self._repo.get_many(wanted)
        levels = await self.access.levels(principal, [a for a, _ in found.values()])
        for agent_id in wanted:
            row = found.get(agent_id)
            if row is None or not can_see(row[0], levels[agent_id]):
                raise NotFound(f"智能体 {agent_id} 不存在", agent_id=str(agent_id))
        acls = await uc.data_acls(AGENT_DATA, [str(i) for i in wanted])
        grants: dict[str, builtins.list[dict[str, Any]]] = {}
        for agent_id in wanted:
            rows = acls[str(agent_id)]
            have = {str(r["subject"]["id"]) for r in rows if r["subject"]["type"] == "USER"}
            todo = [u for u in dict.fromkeys(map(str, user_ids)) if u not in have]
            if not todo:
                continue
            if LEVEL_RANK[levels[agent_id]] < LEVEL_RANK["OWNER"]:
                name = found[agent_id][0].name
                raise Forbidden(f"只有「{name}」的所有者可以把它共享给别人")
            grants[str(agent_id)] = [
                {"permission": "READ", "subject_type": "USER", "subject_id": u} for u in todo
            ]
        await uc.data_grant_many(
            AGENT_DATA,
            grants,
            names={str(i): found[i][0].name for i in wanted},
            operator_id=principal.auth_uid,
        )
        return sum(len(rows) for rows in grants.values())

    async def agent(self, agent_id: UUID) -> Agent:
        return (await self._require(agent_id))[0]

    async def list_versions(self, agent_id: UUID) -> AgentVersionListOut:
        await self._require(agent_id)
        versions = await self._repo.list_versions(agent_id)
        return AgentVersionListOut(
            data=[
                AgentVersionOut(
                    id=v.agent_version_uuid,
                    version=v.version,
                    spec=v.spec,
                    created_at=v.created_at,
                    note=v.note,
                )
                for v in versions
            ]
        )

    # ------------------------------------------------------------------ 写

    async def create(
        self, payload: AgentCreate, *, user_id: UUID, principal: Principal | None = None
    ) -> AgentDetailOut:
        if await self._repo.get_by_slug(payload.slug):
            raise SlugTaken(f"标识 {payload.slug!r} 已被占用", slug=payload.slug)

        if payload.auth_subject == "agent":
            self._identity.require()
        _check_device_subject(payload.spec, payload.auth_subject)
        spec = await self._resolve(payload.spec, previous=None)
        if principal is not None:
            # 以 Agent 为权限：数字员工随创建才建出来，还没有任何授权（subject=None）
            subject = principal.auth_uid if payload.auth_subject == "user" else None
            await self._check_knowledge(spec, previous=None, subject=subject)
        await self._check_mcp(spec, previous=None, agent=None)
        await self._check_models(spec, previous=None, agent=None)
        # ★ 在这里就跑 engine 的校验：opus-5 传 temperature 之类的错误
        #   在点保存时被拒，而不是等到某次 run（§3 D3）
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
        # 数字员工 + 登记数据对象（创建者 = OWNER）。失败抛 503，整个创建随请求事务回滚
        await self._identity.ensure_digital_employee(agent, owner=user_id)
        await self._identity.register(agent, owner=user_id)
        await self._session.flush()
        # 模型管理平台上的客户端 Key（「待分配」，管理员分配模型后才能运行）。尽力而为：
        # 平台暂时不可用不挡住建智能体，编辑器、Run 开始时会补建
        if self._settings is not None:
            await register_agent(self._settings, agent.agent_uuid, agent.name)
            # MCP 网关上的 Key（只能调公开服务，私有服务要所有者给它分配）。同样尽力而为
            await register_agent_key(self._settings, agent.agent_uuid, agent.name, owner=user_id)
        await self._session.refresh(agent)  # updated_at 是 onupdate：flush 后要重新读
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
            spec = await self._resolve(payload.spec, previous=previous)
            if principal is not None:
                subject = agent.digital_employee_uid if agent.acts_as_itself else principal.auth_uid
                await self._check_knowledge(spec, previous=previous, subject=subject)
            await self._check_mcp(spec, previous=previous, agent=agent)
            await self._check_models(spec, previous=previous, agent=agent)
            self._validate(spec, slug=agent.slug, name=agent.name)
            version = await self._repo.add_version(
                agent=agent, spec=spec.model_dump(mode="json"), created_by=user_id, note=note
            )
        else:
            # 只改了元信息也要刷新 updated_at，列表页按它排序
            await self._session.flush()
        if renamed:
            await self._identity.renamed(agent)
            if self._settings is not None:
                await rename_agent(self._settings, agent.agent_uuid, agent.name)
                await rename_agent_key(self._settings, agent.agent_uuid, agent.name)

        await self._session.refresh(agent)
        return AgentDetailOut(**_summarize(agent, version).model_dump(), spec=version.spec)

    # ------------------------------------------------------------------ 草稿 / 发布 / 调试预览

    async def save_draft(
        self,
        agent_id: UUID,
        spec: AgentSpecIn,
        *,
        rev: int | None = None,
        user_id: UUID | None = None,
    ) -> int:
        """编辑器自动保存：只存，不产生版本。引用、权限与引擎规则留到发布时校验。→ 新的编辑版本。"""
        agent = await self._at_rev(agent_id, rev)
        await self._repo.save_draft(agent, spec.model_dump(mode="json"), by=user_id)
        return agent.draft_rev

    async def discard_draft(
        self, agent_id: UUID, *, rev: int | None = None, user_id: UUID | None = None
    ) -> None:
        agent = await self._at_rev(agent_id, rev)
        await self._repo.save_draft(agent, None, by=user_id)

    # ------------------------------------------------------------------ 谁在编辑

    async def editing(self, agent_id: UUID, user_id: UUID) -> list[AgentEditorOut]:
        """编辑器开着时的心跳：记下「我在编辑」，回其他正在编辑的人。

        ★ 编辑版本（draft_rev）只能在保存时发现冲突；两个人同时开着编辑器时先互相知道，少白改
          （多人验证 2026-12-14 #8）。Redis 有序集合：成员是用户，分数是最近一次心跳的时间，
          _EDITING_TTL_S 没心跳就当他走了（关页面没调到离开接口时靠这个）。
        """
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
            AgentEditorOut(user_id=uid, name=names.get(uid, "别人"), seen_s=int(now - at))
            for uid, at in sorted(others.items(), key=lambda x: -x[1])
        ]

    async def stop_editing(self, agent_id: UUID, user_id: UUID) -> None:
        """关掉编辑器：不等过期，马上从「正在编辑」里去掉。"""
        if self._redis is not None:
            await self._redis.eval(
                _EDITING_LEAVE,
                1,
                _EDITING_KEY.format(agent_id),
                str(user_id),
                key_pattern=_EDITING_KEY,
            )

    async def _at_rev(self, agent_id: UUID, rev: int | None) -> Agent:
        """锁住智能体，核对编辑版本：rev 是编辑器载入时看到的，对不上说明这期间别人存过草稿或
        发布了，回 409 并说是谁 —— 原先后存的悄悄盖掉先存的，还会把别人的草稿当成自己的发布出去
        （多人验证 2026-12-14 #8）。rev 不给 = 不核对（旧客户端）。"""
        agent, version = await self._require(agent_id)
        await self._repo.lock(agent)
        if rev is None or rev == agent.draft_rev:
            return agent
        who = agent.draft_updated_by_uuid or version.created_by_uuid
        user = await fetch_one(self._session, AppUser, AppUser.user_uuid == who)
        name = user.name if user is not None else "别人"
        raise DraftConflict(
            f"{name}刚改过这个智能体，你看到的不是最新的。载入最新的再改",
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
        """草稿 → 新版本（与保存同一套校验），清掉草稿；草稿状态的智能体同时启用。

        没有草稿时不写重复的版本：草稿状态的就只是启用。rev：同 save_draft，发布的是自己看到的那份。
        """
        agent = await self._at_rev(agent_id, rev)
        if agent.draft_spec is not None:
            await self.update(
                agent_id,
                AgentUpdate(spec=AgentSpecIn.model_validate(agent.draft_spec)),
                user_id=user_id,
                principal=principal,
                note=note,
            )
            await self._repo.save_draft(agent, None, by=user_id)
        if agent.status == "draft":
            await self.set_status(agent_id, "enabled")
        return await self.get(agent_id, principal=principal)

    async def preview_version(self, agent_id: UUID, *, user_id: UUID) -> UUID:
        """调试预览的一轮用哪份配置：按草稿（没有就是当前版本）拍一个快照。

        ★ 和发布走同一套引用解析与引擎校验：配置有误就当场 400，而不是跑到一半才失败。
          知识库、MCP、模型的授权不在这里查 —— 运行时照常按权限判（读不到的跳过并提示）。
        """
        agent, current = await self._require(agent_id)
        if agent.draft_spec is None:
            return current.agent_version_uuid
        previous = AgentSpecIn.model_validate(current.spec)
        spec = await self._resolve(AgentSpecIn.model_validate(agent.draft_spec), previous=previous)
        self._validate(spec, slug=agent.slug, name=agent.name)
        version = await self._repo.preview_version(
            agent=agent, spec=spec.model_dump(mode="json"), created_by=user_id
        )
        return version.agent_version_uuid

    async def set_status(self, agent_id: UUID, status: str) -> AgentDetailOut:
        agent, version = await self._require(agent_id)
        before, agent.status = agent.status, status
        await self._session.flush()
        await self._identity.status_changed(agent, before=before)
        await self._session.refresh(agent)
        return AgentDetailOut(**_summarize(agent, version).model_dump(), spec=version.spec)

    async def delete(self, agent_id: UUID, *, actor: UUID | None = None) -> dict[str, Any]:
        """归档语义，不是物理删除 —— 理由见 AgentRepository.soft_delete。

        数字员工停用，它名下的凭据一并删掉（操作记录保留，c4-model/agent/credentials/）。
        """
        agent, _ = await self._require(agent_id)
        before = agent.status
        archived = await self._repo.archive_threads_of(agent.agent_uuid)
        if agent.digital_employee_uid is not None:
            who = actor or agent.created_by_uuid
            # 凭据库逐条删、发 CredentialRemoved：登记到代码仓库账号的公钥跟着删（连不上标
            # 「待删除」，维护任务再删）
            store = CredentialService(self._session)
            store.subscribe(RepoAccounts(self._session, make_client(get_settings()), store))
            await store.purge_owner(CredentialOwner.employee(agent), who)
        await self._repo.soft_delete(agent)
        await self._identity.status_changed(agent, before=before)
        if self._settings is not None:
            await delete_agent_key(self._settings, agent.agent_uuid)
        return {"archived": True, "archived_threads": archived}

    # ------------------------------------------------------------------ 权限类型与身份

    async def set_auth_subject(
        self, agent_id: UUID, auth_subject: str, *, user_id: UUID
    ) -> AgentDetailOut:
        """切换权限类型（OWNER，接口层校验）。只影响之后新建的 run：进行中的沿用它记下的
        auth_uid（数字员工设计 §5.2）。切到「以 Agent 为权限」时没有数字员工就补建。"""
        agent, version = await self._require(agent_id)
        _check_device_subject(AgentSpecIn.model_validate(version.spec), auth_subject)
        if agent.draft_spec is not None:
            _check_device_subject(AgentSpecIn.model_validate(agent.draft_spec), auth_subject)
        if auth_subject == "agent":
            self._identity.require()
            await self._identity.ensure_digital_employee(agent, owner=agent.created_by_uuid)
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

    async def identity(self, agent_id: UUID) -> AgentIdentityOut:
        """「身份」页签：数字员工、权限类型；以 Agent 为权限时列出所选知识集数字员工能不能用。"""
        agent, version = await self._require(agent_id)
        out = AgentIdentityOut(auth_subject=agent.auth_subject)  # type: ignore[arg-type]
        if agent.digital_employee_uid is not None:
            de: dict[str, Any] = {"id": agent.digital_employee_uid}
            if self._uc is not None:
                try:
                    info = await self._uc.digital_employee(agent.digital_employee_uid)
                    de |= {k: info.get(k) for k in ("account", "name", "status", "owner_id")}
                except UCError as exc:
                    if exc.status_code != 404:
                        raise
                    out.notices.append("用户中心里找不到这个数字员工（可能被删除），请联系管理员")
            out.digital_employee = DigitalEmployeeOut(**de)
        elif agent.acts_as_itself:
            out.notices.append("还没有数字员工：依赖授权的工具都不可用，请联系管理员回填")
        set_ids = AgentSpecIn.model_validate(version.spec).knowledge.selected_set_ids()
        out.knowledge = [KnowledgeAccessOut(id=d) for d in set_ids]
        if agent.acts_as_itself and agent.digital_employee_uid is not None and set_ids:
            try:
                readable = await self._readable_sets_as(agent.digital_employee_uid, set_ids)
            except KnowledgeUnavailable:
                readable = None
            if readable is not None:
                names = {d["id"]: d.get("name") for d in readable}
                out.knowledge = [
                    KnowledgeAccessOut(id=d, name=names.get(d), readable=d in names)
                    for d in set_ids
                ]
                if any(k.readable is False for k in out.knowledge):
                    out.notices.append(
                        "数字员工用不了部分知识集（里面没有它能读的库，或已删除）："
                        "运行时这些知识集不可用，请库的所有者共享给它"
                    )
        return out

    async def _readable_sets_as(
        self, auth_uid: UUID, set_ids: builtins.list[str]
    ) -> builtins.list[dict] | None:
        """权限主体能用哪些知识集。没接知识库 → None；知识库不可用抛 KnowledgeUnavailable。"""
        if self._settings is None:
            return None
        return await readable_sets_as(self._settings, auth_uid, set_ids)

    # ------------------------------------------------------------------ 共享（AtlasAgent）

    def _uc_or_conflict(self) -> UCClient:
        from ..errors import Conflict

        if self._uc is None:
            raise Conflict("未接入用户中心，不能共享")
        return self._uc

    async def grants(self, agent_id: UUID) -> builtins.list[dict[str, Any]]:
        agent = await self.agent(agent_id)
        if self._uc is None:
            return []
        return await self._uc.data_acl(AGENT_DATA, str(agent.agent_uuid))

    async def add_grants(self, agent_id: UUID, body: AgentGrantCreate, *, operator: UUID) -> None:
        agent = await self.agent(agent_id)
        uc = self._uc_or_conflict()
        await uc.data_grant(
            AGENT_DATA,
            str(agent.agent_uuid),
            [
                {
                    "permission": body.level,
                    "subject_type": s.type.upper(),
                    "subject_id": s.id,
                    "include_sub": body.include_sub and s.type == "dept",
                }
                for s in body.subjects
            ],
            data_name=agent.name,
            operator_id=operator,
        )

    async def _own_acl(self, agent_id: UUID, acl_id: str) -> None:
        """授权行必须属于这个 Agent —— 用户中心只校验它属于本应用的数据编码。"""
        if acl_id not in {str(a["id"]) for a in await self.grants(agent_id)}:
            raise NotFound("授权不存在")

    async def update_grant(
        self, agent_id: UUID, acl_id: str, body: AgentGrantPatch, *, operator: UUID
    ) -> None:
        uc = self._uc_or_conflict()
        await self._own_acl(agent_id, acl_id)
        await uc.data_acl_update(acl_id, operator, level=body.level, include_sub=body.include_sub)

    async def revoke_grant(self, agent_id: UUID, acl_id: str, *, operator: UUID) -> None:
        uc = self._uc_or_conflict()
        await self._own_acl(agent_id, acl_id)
        await uc.data_acl_delete(acl_id, operator)

    # ------------------------------------------------------------------ 内部

    def _validate(self, spec: AgentSpecIn, *, slug: str, name: str) -> None:
        """engine 的校验，加上浏览器能不能开（要 Shell、不能配自定义镜像……）。"""
        engine_spec = spec.to_engine(slug=slug, name=name)
        engine_spec.validate()
        if self._settings is not None:
            check_browser(engine_spec, self._settings)

    async def _resolve(self, spec: AgentSpecIn, *, previous: AgentSpecIn | None) -> AgentSpecIn:
        """钉死技能版本、记录 MCP 工具指纹（技能 / MCP 设计 §11）。

        界面上新建的 CLI 智能体只给 cli_type：镜像、适配器用部署配置里的默认值。
        """
        if self._settings is None:
            return spec
        cli = spec.cli
        # 本机 CLI 没有镜像、适配器命令：启动什么由电脑上的连接器按本机配置定
        on_pod = cli is not None and cli.placement == "pod"
        if spec.kind == "cli" and cli is not None and on_pod and not (cli.image and cli.adapter):
            spec = spec.model_copy(
                update={
                    "cli": spec.cli.model_copy(
                        update={
                            "image": spec.cli.image or self._settings.cli_default_image,
                            "adapter": spec.cli.adapter
                            or self._settings.cli_default_adapters.get(spec.cli.cli_type, ""),
                        }
                    )
                }
            )
        return await resolve_spec_refs(
            spec, settings=self._settings, redis=self._redis, previous=previous
        )

    async def _check_knowledge(
        self, spec: AgentSpecIn, *, previous: AgentSpecIn | None, subject: UUID | None
    ) -> None:
        """新选的知识集，权限主体必须用得了 —— 其中至少有一个库能读（同 MCP，MCP 方案设计 §5.4）。

        ★ 选了不是授权：运行时知识库按这一轮的 X-Auth-Uid 再判一次，用不了的知识集跳过并提示。
          这里先挡住「选了也用不了」的知识集。
        ★ 只查**新增**的：沿用旧版本已选的不重新判 —— 授权被收回以后，连改提示词都
          保存不了就太过了；运行时会跳过并提示。「使用者能读的全部」不用查。
        ★ 主体：以人为权限 = 保存的人；以 Agent 为权限 = 它的数字员工（subject=None：
          还没有数字员工，新选的一律拒绝）。
        """
        if self._settings is None:
            return
        before = set(previous.knowledge.selected_set_ids()) if previous else set()
        added = [d for d in spec.knowledge.selected_set_ids() if d not in before]
        if not added:
            return
        if subject is None:
            raise InvalidReference(
                "以 Agent 为权限的 Agent 要先保存（建出数字员工），"
                "把知识库共享给数字员工后再选知识集",
                set_ids=",".join(added),
            )
        try:
            readable = await self._readable_sets_as(subject, added)
        except KnowledgeUnavailable as exc:
            raise DependencyUnavailable(str(exc)) from exc
        if readable is None:
            raise InvalidReference("服务端未接入知识库服务，不能选知识集")
        ok = {d["id"] for d in readable}
        missing = [d for d in added if d not in ok]
        if missing:
            raise InvalidReference(
                "权限主体用不了这些知识集（不存在，或里面没有能读的知识库），请库的所有者共享后再选",
                set_ids=",".join(missing),
            )

    async def _check_mcp(
        self, spec: AgentSpecIn, *, previous: AgentSpecIn | None, agent: Agent | None
    ) -> None:
        """新加的 MCP 工具，这个智能体的 Key 要能用：公开服务的，或授给这把 Key 的。

        ★ 只校验**新加**的：旧版本已经选了的不重判 —— 授权被收回以后，连改提示词都
          保存不了就太过了；运行时会跳过并提示。
        ★ 新建的智能体还没有 Key：只能选公开服务。保存后在 MCP 网关给它的 Key 分配私有服务。
        ★ 与智能体的权限类型无关：Key 跟着智能体走。
        """
        if self._settings is None or not self._settings.mcp_gateway_url:
            return
        added = sorted(_mcp_tools(spec) - (_mcp_tools(previous) if previous else set()))
        if not added:
            return
        try:
            if agent is None:
                allowed = (await make_mcp_catalog(self._settings, self._redis)).public_access()
            else:
                found = await mcp_agent_access(
                    self._settings, agent.agent_uuid, name=agent.name, owner=agent.created_by_uuid
                )
                allowed = dict(found.servers)
        except CapabilityUnavailable as exc:
            raise DependencyUnavailable(f"MCP 网关暂时不可用，无法保存：{exc}") from exc
        denied = [f"{s}__{t}" for s, t in added if t not in allowed.get(s, frozenset())]
        if denied:
            where = (
                "新建的智能体只能选公开的 MCP 服务（保存后在 MCP 网关给它的 Key 分配私有服务）"
                if agent is None
                else "这个智能体的 MCP Key 没有被授权使用这些工具"
            )
            raise InvalidReference(
                f"{where}：{', '.join(denied)}，请联系服务所有者或 MCP 管理员",
                tools=",".join(denied),
            )

    async def _check_models(
        self, spec: AgentSpecIn, *, previous: AgentSpecIn | None, agent: Agent | None
    ) -> None:
        """新选的或换了的模型（模型管理方案设计 7.2）：智能体的客户端 Key 已经
        分配了模型 → 新选的要在它的可用模型里；还没分配（新建、待分配、停用）→ 新选的要是平台上
        登记了的模型（分配之前它不能运行，Run 开始时会说清楚）。

        ★ 只校验**新选**的：旧版本已经选着的不重判 —— 模型被移出 Key 以后，连改提示词都保存不了
          就太过了；运行时会明确报出来。
        """
        if self._settings is None:
            return
        added = sorted(_models_of(spec) - (_models_of(previous) if previous else set()))
        if not added:
            return
        try:
            key = await agent_key(self._settings, agent.agent_uuid, agent.name) if agent else None
            if key is not None and key.status == "active":
                allowed = {m.name for m in key.models}
                where = "这个智能体的模型 Key 里"
            else:
                allowed = {m.name for m in await platform_catalog(self._settings)}
                where = "模型管理平台上"
        except ModelPlatformUnavailable as exc:
            raise DependencyUnavailable(f"模型管理平台暂时不可用，无法保存：{exc}") from exc
        denied = [m for m in added if m not in allowed]
        if denied:
            raise InvalidReference(
                f"{where}没有模型：{', '.join(denied)}，请换一个，或联系模型管理员",
                models=",".join(denied),
            )

    async def _require(self, agent_id: UUID) -> tuple[Agent, AgentVersion]:
        found = await self._repo.get(agent_id)
        if found is None:
            raise NotFound(f"智能体 {agent_id} 不存在", agent_id=str(agent_id))
        return found


def _models_of(spec: AgentSpecIn) -> set[str]:
    """spec 用到的对话模型：主模型、压缩模型（配了的话）、子智能体的模型（沿用父 Run 的主体）。"""
    names = {spec.model.model, *(sub.model.model for sub in spec.subagents)}
    if spec.compaction.enabled and spec.compaction.summarizer_model:
        names.add(resolve_summarizer_model(spec.compaction.summarizer_model, spec.model.model))
    return names


def _mcp_tools(spec: AgentSpecIn) -> set[tuple[str, str]]:
    """spec（含子智能体）引用的 MCP 工具：(服务, 线上名)。子智能体用同一把 Key。"""
    names = [*spec.tool_names, *(t for sub in spec.subagents for t in sub.tool_names)]
    return {p for name in names if (p := parse_tool_id(str(name))) is not None}


__all__ = ["AgentService", "AgentSpecIn"]


def _check_device_subject(spec: AgentSpecIn, auth_subject: str) -> None:
    """本机 CLI 只能以人为权限（本机 CLI 方案 §2.5）：会话令牌就在使用者的电脑上，按智能体的权限判，
    权限比本人大时就成了越权的通道。子智能体是本机 CLI 的也一样（子 run 沿用父 run 的权限主体）。"""
    if auth_subject == "agent" and spec.uses_device:
        raise InvalidSpec(
            "本机 CLI 智能体只能以人为权限：在使用者自己的电脑上跑，只能用使用者本人的权限"
        )


def _check_placement_kept(spec: AgentSpecIn, previous: AgentSpecIn) -> None:
    """运行位置建智能体时定下（§2.1）：换运行位置等于换掉整套运行环境，已有会话接不上。"""
    before = previous.cli.placement if previous.cli is not None else None
    after = spec.cli.placement if spec.cli is not None else None
    if before is not None and after is not None and before != after:
        raise InvalidSpec("运行位置建智能体时定下，之后不能改：要换就新建一个智能体")
