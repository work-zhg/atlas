from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from atlas_engine.contracts.events import EventType

__all__ = ["SkillLoadTracker", "skill_slug_of"]

_SKILL_MD = re.compile(r"(?:^|/)skills/([a-z][a-z0-9-]{0,62})/[^/]+/SKILL\.md$")
_LEGACY_SKILL_MD = re.compile(r"^/?skills/([a-z][a-z0-9-]{0,62})/SKILL\.md$")
_PATH_KEYS = ("file_path", "path", "filePath")


def skill_slug_of(args: Any) -> str | None:
    if not isinstance(args, Mapping):
        return None
    for key in _PATH_KEYS:
        value = args.get(key)
        if isinstance(value, str) and (
            match := _SKILL_MD.search(value.strip()) or _LEGACY_SKILL_MD.match(value.strip())
        ):
            return match.group(1)
    return None


class SkillLoadTracker:
    def __init__(self, skills: Iterable[Any]) -> None:
        self._versions = {s.slug: s.version for s in skills}
        self._pending: dict[str, str] = {}
        self._reported: set[str] = set()

    def observe(
        self, kind: EventType, data: Mapping[str, Any]
    ) -> list[tuple[EventType, dict[str, Any]]]:
        if not self._versions:
            return []
        call_id = str(data.get("call_id") or "")
        if kind is EventType.TOOL_STARTED:
            slug = skill_slug_of(data.get("args"))
            if slug and slug in self._versions and call_id:
                self._pending[call_id] = slug
            return []
        if kind is EventType.TOOL_FAILED:
            self._pending.pop(call_id, None)
            return []
        if kind is EventType.TOOL_COMPLETED:
            slug = self._pending.pop(call_id, None)
            if slug is None or slug in self._reported:
                return []
            self._reported.add(slug)
            return [
                (
                    EventType.SKILL_LOADED,
                    {"slug": slug, "version": self._versions[slug], "call_id": call_id},
                )
            ]
        return []
