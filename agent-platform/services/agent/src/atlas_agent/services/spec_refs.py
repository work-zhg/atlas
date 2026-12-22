"""保存 agent 时解析 spec 里的外部引用（技能 / MCP 设计 §7.2、§9、§11）。

  技能   version=None → 当前 latest；校验存在、未下架、停用不可新增；描述总长预算
  MCP    记录每个引用工具此刻的定义指纹 —— 运行时据此发现「定义变了」

★ 写进 agent_version.spec 的永远是确定的东西：钉死的版本号、保存那一刻的指纹。
  于是历史 run 可精确复现，技能 / 工具升级不会悄悄改变已有配置的含义。
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from atlas_engine.contracts.mcp_naming import parse_tool_id
from atlas_skill.schemas import SkillVersionOut

from ..errors import CapabilityUnavailable, DependencyUnavailable, InvalidReference
from ..providers.mcp import McpCatalog, make_mcp_catalog
from ..schemas.agent import AgentSpecIn, SkillRefIn, SubAgentSpecIn
from ..skills import SkillServiceUnavailable, skill_directory
from ..skills.directory import SkillKey

if TYPE_CHECKING:
    import redis.asyncio as aioredis

    from ..config import Settings

__all__ = ["resolve_spec_refs", "skill_keys"]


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


async def resolve_spec_refs(
    spec: AgentSpecIn,
    *,
    settings: Settings,
    redis: aioredis.Redis | None,
    previous: AgentSpecIn | None = None,
) -> AgentSpecIn:
    """★ 主智能体和全部 SubAgent 的引用合在一起取一次，再各自核对；不按智能体、按技能逐个取。"""
    agents = [spec, *spec.subagents]
    skills = await _load_skills([r for a in agents for r in a.skills], settings)
    tools = [t for a in agents for t in a.tool_names if parse_tool_id(t)]
    catalog = await _load_catalog(settings, redis) if tools else None
    keep = skill_keys(previous)

    def resolved(agent: AgentSpecIn | SubAgentSpecIn, owner: str) -> dict[str, Any]:
        return {
            "skills": _pin_skills(
                agent.skills, skills, keep, owner=owner, budget=settings.skill_index_budget_chars
            ),
            "mcp_tool_digests": _digests(agent.tool_names, catalog),
        }

    subs = [sub.model_copy(update=resolved(sub, sub.name)) for sub in spec.subagents]
    return spec.model_copy(update={**resolved(spec, "主智能体"), "subagents": subs})


async def _load_skills(refs: Sequence[SkillRefIn], settings: Settings) -> _Skills | None:
    """→ 引用到的技能；没接技能应用返回 None（照 spec 投送，但不允许没钉死的版本）。"""
    directory = skill_directory(settings)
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


async def _load_catalog(settings: Settings, redis: aioredis.Redis | None) -> McpCatalog:
    try:
        return await make_mcp_catalog(settings, redis)
    except CapabilityUnavailable as exc:
        raise DependencyUnavailable(f"MCP 网关暂时不可用，无法保存：{exc}") from exc


def _pin_skills(
    refs: list[SkillRefIn],
    skills: _Skills | None,
    keep: set[SkillKey],
    *,
    owner: str,
    budget: int,
) -> list[SkillRefIn]:
    if skills is None:  # 没接技能应用
        return refs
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


def _digests(tool_names: Iterable[str], catalog: McpCatalog | None) -> dict[str, str]:
    wanted: dict[str, list[str]] = {}
    for name in tool_names:
        if parsed := parse_tool_id(name):
            wanted.setdefault(parsed[0], []).append(parsed[1])
    if not wanted or catalog is None:
        return {}
    out: dict[str, str] = {}
    for server, tools in sorted(wanted.items()):
        if catalog.server(server) is None:
            raise InvalidReference(f"MCP 服务 {server} 未在 MCP 网关注册或已停用", server=server)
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
