from __future__ import annotations

import mimetypes
from collections.abc import Collection
from pathlib import PurePosixPath
from typing import Any

from pydantic import BaseModel, Field

from atlas_engine.contracts.calls import FileVersion, Outcome
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.filesystem import (
    EDIT_MAX_BYTES,
    NO_FILE,
    FilesystemProtocol,
    ReadResult,
    SearchResult,
    version_of,
)
from atlas_engine.contracts.permission import ToolEffect
from atlas_engine.contracts.tools import OnBreak, ToolResult, ToolSpec, current_call
from atlas_engine.kernel.emit import emit
from atlas_engine.kernel.tokens import chars_for
from atlas_engine.kernel.tools.paths import (
    EMPTY_CONTENT_WARNING,
    file_type_of,
    validate_path,
    with_line_numbers,
)

__all__ = ["FILE_TOOLS", "IMAGE_SEEN_ONCE_HINT", "FileTools"]

FILE_TOOLS: tuple[str, ...] = ("read_file", "write_file", "edit_file", "delete", "search")

IMAGE_SEEN_ONCE_HINT = (
    "[这张图只在你这一次回复时可见，下一步起换成路径占位：要用的位置、数值、判断现在就写进回复的文字里。"
    "之后要再看，用 inspect_screenshot 问，或 read_file 重新读]"
)

CHANGED_SINCE_READ = (
    "{path} 在你看过以后变了，这次没有执行。先用 read_file 读一遍现在的内容，再决定怎么改。"
)
NEVER_READ = (
    "已经有同名的文件 {path}，你还没有看过它，这次没有执行。先用 read_file 读一遍，再决定怎么做。"
)
JUST_CREATED = "{path} 刚刚被别人建出来了，这次没有执行。先用 read_file 读一遍，再决定怎么做。"
KEEPS_CHANGING = "{path} 一直有人在改，试了 {n} 次都没能写进去，这次没有执行。过一会儿再试。"
CANNOT_TELL = (
    "写 {path} 的时候中断了，之后又有别人改过它，不知道这次做没做成。先用 read_file 读一遍再决定。"
)
NOT_TEXT = "{path} 不是文本文件，不能按文字改。用 execute 处理它。"
NOT_VIEWABLE = "{path} 是{kind}文件（{mime}），不能直接看内容。需要里面的内容，用 execute 处理它。"

_KINDS = {"audio": "音频", "video": "视频"}
_EDIT_TRIES = 3
_READ_TOKEN_LIMIT = 20_000
_LIST_TOKEN_LIMIT = 20_000
_CHARS_PER_TOKEN = 4
_LIST_TRUNCATED = "... [results truncated, try being more specific with your parameters]"
_PDF = "application/pdf"

_READ_LINES = 100

NO_LINES_REQUESTED_WARNING = (
    "System reminder: no lines were read because `limit` was {limit}. The file was "
    "not inspected and may have contents; retry with `limit` >= 1 to read it."
)

DEFAULT_READ_OFFSET = 0
DEFAULT_READ_LIMIT = 100
READ_FILE_TRUNCATION_MSG = (
    "\n\n[Output was truncated due to size limits. "
    "The file content is very large. "
    "Consider reformatting the file to make it easier to navigate. "
    "For example, if this is JSON, use execute(command='jq . {file_path}') to "
    "pretty-print it with line breaks. "
    "For other formats, you can use appropriate formatting tools to split long lines.]"
)


class _ReadFileArgs(BaseModel):
    file_path: str = Field(
        description="Absolute path to the file to read. Must be absolute, not relative."
    )

    offset: int = Field(
        default=0,
        description=(
            "Line number to start reading from (0-indexed). Use for pagination of large files."
        ),
    )

    limit: int = Field(
        default=_READ_LINES,
        description="Maximum number of lines to read. Use for pagination of large files.",
    )


class _WriteFileArgs(BaseModel):
    file_path: str = Field(
        description=(
            "Absolute path where the file should be written. Must be absolute, not relative."
        )
    )

    content: str = Field(
        description="The text content to write to the file. This parameter is required."
    )


