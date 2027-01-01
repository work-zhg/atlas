from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from typing import Any

__all__ = ["LoadedSet", "LoadedSkill"]


@dataclass(frozen=True)
class LoadedSkill:
    slug: str
    version: int
    body: bool = False


@dataclass(frozen=True)
class LoadedSet:
    tries: int = 0
    skills: tuple[LoadedSkill, ...] = ()
    tools: tuple[str, ...] = ()

    @classmethod
    def parse(cls, state: Any) -> LoadedSet:
        if not isinstance(state, Mapping):
            return cls()
        return cls(
            tries=int(state.get("tries") or 0),
            skills=tuple(
                LoadedSkill(str(s["slug"]), int(s["version"]), bool(s.get("body")))
                for s in state.get("skills") or ()
            ),
            tools=tuple(str(name) for name in state.get("tools") or ()),
        )

    def dump(self) -> dict[str, Any]:
        return {
            "tries": self.tries,
            "skills": [{"slug": s.slug, "version": s.version, "body": s.body} for s in self.skills],
            "tools": list(self.tools),
        }

    @property
    def empty(self) -> bool:
        return not self.skills and not self.tools

    def tried(self) -> LoadedSet:
        return replace(self, tries=self.tries + 1)

    def version_of(self, slug: str) -> int | None:
        return next((s.version for s in self.skills if s.slug == slug), None)

    def plus(self, skills: tuple[LoadedSkill, ...], tools: tuple[str, ...]) -> LoadedSet:
        return replace(self, skills=(*self.skills, *skills), tools=(*self.tools, *tools))

    def without(self, skills: set[str], tools: set[str]) -> LoadedSet:
        return replace(
            self,
            skills=tuple(s for s in self.skills if s.slug not in skills),
            tools=tuple(name for name in self.tools if name not in tools),
        )
