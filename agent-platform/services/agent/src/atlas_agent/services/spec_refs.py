"""保存 agent 时处理 spec 里的外部引用（c4-model/agent/agents/code-agents-config.html；
技能 / MCP 设计 §7.2、§9、§11）。

  技能   version=None → 当前 latest；校验存在、未下架、停用不可新增；描述总长预算
  知识集、MCP 工具、模型  新增的要在可用范围里（ReferenceScope 各一个实现）
  MCP    记录每个引用工具此刻的定义指纹 —— 运行时据此发现「定义变了」

★ 写进 agent_version.spec 的永远是确定的东西：钉死的版本号、保存那一刻的指纹。
  于是历史 run 可精确复现，技能 / 工具升级不会悄悄改变已有配置的含义。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID

from atlas_engine.contracts.mcp_naming import parse_tool_id
from atlas_engine.contracts.spec import resolve_summarizer_model
from atlas_skill.schemas import SkillVersionOut

from ..errors import CapabilityUnavailable, DependencyUnavailable, InvalidReference
from ..providers.knowledge import KnowledgeService, KnowledgeUnavailable
from ..providers.llm.model_platform import ModelPlatformUnavailable
from ..providers.mcp import McpCatalog, make_mcp_catalog, mcp_agent_access
from ..schemas.agent import AgentSpecIn, SkillRefIn, SubAgentSpecIn
from ..skills import SkillServiceUnavailable, skill_directory
from ..skills.directory import SkillKey
from .model_access import ModelManagement

if TYPE_CHECKING:
    from atlas_redis import RedisClient

    from ..auth.principal import Principal
    from ..db.models import Agent
    from ..settings import Settings

__all__ = [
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
    """spec（含子智能体）里已钉死的全部技能引用。"""
    if spec is None:
        return set()
    refs = [*spec.skills, *(r for sub in spec.subagents for r in sub.skills)]
    return {(r.slug, r.version) for r in refs if r.version is not None}


@dataclass(frozen=True)
class _Skills:
    """这份 spec 引用到的技能，一次取来的。"""

    #: (slug, 版本) → 内容；技能目录里没有的不在里面
    pinned: dict[SkillKey, SkillVersionOut]
    #: 没写版本的：slug → 最新的已发布版本；没有已发布版本的不在里面
    latest: dict[str, SkillVersionOut]

    def of(self, ref: SkillRefIn) -> SkillVersionOut:
        if ref.version is None:
            if (found := self.latest.get(ref.slug)) is None:
                raise InvalidReference(f"技能 {ref.slug} 没有已发布的版本", skill=ref.slug)
            return found
        if (found := self.pinned.get((ref.slug, ref.version))) is None:
            raise InvalidReference(f"技能 {ref.slug} v{ref.version} 不存在或未发布", skill=ref.slug)
        return found


@dataclass(frozen=True)
class ReferenceTarget:
    """按谁判：MCP 工具和模型按这个智能体的 Key（新建时还没有），知识库按权限主体。"""

    #: 新建时为空
    agent: Agent | None
    #: 权限主体：以人为权限 = 保存的人；以 Agent 为权限 = 它的数字员工（空 = 还没有数字员工）
    subject: UUID | None = None
    #: 不经接口的内部调用（种子数据）：不判知识库
    internal: bool = False

    @classmethod
    def creating(cls, auth_subject: str, principal: Principal | None) -> ReferenceTarget:
        # 以 Agent 为权限：数字员工随创建才建出来，还没有任何授权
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
    """一种引用的可选范围：只判**新增**的，沿用上一版本的不重判。不在范围里抛 InvalidReference，
    来源不可用抛 DependencyUnavailable。"""

    async def admit(
        self, spec: AgentSpecIn, previous: AgentSpecIn | None, target: ReferenceTarget
    ) -> None: ...


class SkillScope:
    """技能：没写版本就钉成当前最新；已下架的拒绝，已停用的不能新增，描述合计不超过预算。"""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def load(self, refs: Sequence[SkillRefIn]) -> _Skills | None:
        """→ 引用到的技能；没接技能应用返回 None（照 spec 投送，但不允许没钉死的版本）。"""
        directory = skill_directory(self._settings)
        if not directory.configured:
            missing = [r.slug for r in refs if r.version is None]
            if missing:
                raise InvalidReference(
                    "未接入技能目录（SKILL_BASE_URL），技能引用必须写明版本号", skills=missing
                )
            return None
        pinned = [(r.slug, r.version) for r in refs if r.version is not None]
        unpinned = [r.slug for r in refs if r.version is None]
        try:
            return _Skills(
                pinned=await directory.get_many(pinned) if pinned else {},
                latest=await directory.latest_many(unpinned) if unpinned else {},
            )
        except SkillServiceUnavailable as exc:
            # ★ 不能确认技能存在就写进快照，等于允许一份指向空气的配置进库
            raise DependencyUnavailable(f"技能目录暂时不可用，无法保存：{exc}") from exc

    def pin(
        self,
        refs: list[SkillRefIn],
        skills: _Skills | None,
        keep: set[SkillKey],
        *,
        owner: str,
    ) -> list[SkillRefIn]:
        if skills is None:  # 没接技能应用
            return refs
        budget = self._settings.skill_index_budget_chars
        out: list[SkillRefIn] = []
        total = 0
        for ref in refs:
            info = skills.of(ref)
            if info.status == "revoked":
                raise InvalidReference(
                    f"技能 {info.slug} v{info.version} 已被紧急下架，请移除",
                    skill=info.slug,
                    reason=info.status_reason or "",
                )
            if info.status == "disabled" and (info.slug, info.version) not in keep:
                # ★ 沿用（上一版本已引用）放行 —— 否则引用了停用技能的 agent
                #   再也改不了别的配置
                raise InvalidReference(
                    f"技能 {info.slug} v{info.version} 已停用，不能新增引用", skill=info.slug
                )
            total += len(info.description)
            out.append(SkillRefIn(slug=info.slug, version=info.version))
        if total > budget:
            raise InvalidReference(
                f"{owner} 挂的技能描述共 {total} 字符，超过上限 {budget}"
                " —— 描述常驻每一轮上下文，请精简或减少技能",
                total=total,
            )
        return out


class McpToolScope:
    """MCP 工具：问网关这个智能体的 Key 能用哪些；钉死时记下工具此刻的定义指纹。"""

    def __init__(self, settings: Settings, redis: RedisClient | None) -> None:
        self._settings = settings
        self._redis = redis

    async def load(self) -> McpCatalog:
        try:
            return await make_mcp_catalog(self._settings, self._redis)
        except CapabilityUnavailable as exc:
            raise DependencyUnavailable(f"MCP 网关暂时不可用，无法保存：{exc}") from exc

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
                raise InvalidReference(
                    f"MCP 服务 {server} 未在 MCP 网关注册或已停用", server=server
                )
            snap = catalog.snapshot(server)
            for tool in tools:
                found = snap.tool(tool)
                if found is None:
                    raise InvalidReference(f"MCP server {server} 上没有工具 {tool}", tool=tool)
                if not found.usable:
                    raise InvalidReference(
                        f"MCP 工具 {server}/{tool} 不可用：{'；'.join(found.issues)}", tool=tool
                    )
                out[f"mcp:{server}:{tool}"] = found.digest
        return out

    async def admit(
        self, spec: AgentSpecIn, previous: AgentSpecIn | None, target: ReferenceTarget
    ) -> None:
        """新加的 MCP 工具，这个智能体的 Key 要能用：公开服务的，或授给这把 Key 的。

        ★ 只校验**新加**的：旧版本已经选了的不重判 —— 授权被收回以后，连改提示词都
          保存不了就太过了；运行时会跳过并提示。
        ★ 新建的智能体还没有 Key：只能选公开服务。保存后在 MCP 网关给它的 Key 分配私有服务。
        ★ 与智能体的权限类型无关：Key 跟着智能体走。
        """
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

    @staticmethod
    def _used(spec: AgentSpecIn) -> set[tuple[str, str]]:
        """spec（含子智能体）引用的 MCP 工具：(服务, 线上名)。子智能体用同一把 Key。"""
        names = [*spec.tool_names, *(t for sub in spec.subagents for t in sub.tool_names)]
        return {p for name in names if (p := parse_tool_id(str(name))) is not None}


class ModelScope:
    """模型（主模型、压缩模型、子智能体的模型）：Key 分配了模型就是那些，
    还没分配就是平台上登记的全部。
    """

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def admit(
        self, spec: AgentSpecIn, previous: AgentSpecIn | None, target: ReferenceTarget
    ) -> None:
        """新选的或换了的模型（模型管理方案设计 7.2）：智能体的客户端 Key 已经
        分配了模型 → 新选的要在它的可用模型里；还没分配（新建、待分配、停用）→ 新选的要是平台上
        登记了的模型（分配之前它不能运行，Run 开始时会说清楚）。

        ★ 只校验**新选**的：旧版本已经选着的不重判 —— 模型被移出 Key 以后，连改提示词都保存不了
          就太过了；运行时会明确报出来。
        """
        added = sorted(self._used(spec) - (self._used(previous) if previous else set()))
        if not added:
            return
        agent = target.agent
        try:
            choices = await ModelManagement(self._settings).options(
                agent.agent_uuid if agent else None, agent.name if agent else ""
            )
        except ModelPlatformUnavailable as exc:
            raise DependencyUnavailable(f"模型管理平台暂时不可用，无法保存：{exc}") from exc
        allowed = {m.name for m in choices.models}
        where = "这个智能体的模型 Key 里" if choices.assigned else "模型管理平台上"
        denied = [m for m in added if m not in allowed]
        if denied:
            raise InvalidReference(
                f"{where}没有模型：{', '.join(denied)}，请换一个，或联系模型管理员",
                models=",".join(denied),
            )

    @staticmethod
    def _used(spec: AgentSpecIn) -> set[str]:
        """spec 用到的对话模型：主模型、压缩模型、子智能体的模型（沿用父 Run 的主体）。"""
        names = {spec.model.model, *(sub.model.model for sub in spec.subagents)}
        if spec.compaction.enabled and spec.compaction.summarizer_model:
            names.add(resolve_summarizer_model(spec.compaction.summarizer_model, spec.model.model))
        return names


class KnowledgeScope:
    """知识集：权限主体用得了的（里面至少有一个库它能读）。"""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def admit(
        self, spec: AgentSpecIn, previous: AgentSpecIn | None, target: ReferenceTarget
    ) -> None:
        """新选的知识集，权限主体必须用得了 —— 其中至少有一个库能读（同 MCP，MCP 方案设计 §5.4）。

        ★ 选了不是授权：运行时知识库按这一轮的 X-Auth-Uid 再判一次，用不了的知识集跳过并提示。
          这里先挡住「选了也用不了」的知识集。
        ★ 只查**新增**的：沿用旧版本已选的不重新判 —— 授权被收回以后，连改提示词都
          保存不了就太过了；运行时会跳过并提示。「使用者能读的全部」不用查。
        ★ 主体：以人为权限 = 保存的人；以 Agent 为权限 = 它的数字员工（target.subject 为空：
          还没有数字员工，新选的一律拒绝）。
        """
        if target.internal:
            return
        before = set(previous.knowledge.selected_set_ids()) if previous else set()
        added = [d for d in spec.knowledge.selected_set_ids() if d not in before]
        if not added:
            return
        if target.subject is None:
            raise InvalidReference(
                "以 Agent 为权限的 Agent 要先保存（建出数字员工），"
                "把知识库共享给数字员工后再选知识集",
                set_ids=",".join(added),
            )
        try:
            readable = await KnowledgeService(self._settings).readable(target.subject, added)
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


class ReferenceGuard:
    """保存时处理 spec（含子智能体）里的外部引用：全部钉死，新增的查可用范围。"""

    def __init__(self, settings: Settings, redis: RedisClient | None) -> None:
        self._skills = SkillScope(settings)
        self._mcp = McpToolScope(settings, redis)
        self._admission: tuple[ReferenceScope, ...] = (
            KnowledgeScope(settings),
            self._mcp,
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
        """钉死技能版本、记录 MCP 工具指纹（技能 / MCP 设计 §11）。

        ★ 主智能体和全部 SubAgent 的引用合在一起取一次，再各自核对；不按智能体、按技能逐个取。
        """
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
        return spec.model_copy(update={**resolved(spec, "主智能体"), "subagents": subs})