class _EditFileArgs(BaseModel):
    file_path: str = Field(
        description="Absolute path to the file to edit. Must be absolute, not relative."
    )

    old_string: str = Field(
        description=(
            "The exact text to find and replace. Must be unique in the file unless replace_all "
            "is True."
        )
    )

    new_string: str = Field(
        description="The text to replace old_string with. Must be different from old_string."
    )

    replace_all: bool = Field(
        default=False,
        description=(
            "If True, replace all occurrences of old_string. If False (default), old_string "
            "must be unique."
        ),
    )


class _DeleteArgs(BaseModel):
    file_path: str = Field(
        description="Absolute path to the file to delete. Must be absolute, not relative."
    )


SEARCH_TOOL_DESCRIPTION = """Lists files in the session workspace by path prefix and file name.

Usage:
- `prefix` narrows to a subtree (`"reports/"`); omit it to list the workspace root.
- `pattern` filters by file name (`"*.md"`). Use `**/` to recurse
  (`"**/*.csv"` finds every csv at any depth).
- Without `**`, only one level is listed and sub-directory names come back
  separately — object storage has no real directories, they are derived from keys.
- **This tool does not search file contents.** To find text inside files, use the
  execute tool with `grep`/`rg`.
- Results are capped; a note is appended when the cap is hit, narrow the prefix.
"""


class _SearchArgs(BaseModel):
    prefix: str = Field(
        default="", description="Path prefix to list under. Empty = workspace root."
    )
    pattern: str | None = Field(
        default=None,
        description="Optional file-name glob, e.g. '*.md'. Prefix with '**/' to recurse.",
    )


_READ_FILE_TOOL_DESCRIPTION_TEMPLATE = """Reads a file from the filesystem. Assume any path the user provides is valid; reading a missing file returns an error.

Usage:
- {first_line}. Use `offset`/`limit` to page through large files instead of reading them whole.
- Results are returned with line numbers starting at `offset` + 1 (1 by default), then two spaces, then the source line. Never include these line-number prefixes when editing.
- Lines over 5,000 characters are split with continuation markers (e.g. 5.1, 5.2); `limit` counts source lines, so continuation rows do not consume the budget.
- Speculatively batch multiple `read_file` calls in one response when several files may be useful.
- An empty file returns a system-reminder warning in place of contents.
- Large tool results may be offloaded to a file; the tool message gives the path. Read that path here, paging with `offset`/`limit`.
- Images (`.png`, `.jpg`, etc.) and PDFs are shown to you directly; other binary files are only described.
{multimodal_bullets}
- Always read a file before editing it."""  # noqa: E501

_IMAGE_PDF_PAGINATION_BULLET = (
    "- For images and PDFs, pagination via `offset`/`limit` is text-only - supply `file_path` only"
)

READ_FILE_TOOL_DESCRIPTION = _READ_FILE_TOOL_DESCRIPTION_TEMPLATE.format(
    first_line="By default, it reads up to 100 lines starting from the beginning of the file",
    multimodal_bullets=_IMAGE_PDF_PAGINATION_BULLET,
)


EDIT_FILE_TOOL_DESCRIPTION = """Performs exact string replacements in files.

Usage:
- Read the file before editing so that old_string matches its current content.
- Preserve the exact indentation from the read output, and never include line-number prefixes in old_string or new_string.
- Prefer editing an existing file over creating a new one.
- Only use emojis if the user explicitly requests it."""  # noqa: E501


WRITE_FILE_TOOL_DESCRIPTION = """Writes content to a file. Creates the file if it does not exist; replaces it entirely if it does.

Usage:
- Use this tool when you intend to create a new file or replace the whole file.
- An existing file must be read first: the write is refused if you have not seen its current version.
- Prefer to edit existing files (with the edit_file tool) over creating new ones when possible.
"""  # noqa: E501

DELETE_TOOL_DESCRIPTION = """Deletes a file or directory from the filesystem.

Usage:
- Permanently removes the file or directory at the given absolute path.
- A file must be read first: the deletion is refused if you have not seen its current version.
- Deleting a directory removes it and everything inside it, recursively. Prefer
  deleting a directory in one call over deleting each file individually.
- This cannot be undone, so only delete paths you are sure are no longer needed.
"""


