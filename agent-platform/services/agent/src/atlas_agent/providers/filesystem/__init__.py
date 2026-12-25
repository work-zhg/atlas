from __future__ import annotations

from collections.abc import Iterable
from typing import Any
from uuid import UUID

from .listing import PreviewObject, WorkspaceListing
from .objects import STORAGE_ERRORS
from .paths import FilePath, PathEscape, PathGate
from .router import WorkspaceRouting
from .user_files import UserFiles
from .workspace import Workspace

__all__ = [
    "STORAGE_ERRORS",
    "FilePath",
    "PathEscape",
    "PathGate",
    "PreviewObject",
    "UserFiles",
    "Workspace",
    "WorkspaceListing",
    "WorkspaceRouting",
    "make_s3_client",
    "make_space_files",
    "make_user_files",
    "make_workspace",
]


def make_workspace(
    settings: Any,
    user_id: UUID | str,
    thread_id: UUID | str,
    workspace_dir: str,
    *,
    skills: Iterable[tuple[str, int | str]] = (),
    routing: WorkspaceRouting | None = None,
    space: str | None = None,
) -> Workspace | None:
    if not settings.workspace_configured:
        return None

    return Workspace(
        make_s3_client(settings),
        bucket=settings.oss_bucket,
        user_id=user_id,
        thread_id=thread_id,
        workspace_dir=workspace_dir,
        skills=skills,
        routing=routing,
        space=space,
    )


def make_user_files(
    settings: Any, user_id: UUID | str, *, routing: WorkspaceRouting | None = None
) -> UserFiles | None:
    fs = make_workspace(settings, user_id, user_id, "", routing=routing)
    return None if fs is None else UserFiles(fs)


def make_space_files(settings: Any, space: str) -> UserFiles | None:
    fs = make_workspace(settings, space, space, "", space=space)
    return None if fs is None else UserFiles(fs)


def make_s3_client(settings: Any) -> Any:
    from atlas_objectstore import make_s3_client as make

    return make(
        login=settings.oss_login,
        endpoint=settings.oss_endpoint,
        region=settings.oss_region,
        addressing_style=settings.oss_addressing_style,
    )
