from __future__ import annotations

import os
import re
from pathlib import PurePosixPath
from typing import Literal

__all__ = [
    "EMPTY_CONTENT_WARNING",
    "FileType",
    "file_type_of",
    "safe_name",
    "validate_path",
    "with_line_numbers",
]

EMPTY_CONTENT_WARNING = "System reminder: File exists but has empty contents"

FileType = Literal["text", "image", "audio", "video", "file"]

_EXTENSION_TO_FILE_TYPE: dict[str, FileType] = {
    ".png": "image",
    ".jpeg": "image",
    ".jpg": "image",
    ".webp": "image",
    ".gif": "image",
    ".heic": "image",
    ".heif": "image",
    ".mp4": "video",
    ".mpeg": "video",
    ".mov": "video",
    ".avi": "video",
    ".flv": "video",
    ".mpg": "video",
    ".webm": "video",
    ".wmv": "video",
    ".3gpp": "video",
    ".wav": "audio",
    ".mp3": "audio",
    ".aiff": "audio",
    ".aac": "audio",
    ".ogg": "audio",
    ".flac": "audio",
    ".pdf": "file",
    ".ppt": "file",
    ".pptx": "file",
}

_MAX_LINE_LENGTH = 5_000


def safe_name(call_id: str) -> str:
    return call_id.replace(".", "_").replace("/", "_").replace("\\", "_")


def file_type_of(path: str) -> FileType:
    return _EXTENSION_TO_FILE_TYPE.get(PurePosixPath(path).suffix.lower(), "text")


def with_line_numbers(content: str | list[str], start_line: int = 1) -> str:
    if isinstance(content, str):
        lines = content.split("\n")
        if lines and lines[-1] == "":
            lines = lines[:-1]
    else:
        lines = content
    rows: list[tuple[str, str]] = []
    for number, line in enumerate(lines, start_line):
        pieces = [
            line[start : start + _MAX_LINE_LENGTH]
            for start in range(0, len(line), _MAX_LINE_LENGTH)
        ] or [line]
        for index, piece in enumerate(pieces):
            rows.append((str(number) if index == 0 else f"{number}.{index}", piece))
    width = max((len(marker) for marker, _ in rows), default=0)
    return "\n".join(f"{marker:>{width}}  {line}" for marker, line in rows)


def validate_path(path: str) -> str:
    parts = PurePosixPath(path.replace("\\", "/")).parts
    if ".." in parts or path.startswith("~"):
        raise ValueError(f"Path traversal not allowed: {path}")
    if re.match(r"^[a-zA-Z]:", path):
        raise ValueError(
            f"Windows absolute paths are not supported: {path}. "
            "Please use virtual paths starting with / (e.g., /workspace/file.txt)"
        )
    normalized = os.path.normpath(path).replace("\\", "/")
    return normalized if normalized.startswith("/") else f"/{normalized}"