def _remaining_lines_notice(read_result: ReadResult) -> str:
    start_line = read_result.start_line
    end_line = read_result.end_line
    next_offset = read_result.next_offset
    if start_line is None or end_line is None or next_offset is None:
        return ""

    total_lines = read_result.total_lines
    read_count = end_line - start_line + 1
    read_unit = "line" if read_count == 1 else "lines"
    if total_lines is None:
        return (
            f"\n\n[Read {read_count} {read_unit} (lines {start_line}-{end_line}). "
            f"More lines remain from offset {next_offset}.]"
        )
    if end_line >= total_lines:
        return ""

    remaining = total_lines - end_line
    remaining_unit = "line" if remaining == 1 else "lines"
    return (
        f"\n\n[Read {read_count} {read_unit} "
        f"(lines {start_line}-{end_line} of {total_lines} total). "
        f"{remaining} {remaining_unit} remaining from offset {next_offset}.]"
    )


def _clamped_offset_notice(offset: int) -> str:
    if offset >= 0:
        return ""
    return (
        f"\n\n[Requested offset {offset} is before the start of the file; "
        "read from line 1 instead.]"
    )


def _truncate_paginated_read(
    content: str,
    file_path: str,
    read_result: ReadResult,
    token_limit: int,
) -> str:
    notice = _remaining_lines_notice(read_result)
    threshold = chars_for(content, token_limit, ascii_chars=_CHARS_PER_TOKEN)
    if len(content) + len(notice) < threshold:
        return content + notice

    truncation_msg = READ_FILE_TRUNCATION_MSG.format(file_path=file_path)
    if read_result.start_line is not None and read_result.end_line is not None:
        rows = content.split("\n")
        position = 0
        boundaries: list[tuple[int, int]] = []
        for index, row in enumerate(rows):
            position += len(row)
            marker = row.lstrip().partition("  ")[0].partition(".")[0]
            source_line = int(marker)
            if source_line > read_result.end_line:
                break
            next_source_line = None
            if index + 1 < len(rows):
                next_marker = rows[index + 1].lstrip().partition("  ")[0].partition(".")[0]
                next_source_line = int(next_marker)
            if next_source_line != source_line:
                boundaries.append((position, source_line))
            position += 1

        for boundary, end_line in reversed(boundaries):
            adjusted_result = ReadResult(
                total_lines=read_result.total_lines,
                start_line=read_result.start_line,
                end_line=end_line,
                next_offset=end_line,
            )
            adjusted_notice = _remaining_lines_notice(adjusted_result)
            if boundary + len(truncation_msg) + len(adjusted_notice) <= threshold:
                return content[:boundary] + truncation_msg + adjusted_notice

    max_content_length = max(0, threshold - len(truncation_msg))
    return content[:max_content_length] + truncation_msg


