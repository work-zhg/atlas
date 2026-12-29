from __future__ import annotations

from ..repo import FileWrite
from .model import Project

__all__ = ["HOME", "LARGE_FILES", "first_files"]

HOME = "首页.md"

LARGE_FILES = [
    "png",
    "jpg",
    "jpeg",
    "gif",
    "webp",
    "bmp",
    "psd",
    "ai",
    "sketch",
    "pdf",
    "doc",
    "docx",
    "xls",
    "xlsx",
    "ppt",
    "pptx",
    "mp3",
    "wav",
    "m4a",
    "mp4",
    "mov",
    "avi",
    "mkv",
    "webm",
    "zip",
    "rar",
    "7z",
    "gz",
    "tar",
]


def first_files(project: Project) -> list[FileWrite]:
    home = f"# {project.name}\n"
    if project.description:
        home += f"\n{project.description}\n"
    rules = "".join(f"*.{ext} filter=lfs diff=lfs merge=lfs -text\n" for ext in LARGE_FILES)
    return [FileWrite(HOME, home.encode()), FileWrite(".gitattributes", rules.encode())]
