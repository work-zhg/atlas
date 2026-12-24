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

from atlas_base import InvalidCursor, decode_cursor, encode_cursor
from atlas_engine.contracts import InvalidSpec
from atlas_engine.contracts.mcp_naming import parse_tool_id
from atlas_engine.runtime.tool_registry import TOOL_REGISTRY
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..auth.agent_access import AgentAccess, Visibility, can_see
from ..auth.principal import LEVEL_RANK
from ..browser.plan import check_browser
from ..config import get_settings
from ..credentials.repo import RepoAccounts, make_client
from ..credentials.store.service import CredentialService
from ..credentials.store.values import CredentialOwner
from ..db.models import Agent, AgentVersion, AppUser
from ..db.session import fetch_one
from ..domain.cli_adapters import UnknownCli, cli_adapter
from ..errors import (
    BadCursor,
    DraftConflict,
    NotFound,
    SlugTaken,
)
from ..repositories.agent import AgentRepository
from ..schemas.agent import (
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
)
from .agent_events import AgentArchived, AgentArchivedListener
from .agent_identity import IdentityView
from .agent_registrar import AgentRegistrar
from .agent_sharing import AgentSharing
from .spec_refs import ReferenceGuard, ReferenceTarget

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
        uses_workspace=(spec.get("kind") == "cli")
        or TOOL_REGISTRY.uses_workspace(str(t) for t in tools),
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
        self._registrar = AgentRegistrar(uc, settings)
        self.sharing = AgentSharing(session, uc)
        self._identity_view = IdentityView(uc, settings)
        self._on_archived: AgentArchivedListener | None = None

    def subscribe(self, listener: AgentArchivedListener) -> None:
        """智能体归档时通知谁（会话领域）。在组合根接上（deps.get_agent_service）。"""
        self._on_archived = listener

    def _archived_listener(self) -> AgentArchivedListener:
        # ★ 没接就报错，不悄悄跳过：智能体归档了、会话还开着，要很久才会被发现
        if self._on_archived is None:
            raise RuntimeError("归档智能体要先 subscribe 会话领域（AgentArchivedListener）")
        return self._on_archived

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

    async def agent(self, agent_id: UUID) -> Agent:
        return (await self._require(agent_id))[0]

    async def list_versions(
        self, agent_id: UUID, *, limit: int, before: int | None = None
    ) -> AgentVersionListOut:
        """历史版本，新的在前，一页 limit 个。版本号就是游标：同一个智能体里不重复、只增不改。"""
        rows = await self._repo.list_versions(agent_id, limit=limit + 1, before=before)
        more, rows = len(rows) > limit, rows[:limit]
        return AgentVersionListOut(
            data=[
                AgentVersionOut(
                    id=v.agent_version_uuid, version=v.version, created_at=v.created_at, note=v.note
                )
                for v in rows
            ],
            next_cursor=str(rows[-1].version) if more else None,
        )

    async def get_version(self, agent_id: UUID, version: int) -> AgentVersionDetailOut:
        found = await self._repo.release(agent_id, version)
        if found is None:
            raise NotFound(f"智能体没有 v{version}", agent_id=str(agent_id))
        return AgentVersionDetailOut(
            id=found.agent_version_uuid,
            version=found.version,
            created_at=found.created_at,
            note=found.note,
            spec=found.spec,
        )

    # ------------------------------------------------------------------ 写

    async def create(
        self, payload: AgentCreate, *, user_id: UUID, principal: Principal | None = None
    ) -> AgentDetailOut:
        if await self._repo.get_by_slug(payload.slug):
            raise SlugTaken(f"标识 {payload.slug!r} 已被占用", slug=payload.slug)

        if payload.auth_subject == "agent":
            self._registrar.require()
        _check_device_subject(payload.spec, payload.auth_subject)
        spec = await self._settle(
            payload.spec, None, ReferenceTarget.creating(payload.auth_subject, principal)
        )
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
        await self._registrar.on_created(agent, owner=user_id)
        await self._session.flush()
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
            spec = await self._settle(
                payload.spec, previous, ReferenceTarget.saving(agent, principal)
            )
            self._validate(spec, slug=agent.slug, name=agent.name)
            version = await self._repo.add_version(
                agent=agent, spec=spec.model_dump(mode="json"), created_by=user_id, note=note
            )
        else:
            # 只改了元信息也要刷新 updated_at，列表页按它排序
            await self._session.flush()
        if renamed:
            await self._registrar.on_renamed(agent)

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

    async def editing(self, agent_id: UUID, user_id: UUID) -> builtins.list[AgentEditorOut]:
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
        spec = self._with_cli_defaults(AgentSpecIn.model_validate(agent.draft_spec))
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

    async def delete(self, agent_id: UUID, *, actor: UUID | None = None) -> dict[str, Any]:
        """归档语义，不是物理删除 —— 理由见 AgentRepository.soft_delete。

        数字员工停用，它名下的凭据一并删掉（操作记录保留，c4-model/agent/credentials/）。
        """
        agent, _ = await self._require(agent_id)
        before = agent.status
        archived = await self._archived_listener().on_agent_archived(
            AgentArchived(agent.agent_uuid, archived_by=actor)
        )
        if agent.digital_employee_uid is not None:
            who = actor or agent.created_by_uuid
            # 凭据库逐条删、发 CredentialRemoved：登记到代码仓库账号的公钥跟着删（连不上标
            # 「待删除」，维护任务再删）
            store = CredentialService(self._session)
            store.subscribe(RepoAccounts(self._session, make_client(get_settings()), store))
            await store.purge_owner(CredentialOwner.employee(agent), who)
        await self._repo.soft_delete(agent)
        await self._registrar.on_status_changed(agent, before=before)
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

    # ------------------------------------------------------------------ 内部

    def _validate(self, spec: AgentSpecIn, *, slug: str, name: str) -> None:
        """engine 的校验，加上 CLI 类型认不认识、浏览器能不能开（要 Shell、不能配自定义镜像……）。"""
        engine_spec = spec.to_engine(slug=slug, name=name)
        engine_spec.validate()
        for cli in (engine_spec.cli, *(sub.cli for sub in engine_spec.subagents)):
            if cli is not None:
                try:
                    cli_adapter(cli.cli_type)
                except UnknownCli as exc:
                    raise InvalidSpec(str(exc)) from exc
        if self._settings is not None:
            check_browser(engine_spec, self._settings)

    def _with_cli_defaults(self, spec: AgentSpecIn) -> AgentSpecIn:
        """界面上新建的 CLI 智能体只给 cli_type：镜像、适配器用部署配置里的默认值。"""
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
        return spec

    async def _settle(
        self, spec: AgentSpecIn, previous: AgentSpecIn | None, target: ReferenceTarget
    ) -> AgentSpecIn:
        """补上 CLI 的默认值，钉死外部引用，新增的查可用范围。没给 settings（内部调用）不处理。"""
        if self._settings is None:
            return spec
        guard = ReferenceGuard(self._settings, self._redis)
        return await guard.settle(self._with_cli_defaults(spec), previous, target)

    async def identity(self, agent_id: UUID) -> AgentIdentityOut:
        """「身份」页签。"""
        return await self._identity_view.of(*await self._require(agent_id))

    async def _require(self, agent_id: UUID) -> tuple[Agent, AgentVersion]:
        found = await self._repo.get(agent_id)
        if found is None:
            raise NotFound(f"智能体 {agent_id} 不存在", agent_id=str(agent_id))
        return found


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