class FileTools:
    def __init__(
        self,
        filesystem: FilesystemProtocol,
        *,
        names: Collection[str] = FILE_TOOLS,
        read_token_limit: int = _READ_TOKEN_LIMIT,
    ) -> None:
        self._fs = filesystem
        self._names = names
        self._read_limit = read_token_limit

    def specs(self) -> list[ToolSpec]:
        made = (
            ToolSpec(
                "read_file",
                READ_FILE_TOOL_DESCRIPTION,
                _ReadFileArgs,
                self.read,
                ToolEffect.READ,
                OnBreak.RERUN,
                timeout_s=60,
            ),
            self._changing("write_file", WRITE_FILE_TOOL_DESCRIPTION, _WriteFileArgs, self.write),
            self._changing("edit_file", EDIT_FILE_TOOL_DESCRIPTION, _EditFileArgs, self.edit),
            self._changing("delete", DELETE_TOOL_DESCRIPTION, _DeleteArgs, self.delete),
            ToolSpec(
                "search",
                SEARCH_TOOL_DESCRIPTION,
                _SearchArgs,
                self.search,
                ToolEffect.READ,
                OnBreak.RERUN,
                timeout_s=60,
            ),
        )
        return [spec for spec in made if spec.name in self._names]

    def _changing(
        self, name: str, description: str, parameters: type[BaseModel], call: Any
    ) -> ToolSpec:
        return ToolSpec(
            name,
            description,
            parameters,
            call,
            ToolEffect.WRITE,
            OnBreak.COMPARE,
            timeout_s=120,
            recover=self._recover,
        )

    async def read(self, file_path: str, offset: int = 0, limit: int = _READ_LINES) -> ToolResult:
        try:
            path = validate_path(file_path)
        except ValueError as exc:
            return _not_run(f"Error: {exc}")
        found = await self._fs.aread(path, offset=offset, limit=limit)
        if found.error:
            return ToolResult.failed(f"Error: {found.error}")
        if found.file_data is None:
            return ToolResult.failed(f"Error: no data returned for '{path}'")
        file = self._file(path, found.version)
        content = found.file_data["content"]
        if not content.strip():
            empty = not content and found.no_lines_requested
            text = (
                NO_LINES_REQUESTED_WARNING.format(limit=limit) if empty else EMPTY_CONTENT_WARNING
            )
            return ToolResult(text, file=None if empty else file)
        if found.file_data.get("encoding", "utf-8") == "base64":
            return ToolResult(_shown(path, content), file=file)
        numbered = with_line_numbers(content, found.start_line or max(offset, 0) + 1)
        text = _truncate_paginated_read(numbered, path, found, self._read_limit)
        return ToolResult(text + _clamped_offset_notice(offset), file=file)

    async def search(self, prefix: str = "", pattern: str | None = None) -> ToolResult:
        found = await self._fs.asearch(prefix, pattern=pattern)
        if found.error:
            return ToolResult.failed(f"Error: {found.error}")
        return ToolResult(_listed(found))

    async def write(self, file_path: str, content: str) -> ToolResult:
        try:
            path = validate_path(file_path)
        except ValueError as exc:
            return _not_run(f"Error: {exc}")
        now = await self._fs.aload(path)
        if now.error:
            return _not_run(f"Error: {now.error}")
        if now.version and (stale := self._stale(path, now.version)) is not None:
            return stale
        after = version_of(content)
        await self._begin(path, now.version, after)
        wrote = await self._fs.awrite(path, content, expect=now.version)
        if wrote.conflict:
            text = CHANGED_SINCE_READ if now.version else JUST_CREATED
            return _not_run(text.format(path=path))
        if wrote.error:
            return ToolResult.failed(wrote.error)
        return self._written(path, after, f"Updated file {path}", len(content.encode()))

    async def edit(
        self, file_path: str, old_string: str, new_string: str, replace_all: bool = False
    ) -> ToolResult:
        try:
            path = validate_path(file_path)
        except ValueError as exc:
            return _not_run(f"Error: {exc}")
        # 逐个：写之前有人改了，要重新读最新的一版再改
        for _ in range(_EDIT_TRIES):
            now = await self._fs.aload(path)
            if now.error:
                return _not_run(f"Error: {now.error}")
            if now.content is None:
                wrong = NOT_TEXT if now.version else "File '{path}' not found"
                return _not_run(wrong.format(path=path))
            if len(now.content.encode()) > EDIT_MAX_BYTES:
                return _not_run(
                    f"File '{path}' is over the {EDIT_MAX_BYTES}-byte edit limit (the whole file "
                    "must be rewritten). Use execute with sed instead."
                )
            updated, count, wrong = _replaced(
                now.content, path, old_string, new_string, replace_all=replace_all
            )
            if wrong:
                return _not_run(wrong)
            after = version_of(updated)
            await self._begin(path, now.version, after)
            wrote = await self._fs.awrite(path, updated, expect=now.version)
            if wrote.conflict:
                continue
            if wrote.error:
                return ToolResult.failed(wrote.error)
            said = f"Successfully replaced {count} instance(s) of the string in '{path}'"
            return self._written(path, after, said, len(updated.encode()))
        return _not_run(KEEPS_CHANGING.format(path=path, n=_EDIT_TRIES))

    async def delete(self, file_path: str) -> ToolResult:
        try:
            path = validate_path(file_path)
        except ValueError as exc:
            return _not_run(f"Error: {exc}")
        now = await self._fs.aload(path)
        if now.error:
            return _not_run(f"Error: {now.error}")
        folder = not now.version
        if not folder and (stale := self._stale(path, now.version)) is not None:
            return stale
        await self._begin(path, now.version, NO_FILE, folder=folder)
        gone = await self._fs.adelete(
            path, recursive=folder, expect=None if folder else now.version
        )
        if gone.conflict:
            return _not_run(CHANGED_SINCE_READ.format(path=path))
        if gone.error:
            return ToolResult.failed(gone.error)
        emit(EventType.FILE_DELETED, {"path": path})
        return ToolResult(f"Deleted {path}")

    async def _begin(self, path: str, before: str, after: str, *, folder: bool = False) -> None:
        if (call := current_call()) is not None:
            mark = {"path": path, "before": before, "after": after}
            await call.begin(mark | ({"folder": True} if folder else {}))

    async def _recover(self, args: dict[str, Any], mark: Any) -> ToolResult | None:
        path, before, after = (
            str((mark or {}).get(key) or "") for key in ("path", "before", "after")
        )
        if not path:
            return None
        if (mark or {}).get("folder"):
            left = await self._fs.asearch(f"{path.rstrip('/')}/")
            gone = not left.error and not left.keys and not left.common_prefixes
            return ToolResult(f"Deleted {path}") if gone else None
        found = await self._fs.aload(path)
        if found.error:
            return ToolResult(CANNOT_TELL.format(path=path), outcome=Outcome.UNKNOWN)
        now = found.version
        if now == after and now != before:
            if not after:
                return ToolResult(f"Deleted {path}")
            return ToolResult(f"Updated file {path}", file=self._file(path, after))
        if now == before:
            return None
        return ToolResult(CANNOT_TELL.format(path=path), outcome=Outcome.UNKNOWN)

    def _stale(self, path: str, version: str) -> ToolResult | None:
        call = current_call()
        seen = call.seen(self._fs.canonical(path)) if call is not None else version
        if seen == version:
            return None
        text = NEVER_READ if seen is None else CHANGED_SINCE_READ
        return _not_run(text.format(path=path))

    def _written(self, path: str, version: str, text: str, size: int) -> ToolResult:
        emit(EventType.FILE_WRITTEN, {"path": path, "size_bytes": size})
        return ToolResult(text, file=self._file(path, version))

    def _file(self, path: str, version: str) -> FileVersion | None:
        return FileVersion(self._fs.canonical(path), version) if version else None


