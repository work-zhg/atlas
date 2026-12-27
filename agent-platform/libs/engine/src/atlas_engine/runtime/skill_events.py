from __future__ import annotations

import posixpath
import re
import shlex
from collections.abc import Iterable, Mapping
from typing import Any

from atlas_engine.contracts.events import EventType

__all__ = ["SkillLoadTracker", "skill_slugs_of"]

_SKILL_MD = re.compile(r"(?:^|/)skills/([a-z][a-z0-9-]{0,62})/[^/]+/SKILL\.md$")
_LEGACY_SKILL_MD = re.compile(r"^/?skills/([a-z][a-z0-9-]{0,62})/SKILL\.md$")
_PATH_KEYS = ("file_path", "path", "filePath")
_READERS = frozenset({"cat", "head", "tail", "less", "more", "sed", "nl", "bat", "awk"})
_OPERATORS = frozenset(";|&()<>\n")


def _slug_in_path(path: str) -> str | None:
    match = _SKILL_MD.search(path) or _LEGACY_SKILL_MD.match(path)
    return match.group(1) if match else None


def _paths_read_by(command: str) -> list[str]:
    lexer = shlex.shlex(command, posix=True, punctuation_chars=";|&()<>\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:
        return []
    paths: list[str] = []
    cwd = "/"
    words: list[str] = []
    for token in [*tokens, ";"]:
        if not set(token) <= _OPERATORS:
            words.append(token)
            continue
        if words[:1] == ["cd"] and len(words) == 2:
            cwd = posixpath.join(cwd, words[1])
        elif words and posixpath.basename(words[0]) in _READERS:
            paths.extend(posixpath.normpath(posixpath.join(cwd, word)) for word in words[1:])
        words = []
    return paths


def skill_slugs_of(args: Any) -> list[str]:
    if not isinstance(args, Mapping):
        return []
    paths = [value.strip() for key in _PATH_KEYS if isinstance(value := args.get(key), str)]
    if isinstance(command := args.get("command"), str):
        paths.extend(_paths_read_by(command))
    return list(dict.fromkeys(slug for path in paths if (slug := _slug_in_path(path))))


class SkillLoadTracker:
    def __init__(self, skills: Iterable[Any]) -> None:
        self._versions = {s.slug: s.version for s in skills}
        self._pending: dict[str, list[str]] = {}
        self._reported: set[str] = set()

    def observe(
        self, kind: EventType, data: Mapping[str, Any]
    ) -> list[tuple[EventType, dict[str, Any]]]:
        if not self._versions:
            return []
        call_id = str(data.get("call_id") or "")
        if kind is EventType.TOOL_STARTED:
            slugs = [s for s in skill_slugs_of(data.get("args")) if s in self._versions]
            if slugs and call_id:
                self._pending[call_id] = slugs
            return []
        if kind is EventType.TOOL_FAILED:
            self._pending.pop(call_id, None)
            return []
        if kind is EventType.TOOL_COMPLETED:
            slugs = [s for s in self._pending.pop(call_id, []) if s not in self._reported]
            self._reported.update(slugs)
            return [
                (
                    EventType.SKILL_LOADED,
                    {"slug": slug, "version": self._versions[slug], "call_id": call_id},
                )
                for slug in slugs
            ]
        return []
