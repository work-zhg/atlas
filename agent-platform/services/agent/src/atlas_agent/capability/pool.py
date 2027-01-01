from __future__ import annotations

import asyncio
import logging
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Protocol

from atlas_engine.contracts import SkillRef
from atlas_engine.contracts.capability import SelectionResult
from atlas_engine.contracts.spec import SkillRefSpec
from atlas_engine.runtime.skill_events import skill_slugs_of
from atlas_engine.runtime.tools import estimate_text

from .candidates import Candidates, SkillCandidate, ToolCandidate, called, one_line
from .loaded import LoadedSet, LoadedSkill
from .selector import MAX_SKILLS, MAX_TOOLS, CapabilitySelector, Choice, Pick

if TYPE_CHECKING:
    from atlas_engine.contracts.messages import StoredMessage

__all__ = ["PoolLimits", "SegmentPool", "recently_used"]

logger = logging.getLogger(__name__)

_MAX_TRIES = 3
_SELECT = "select:"

_NOTHING = (
    "没有找到合适的技能或工具。如实告诉用户现在办不了这件事、缺什么，不要拿不相干的凑数；"
    "如果是说法太笼统，换一句更具体的再找一次。"
)
_LOADED_INTRO = (
    "## 为这段对话加载的技能\n\n"
    "下面是按用户要办的事加载的。做对应的事之前，先用 read_file 读它的 SKILL.md"
    "（limit=1000），照里面的步骤做；里面提到的参考文件和脚本用绝对路径。"
)


class Shelf(Protocol):
    async def place(self, skills: Sequence[tuple[str, int]]) -> dict[str, SkillRef]: ...

    async def body(self, ref: SkillRef) -> str | None: ...


@dataclass(frozen=True)
class PoolLimits:
    over_skills: int = 20
    over_tools: int = 30
    over_tokens: int = 20_000
    pick_tokens: int = 10_000
    body_tokens: int = 6_000
    context_tools: int = 50


@dataclass(frozen=True)
class _Added:
    skills: tuple[SkillCandidate, ...] = ()
    tools: tuple[ToolCandidate, ...] = ()
    already: tuple[str, ...] = ()

    @property
    def empty(self) -> bool:
        return not self.skills and not self.tools


def recently_used(history: Iterable[StoredMessage]) -> tuple[str, ...]:
    used: dict[str, None] = {}
    for message in history:
        for block in message.content if isinstance(message.content, list) else ():
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            for name in (str(block.get("name") or ""), *skill_slugs_of(block.get("input"))):
                used.pop(name, None)
                used[name] = None
    return tuple(used)


