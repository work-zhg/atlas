from __future__ import annotations

import hashlib
from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass, field, replace
from typing import TYPE_CHECKING, Any

from atlas_engine.contracts.mcp_naming import tool_id

from ..capability.candidates import Candidates, SkillCandidate, ToolCandidate
from ..capability.selector import WHOLE_SERVICE_TOOLS, Pick

if TYPE_CHECKING:
    from ..db.models import DescriptionKind

__all__ = ["Answer", "Material", "Overlay"]


@dataclass(frozen=True)
class Answer:
    used: bool
    whole: bool = False
    picked: tuple[str, ...] = ()

    def dump(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def load(cls, raw: Mapping[str, Any]) -> Answer:
        return cls(bool(raw["used"]), bool(raw.get("whole")), tuple(raw.get("picked") or ()))


@dataclass(frozen=True)
class Material:
    kind: DescriptionKind
    target: str
    group: str
    name: str
    title: str
    description: str
    base: str = ""
    detail: Mapping[str, Any] = field(default_factory=dict)

    @property
    def told(self) -> str:
        return "\n".join(part for part in (self.description, self.base) if part)

    @property
    def digest(self) -> str:
        return hashlib.sha256(self.told.encode()).hexdigest()

    def saying(self, description: str) -> Material:
        return replace(self, description=description)

    def dump(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def load(cls, raw: Mapping[str, Any]) -> Material:
        return cls(**raw)

    def skill(self) -> SkillCandidate:
        return SkillCandidate(self.target, 0, self.told)

    def tool(self) -> ToolCandidate:
        return ToolCandidate(
            id=tool_id(self.group, self.name),
            server=self.group,
            title=self.title,
            name=self.name,
            about=self.told,
        )

    def grade(self, picks: Sequence[Pick]) -> Answer:
        alone = any(self._is(pick) for pick in picks if not pick.whole)
        whole = any(self._is(pick) for pick in picks if pick.whole)
        picked = tuple(pick.tools[0].title if pick.whole else pick.label for pick in picks)
        return Answer(alone or whole, whole and not alone, picked)

    def _is(self, pick: Pick) -> bool:
        if self.kind == "skill":
            return pick.skill is not None and pick.skill.slug == self.target
        if self.kind == "service":
            return any(tool.server == self.group for tool in pick.tools)
        return any(tool.server == self.group and tool.name == self.name for tool in pick.tools)


@dataclass(frozen=True)
class Overlay:
    company: Candidates

    def wearing(self, materials: Sequence[Material]) -> Candidates:
        skills = {s.slug: s for s in self.company.skills}
        for one in materials:
            if one.kind == "skill":
                known = skills.get(one.target)
                skills[one.target] = (
                    one.skill() if known is None else replace(known, about=one.told)
                )
        servers = {one.group for one in materials if one.kind == "tool"}
        tools = [tool for tool in self.company.tools if tool.server not in servers]
        tools.extend(one.tool() for one in materials if one.kind == "tool")
        purposes = {one.group: one.told for one in materials if one.kind == "service"}
        return replace(
            self.company,
            skills=tuple(skills[slug] for slug in sorted(skills)),
            tools=tuple(sorted(tools, key=lambda tool: (tool.server, tool.name))),
            purposes={**self.company.purposes, **purposes},
        )


def picked_whole(tools: int) -> bool:
    return 1 < tools <= WHOLE_SERVICE_TOOLS