def _not_run(text: str) -> ToolResult:
    return ToolResult(text, outcome=Outcome.NOT_RUN)


def _shown(path: str, data: str) -> str | list[dict[str, Any]]:
    mime = (
        mimetypes.guess_type("file" + PurePosixPath(path).suffix)[0] or "application/octet-stream"
    )
    kind = file_type_of(path)
    if kind == "image" or mime == _PDF:
        shape = "document" if mime == _PDF else "image"
        seen = {"type": "text", "text": IMAGE_SEEN_ONCE_HINT, "seen_once": True}
        return [{"type": shape, "media_type": mime, "data": data, "path": path}, seen]
    return NOT_VIEWABLE.format(path=path, kind=_KINDS.get(kind, "二进制"), mime=mime)


def _listed(found: SearchResult) -> str:
    paths = [*found.common_prefixes, *found.keys]
    if not paths:
        text = "No files found"
    else:
        total = sum(len(path) for path in paths)
        room = _LIST_TOKEN_LIMIT * _CHARS_PER_TOKEN
        if total > room:
            paths = [*paths[: len(paths) * room // total], _LIST_TRUNCATED]
        text = str(paths)
    if found.truncated:
        text += "\n\n[Results were capped. Narrow the prefix to see more.]"
    return text


def _replaced(
    content: str, path: str, old: str, new: str, *, replace_all: bool
) -> tuple[str, int, str]:
    if old == new:
        return "", 0, "old_string and new_string are the same; nothing to change."
    count = content.count(old) if old else 0
    if count == 0:
        return "", 0, f"String not found in '{path}': {old!r}. Read the file again before editing."
    if count > 1 and not replace_all:
        text = (
            f"String appears {count} times in '{path}'. "
            "Pass replace_all=true, or give a longer unique string."
        )
        return "", 0, text
    if replace_all:
        return content.replace(old, new), count, ""
    return content.replace(old, new, 1), 1, ""