class SegmentPool:
    def __init__(
        self,
        candidates: Candidates,
        loaded: LoadedSet,
        *,
        selector: CapabilitySelector,
        shelf: Shelf,
        limits: PoolLimits | None = None,
        used: Sequence[str] = (),
    ) -> None:
        self._candidates = candidates
        self._selector = selector
        self._shelf = shelf
        self._limits = limits or PoolLimits()
        self._skills = {s.slug: s for s in candidates.skills}
        self._tools = {t.id: t for t in candidates.tools}
        self._called = {t.called: t for t in candidates.all_tools}
        self._owner = {t.id: s.slug for s in candidates.skills for t in s.tools}
        self._loaded = loaded.without(
            {s.slug for s in loaded.skills if s.slug not in self._skills},
            {name for name in loaded.tools if name not in self._tools},
        )
        self._gone = self._withdrawn(loaded)
        self._refs: dict[str, SkillRef] = {}
        self._bodies: dict[str, str] = {}
        self._found: dict[str, SelectionResult] = {}
        self._clock = len(used)
        self._used = {name: turn for turn, name in enumerate(used)}
        self._fresh: set[str] = set()
        self._prompt = ""
        self._lock = asyncio.Lock()

    @property
    def everything(self) -> bool:
        c, limits = self._candidates, self._limits
        return (
            len(c.skills) + len(c.fixed.skills) <= limits.over_skills
            and len(c.all_tools) + len(c.fixed.tools) <= limits.over_tools
            and c.tokens + c.fixed.tokens <= limits.over_tokens
        )

    @property
    def wants_selection(self) -> bool:
        return (
            self._candidates.size > 0
            and not self.everything
            and self._loaded.empty
            and self._loaded.tries < _MAX_TRIES
        )

    @property
    def size(self) -> int:
        return 0 if self.everything else self._candidates.size

    @property
    def tool_ids(self) -> tuple[str, ...]:
        return tuple(t.id for t in self._candidates.all_tools)

    @property
    def services(self) -> tuple[str, ...]:
        return tuple(s.service for s in self._candidates.skills if s.service is not None)

    @property
    def skills(self) -> tuple[SkillRefSpec, ...]:
        return tuple(SkillRefSpec(s.slug, s.version) for s in self._candidates.skills)

    async def restore(self) -> None:
        if self.everything:
            wanted = [(s.slug, s.version) for s in self._candidates.skills]
        else:
            wanted = [(s.slug, self._skills[s.slug].version) for s in self._loaded.skills]
        self._refs = await self._shelf.place(wanted)
        # 逐个：直接放正文的最多一两个，对象存储没有批量读
        for skill in self._loaded.skills:
            if skill.body and skill.slug in self._refs:
                await self._open(self._refs[skill.slug])
        self._make_room(())
        self._prompt = self._render()

    async def select(self, question: str) -> SelectionResult:
        async with self._lock:
            choice = await self._selector.choose(
                question, self._candidates, owned=self._candidates.fixed.about
            )
            added = await self._add(choice)
            if choice.sure and len(added.skills) == 1:
                await self._open_sure(added.skills[0])
            if added.empty:
                self._loaded = self._loaded.tried()
            self._prompt = self._render()
            return self._result(added, choice.via)

    async def search(self, need: str) -> SelectionResult:
        key = " ".join(need.split())
        async with self._lock:
            if (known := self._found.get(key)) is not None:
                return known
            if key.lower().startswith(_SELECT):
                choice = self._named(key[len(_SELECT) :])
            else:
                choice = await self._selector.choose(need, self._candidates, owned=self._owned())
            added = await self._add(choice)
            result = self._result(added, choice.via)
            self._found[key] = result
            return result

    async def claim(self, tool: str) -> SelectionResult:
        async with self._lock:
            choice = self._named(tool)
            result = self._result(await self._add(choice), choice.via)
        if self.hidden(tool):
            return replace(result, text=f"工具 {tool} 现在用不了，这次没有执行。换一种办法。")
        text = (
            f"工具 {tool} 刚才还没加载，所以这次没有执行。现在已经加载，"
            "请按工具列表里它完整的参数说明重新填写，再调用一次。"
        )
        return replace(result, text=f"{text}\n\n{result.text}")

    def hidden(self, tool: str) -> bool:
        found = self._called.get(tool)
        return found is not None and not self._shown(found)

    def touch(self, tool: str) -> None:
        if tool in self._called:
            self._clock += 1
            self._used[tool] = self._clock

    def prompt(self) -> str:
        return self._prompt

    def opened(self) -> list[dict[str, Any]]:
        return [
            {"slug": slug, "version": self._skills[slug].version}
            for slug in self._bodies
            if slug in self._fresh
        ]

    def _shown(self, tool: ToolCandidate) -> bool:
        slug = self._owner.get(tool.id)
        if slug is not None:
            return slug in self._refs and (
                self.everything or self._loaded.version_of(slug) is not None
            )
        return self.everything or tool.id in self._loaded.tools

    def _owned(self) -> tuple[str, ...]:
        loaded = (*(s.slug for s in self._loaded.skills), *map(called, self._loaded.tools))
        return (*self._candidates.fixed.about, *loaded)

    def _withdrawn(self, before: LoadedSet) -> tuple[str, ...]:
        fixed = self._candidates.fixed
        skills = (s.slug for s in before.skills)
        return (
            *(slug for slug in skills if slug not in self._skills and slug not in fixed.skills),
            *(called(t) for t in before.tools if t not in self._tools and t not in fixed.tools),
        )

    def _named(self, names: str) -> Choice:
        picks: list[Pick] = []
        servers = self._candidates.by_server()
        for name in (n.strip() for n in names.replace("，", ",").split(",")):
            if (skill := self._skills.get(name)) is not None:
                picks.append(Pick(skill.label, skill.about, skill=skill))
            elif (tool := self._called.get(name)) is not None:
                owner = self._skills.get(self._owner.get(tool.id, ""))
                tools = (tool,) if owner is None else ()
                picks.append(Pick(tool.called, tool.about, skill=owner, tools=tools))
            elif name in servers:
                picks.append(Pick(name, "", tools=tuple(servers[name]), whole=True))
        return Choice(tuple(picks), via="name")

    async def _add(self, choice: Choice) -> _Added:
        skills: list[SkillCandidate] = []
        tools: list[ToolCandidate] = []
        already: list[str] = []
        budget = self._limits.pick_tokens

        def added() -> bool:
            return bool(skills or tools)

        for pick in choice.picks:
            if pick.skill is not None:
                if self._loaded.version_of(pick.skill.slug) is not None:
                    already.append(pick.skill.slug)
                    continue
                if len(skills) == MAX_SKILLS or (added() and pick.skill.tokens > budget):
                    continue
                skills.append(pick.skill)
                budget -= pick.skill.tokens
                continue
            new = [t for t in pick.tools if t.id not in self._loaded.tools and t not in tools]
            already.extend(t.called for t in pick.tools if t.id in self._loaded.tools)
            for tool in new[: MAX_TOOLS - len(tools)]:
                if added() and tool.tokens > budget:
                    break
                tools.append(tool)
                budget -= tool.tokens
        placed = await self._shelf.place([(s.slug, s.version) for s in skills])
        self._refs.update(placed)
        skills = [s for s in skills if s.slug in placed]
        self._loaded = self._loaded.plus(
            tuple(LoadedSkill(s.slug, s.version) for s in skills), tuple(t.id for t in tools)
        )
        self._fresh = {*(s.slug for s in skills), *(t.id for t in tools)}
        self._make_room(self._fresh)
        return _Added(tuple(skills), tuple(tools), tuple(already))

    def _make_room(self, keep: Iterable[str]) -> None:
        if self.everything:
            return
        kept = set(keep)
        sizes = {s.slug: len(self._skills[s.slug].tools) for s in self._loaded.skills}
        sizes |= dict.fromkeys(self._loaded.tools, 1)
        over = len(self._candidates.fixed.tools) + sum(sizes.values()) - self._limits.context_tools
        out: set[str] = set()
        for name in sorted((n for n in sizes if n not in kept), key=self._last_used):
            if over <= 0:
                break
            if sizes[name]:
                out.add(name)
                over -= sizes[name]
        if out:
            logger.info(
                "上下文里的工具超过 %d 个，退回 %s", self._limits.context_tools, sorted(out)
            )
            self._loaded = self._loaded.without(out, out)

    def _last_used(self, name: str) -> int:
        skill = self._skills.get(name)
        names = (
            [self._tools[name].called]
            if skill is None
            else [skill.slug, *(t.called for t in skill.tools)]
        )
        return max((self._used.get(n, -1) for n in names), default=-1)

    async def _open_sure(self, skill: SkillCandidate) -> None:
        if not await self._open(self._refs[skill.slug]):
            return
        self._loaded = replace(
            self._loaded,
            skills=tuple(
                replace(s, body=True) if s.slug == skill.slug else s for s in self._loaded.skills
            ),
        )

    async def _open(self, ref: SkillRef) -> bool:
        body = await self._shelf.body(ref)
        if body is None or estimate_text(body) > self._limits.body_tokens:
            return False
        self._bodies[ref.name] = body
        return True

    def _render(self) -> str:
        parts = [] if self.everything else [self._candidates.directory()]
        slugs = self._skills if self.everything else [s.slug for s in self._loaded.skills]
        refs = [self._refs[slug] for slug in slugs if slug in self._refs]
        if refs:
            parts.append(_LOADED_INTRO)
            parts.append(
                "\n".join(
                    f"- **{ref.name}**：{ref.description}\n  SKILL.md 在 `{ref.path}`"
                    for ref in refs
                    if ref.name not in self._bodies
                )
            )
            parts.extend(
                f"### {ref.name}（正文如下，不用再读 `{ref.path}`）\n\n{self._bodies[ref.name]}"
                for ref in refs
                if ref.name in self._bodies
            )
        if self._gone:
            parts.append(
                "之前为这段对话加载过、现在已经用不了的，不要再调用：" + "、".join(self._gone)
            )
        return "\n\n".join(p for p in parts if p)

    def _result(self, added: _Added, via: str) -> SelectionResult:
        by_server: dict[str, list[ToolCandidate]] = {}
        for tool in added.tools:
            by_server.setdefault(tool.server, []).append(tool)
        event: dict[str, Any] = {
            "via": via,
            "skills": [
                {
                    "slug": s.slug,
                    "title": s.title or s.slug,
                    "version": s.version,
                    "tools": len(s.tools),
                }
                for s in added.skills
            ],
            "mcp": [
                {"server": server, "title": tools[0].title, "tools": len(tools)}
                for server, tools in by_server.items()
            ],
            "loaded": self._loaded.dump(),
        }
        if self._candidates.missing:
            event["missing"] = list(self._candidates.missing)
        return SelectionResult(self._told(added), event)

    def _told(self, added: _Added) -> str:
        have = f"这些已经加载过，直接用：{'、'.join(added.already)}。" if added.already else ""
        if added.empty:
            return have or _NOTHING
        lines = ["已经加载，现在就能用："]
        for skill in added.skills:
            ref = self._refs[skill.slug]
            lines.append(f"- 技能 {skill.slug}：{ref.description}")
            lines.append(f"  先用 read_file 读 `{ref.path}`（limit=1000），照里面的步骤做。")
            if skill.tools:
                lines.append(f"  它带来的工具：{'、'.join(t.called for t in skill.tools)}")
        lines.extend(f"- 工具 {t.called}：{one_line(t.about, 300)}" for t in added.tools)
        return "\n".join([*lines, *([have] if have else [])])
