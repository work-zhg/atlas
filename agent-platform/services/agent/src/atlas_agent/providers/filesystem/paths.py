from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from ...domain.workspace_layout import DATA_MOUNT, SPACE_DIR, SPACE_MOUNT, Area, WorkspaceLayout
from ...i18n import t

__all__ = ["FilePath", "PathEscape", "PathGate"]

_DATA = DATA_MOUNT.strip("/")
_SPACE = SPACE_MOUNT.strip("/")
_LEGACY_ROOTS = frozenset({"workspace", "skills"})


class PathEscape(ValueError):
    pass


@dataclass(frozen=True)
class FilePath:
    area: Area
    rel: str


def _normalize(parts: Iterable[str], original: str) -> list[str]:
    out: list[str] = []
    for part in parts:
        if part in ("", "."):
            continue
        if part == "..":
            if not out:
                raise PathEscape(t("file.escaped", original=repr(original)))
            out.pop()
            continue
        out.append(part)
    return out


class PathGate:
    def __init__(
        self, layout: WorkspaceLayout, skills: Iterable[tuple[str, int | str]] = ()
    ) -> None:
        self._layout = layout
        self._workspace = layout.workspace.split("/")
        self._roots: list[tuple[list[str], Area]] = [(self._workspace, Area.WORKSPACE)]
        self.admit(skills)

    def admit(self, skills: Iterable[tuple[str, int | str]]) -> None:
        self._roots += [(self._layout.skill(s, v).split("/"), Area.SKILLS) for s, v in skills]

    def resolve(self, path: str) -> FilePath:
        parts, area = self._resolve(path)
        if any(parts == root for root, _ in self._roots):
            raise PathEscape(t("file.notFolder", path=repr(path)))
        return FilePath(area, "/".join(parts))

    def resolve_prefix(self, prefix: str) -> FilePath:
        parts, area = self._resolve(prefix)
        trailing = (
            prefix.endswith("/")
            or not prefix.strip("/")
            or any(parts == root for root, _ in self._roots)
        )
        return FilePath(area, "/".join(parts) + ("/" if trailing else ""))

    def shown(self, rel: str) -> str:
        parts = rel.split("/")
        if parts[: len(self._workspace)] == self._workspace:
            return "/".join(parts[len(self._workspace) :])
        return self._layout.real(rel)

    def local(self, rel: str) -> str:
        parts = rel.split("/")
        for root, _ in self._roots:
            if parts[: len(root)] == root:
                return "/".join(parts[len(root) :])
        return rel

    def _mounted(self, rest: list[str]) -> bool:
        first = next((p for p in rest if p != ".."), None)
        return first is None or ".." in rest[:1] or self._layout.is_top_level(first)

    def _resolve(self, path: str) -> tuple[list[str], Area]:
        if "\x00" in path:
            raise PathEscape(t("file.nulInPath", path=repr(path)))
        raw = [p for p in path.split("/") if p not in ("", ".")]
        if path.startswith("/") and raw[:1] == [_SPACE] and self._layout.space is not None:
            parts = _normalize([SPACE_DIR, *raw[1:]], path)
        elif path.startswith("/") and raw[:1] == [_DATA] and self._mounted(raw[1:]):
            parts = _normalize(raw[1:], path)
        elif path.startswith("/") and raw[:1] and raw[0] in _LEGACY_ROOTS:
            raise PathEscape(
                t(
                    "file.oldPath",
                    path=repr(path),
                    workdir=self._layout.workdir,
                    data_mount=DATA_MOUNT,
                )
            )
        else:
            parts = self._workspace + _normalize(raw, path)
        for root, area in self._roots:
            if parts[: len(root)] == root:
                return parts, area
        raise PathEscape(t("file.outsideChat", path=repr(path), workdir=self._layout.workdir))
