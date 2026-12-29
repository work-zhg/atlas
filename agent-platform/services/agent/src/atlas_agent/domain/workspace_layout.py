from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from uuid import UUID

from ..i18n import t

__all__ = [
    "DATA_MOUNT",
    "DEFAULT_WORKSPACE_DIR",
    "FILES_DIR",
    "HOME_CLAUDE",
    "SPACE_DIR",
    "SPACE_MOUNT",
    "WORKSPACE_DIR_MAX",
    "Area",
    "InvalidWorkspaceDir",
    "WorkspaceLayout",
    "app_space_prefix",
    "normalize_workspace_dir",
]

DATA_MOUNT = "/data"
SPACE_MOUNT = "/space"
SPACE_DIR = "space"
FILES_DIR = "files"
DEFAULT_WORKSPACE_DIR = "workspace"
HOME_CLAUDE = "home/.claude"
WORKSPACE_DIR_MAX = 512
_ATLAS_DIR = ".atlas"
_SKILLS_DIR = "skills"
_HOME_DIR = HOME_CLAUDE.split("/", 1)[0]
_TOP_LEVEL = frozenset({FILES_DIR, _SKILLS_DIR, _HOME_DIR})


def app_space_prefix(app: str, space_uuid: UUID | str) -> str:
    return f"{app}/{space_uuid}"


class InvalidWorkspaceDir(ValueError):
    pass


def normalize_workspace_dir(raw: str) -> str:
    if "\x00" in raw or "\\" in raw:
        raise InvalidWorkspaceDir(t("folder.badCharacters", raw=repr(raw)))
    parts = [p for p in raw.strip().split("/") if p.strip() not in ("", ".")]
    if not parts:
        raise InvalidWorkspaceDir(t("folder.notRoot"))
    for part in parts:
        if part == "..":
            raise InvalidWorkspaceDir(t("folder.noDots", raw=repr(raw)))
        if part.startswith("."):
            raise InvalidWorkspaceDir(t("folder.notHidden", raw=repr(raw)))
    out = "/".join(parts)
    if len(out) > WORKSPACE_DIR_MAX:
        raise InvalidWorkspaceDir(t("folder.tooLong", workspace_dir_max=WORKSPACE_DIR_MAX))
    return out


class Area(StrEnum):
    WORKSPACE = "workspace"
    SKILLS = "skills"


@dataclass(frozen=True)
class WorkspaceLayout:
    user_id: str
    thread_id: str
    workspace_dir: str
    space: str | None = None

    @classmethod
    def of(
        cls,
        user_id: UUID | str,
        thread_id: UUID | str,
        workspace_dir: str,
        *,
        space: str | None = None,
    ) -> WorkspaceLayout:
        return cls(str(user_id), str(thread_id), workspace_dir.strip("/"), space)

    @property
    def workspace(self) -> str:
        if self.space is not None:
            return SPACE_DIR
        return f"{FILES_DIR}/{self.workspace_dir}" if self.workspace_dir else FILES_DIR

    @property
    def atlas_dir(self) -> str:
        return f"{self.workspace}/{_ATLAS_DIR}/{self.thread_id}"

    @staticmethod
    def skill(slug: str, version: int | str) -> str:
        return f"skills/{slug}/{version}"

    @staticmethod
    def is_top_level(name: str) -> bool:
        return name in _TOP_LEVEL

    @property
    def user_prefix(self) -> str:
        return self.user_id

    def _in_space(self, rel: str) -> str | None:
        if self.space is None:
            return None
        if rel == SPACE_DIR:
            return ""
        return rel[len(SPACE_DIR) + 1 :] if rel.startswith(f"{SPACE_DIR}/") else None

    def key(self, rel: str) -> str:
        inner = self._in_space(rel)
        if inner is not None:
            return f"{self.space}/{inner}"
        return f"{self.user_id}/{rel}"

    def rel_of_key(self, key: str) -> str:
        if self.space is not None and key.startswith(f"{self.space}/"):
            return f"{SPACE_DIR}/{key[len(self.space) + 1 :]}"
        return key.removeprefix(f"{self.user_id}/")

    def real(self, rel: str) -> str:
        inner = self._in_space(rel)
        if inner is not None:
            return f"{SPACE_MOUNT}/{inner}" if inner else SPACE_MOUNT
        return self.data_path(rel)

    def rel_of_real(self, path: str) -> str:
        if self.space is not None and (path == SPACE_MOUNT or path.startswith(f"{SPACE_MOUNT}/")):
            return f"{SPACE_DIR}/{path[len(SPACE_MOUNT) + 1 :]}".rstrip("/")
        return path.removeprefix(f"{DATA_MOUNT}/")

    @staticmethod
    def data_path(rel: str) -> str:
        return f"{DATA_MOUNT}/{rel}" if rel else DATA_MOUNT

    @property
    def workdir(self) -> str:
        return self.real(self.workspace)
