from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import NotRequired, Protocol, runtime_checkable

from typing_extensions import TypedDict

__all__ = [
    "EDIT_MAX_BYTES",
    "SEARCH_MAX_KEYS",
    "DeleteResult",
    "EditResult",
    "FileData",
    "FilesystemProtocol",
    "ReadResult",
    "SearchResult",
    "WriteResult",
    "create_file_data",
    "file_data_to_string",
    "normalize_read_bounds",
    "slice_read_response",
]

logger = logging.getLogger(__name__)


class FileData(TypedDict):
    content: str

    encoding: str

    created_at: NotRequired[str]

    modified_at: NotRequired[str]


@dataclass
class ReadResult:
    error: str | None = None

    file_data: FileData | None = None

    total_lines: int | None = None

    start_line: int | None = None

    end_line: int | None = None

    next_offset: int | None = None

    no_lines_requested: bool = False

    def __post_init__(self) -> None:
        if (self.start_line is None) != (self.end_line is None):
            msg = "ReadResult.start_line and end_line must be set together or both left unset"
            raise ValueError(msg)
        if self.no_lines_requested and (
            self.error is not None
            or self.start_line is not None
            or self.next_offset is not None
            or self.total_lines is not None
        ):
            msg = (
                "ReadResult.no_lines_requested describes an uninspected window; "
                "it cannot be combined with error or pagination fields"
            )
            raise ValueError(msg)
        if self.next_offset is not None and self.start_line is None:
            msg = "ReadResult.next_offset requires start_line and end_line to be set"
            raise ValueError(msg)
        if self.total_lines is not None and self.start_line is None:
            msg = "ReadResult.total_lines requires start_line and end_line to be set"
            raise ValueError(msg)

        if self.start_line is not None and self.end_line is not None:
            if self.start_line < 1 or self.end_line < self.start_line:
                msg = (
                    "ReadResult window must satisfy 1 <= start_line <= end_line, "
                    f"got start_line={self.start_line}, end_line={self.end_line}"
                )
                raise ValueError(msg)
            if self.total_lines is not None and self.total_lines < self.end_line:
                msg = (
                    f"ReadResult.total_lines ({self.total_lines}) "
                    f"cannot be less than end_line ({self.end_line})"
                )
                raise ValueError(msg)
            if self.next_offset is not None and self.next_offset != self.end_line:
                msg = (
                    f"ReadResult.next_offset ({self.next_offset}) must equal end_line "
                    f"({self.end_line}), the 0-indexed line after the last shown"
                )
                raise ValueError(msg)


@dataclass
class WriteResult:
    error: str | None = None
    path: str | None = None


@dataclass
class EditResult:
    error: str | None = None
    path: str | None = None
    occurrences: int | None = None
    size_bytes: int | None = None


@dataclass
class DeleteResult:
    error: str | None = None
    path: str | None = None


EDIT_MAX_BYTES = 2 * 1024 * 1024

SEARCH_MAX_KEYS = 1000


@dataclass
class SearchResult:
    error: str | None = None
    keys: list[str] = field(default_factory=list)
    common_prefixes: list[str] = field(default_factory=list)
    truncated: bool = False


@runtime_checkable
class FilesystemProtocol(Protocol):
    def read(self, path: str, offset: int = 0, limit: int = 2000) -> ReadResult: ...

    async def aread(self, path: str, offset: int = 0, limit: int = 2000) -> ReadResult: ...

    def search(
        self,
        prefix: str,
        *,
        pattern: str | None = None,
        max_keys: int = SEARCH_MAX_KEYS,
    ) -> SearchResult: ...

    async def asearch(
        self,
        prefix: str,
        *,
        pattern: str | None = None,
        max_keys: int = SEARCH_MAX_KEYS,
    ) -> SearchResult: ...

    def write(self, path: str, content: str) -> WriteResult: ...

    async def awrite(self, path: str, content: str) -> WriteResult: ...

    def edit(
        self, path: str, old_string: str, new_string: str, *, replace_all: bool = False
    ) -> EditResult: ...

    async def aedit(
        self, path: str, old_string: str, new_string: str, *, replace_all: bool = False
    ) -> EditResult: ...

    def delete(self, path: str, *, recursive: bool = False) -> DeleteResult: ...

    async def adelete(self, path: str, *, recursive: bool = False) -> DeleteResult: ...


def _normalize_content(file_data: FileData) -> str:
    content: object = file_data["content"]
    if isinstance(content, list) and all(isinstance(line, str) for line in content):
        return "\n".join(content)
    if not isinstance(content, str):
        msg = (
            "File content must be a string or a legacy list of strings, "
            f"got {type(content).__name__}."
        )
        raise TypeError(msg)
    return content


def file_data_to_string(file_data: FileData) -> str:
    return _normalize_content(file_data)


def create_file_data(
    content: str,
    created_at: str | None = None,
    encoding: str = "utf-8",
) -> FileData:
    now = datetime.now(UTC).isoformat()

    return {
        "content": content,
        "encoding": encoding,
        "created_at": created_at or now,
        "modified_at": now,
    }


def _copy_file_data_with_content(file_data: FileData, content: str) -> FileData:
    sliced_fd = FileData(
        content=content,
        encoding=file_data.get("encoding", "utf-8"),
    )
    if "created_at" in file_data:
        sliced_fd["created_at"] = file_data["created_at"]
    if "modified_at" in file_data:
        sliced_fd["modified_at"] = file_data["modified_at"]
    return sliced_fd


def normalize_read_bounds(offset: int, limit: int) -> tuple[int, int]:
    normalized_offset, normalized_limit = max(int(offset), 0), max(int(limit), 0)
    if (normalized_offset, normalized_limit) != (offset, limit):
        logger.debug(
            "Clamped degenerate read window: offset %r -> %d, limit %r -> %d",
            offset,
            normalized_offset,
            limit,
            normalized_limit,
        )
    return normalized_offset, normalized_limit


def slice_read_response(
    file_data: FileData,
    offset: int,
    limit: int,
) -> ReadResult:
    content = file_data_to_string(file_data)
    offset, limit = normalize_read_bounds(offset, limit)

    if not content or content.strip() == "":
        return ReadResult(file_data=_copy_file_data_with_content(file_data, content))

    if limit == 0:
        return ReadResult(
            file_data=_copy_file_data_with_content(file_data, ""), no_lines_requested=True
        )

    lines = content.splitlines(keepends=True)
    start_idx = offset
    end_idx = min(start_idx + limit, len(lines))
    total_lines = len(lines)

    if start_idx >= total_lines:
        return ReadResult(error=f"Line offset {offset} exceeds file length ({total_lines} lines)")

    sliced = "".join(lines[start_idx:end_idx]).replace("\r\n", "\n").replace("\r", "\n")
    next_offset = end_idx if end_idx < total_lines else None
    return ReadResult(
        file_data=_copy_file_data_with_content(file_data, sliced),
        total_lines=total_lines,
        start_line=start_idx + 1,
        end_line=end_idx,
        next_offset=next_offset,
    )
