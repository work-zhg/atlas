# ruff: noqa: E501

import mimetypes
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any, Final, Literal, cast

import wcmatch.glob as wcglob
from langchain.agents.middleware.types import (
    AgentMiddleware,
    AgentState,
    ContextT,
    ModelRequest,
    ModelResponse,
    ResponseT,
)
from langchain.tools import ToolRuntime
from langchain_core.messages import AIMessage, AnyMessage, HumanMessage, ToolMessage
from langchain_core.messages.content import ContentBlock
from langchain_core.tools import BaseTool, StructuredTool
from langgraph.types import Command
from pydantic import BaseModel, Field

from atlas_engine.contracts import (
    DeleteResult,
    EditResult,
    FilesystemProtocol,
    ReadResult,
    WriteResult,
)
from atlas_engine.kernel.context.images import IMAGE_SEEN_ONCE_HINT
from atlas_engine.kernel.middleware._fs_utils import (
    _EXTENSION_TO_FILE_TYPE,
    _GLOB_WILDCARD_CHARS,
    FileType,
    _get_file_type,
    _glob_anchor,
    _paths_overlap,
    check_empty_content,
    format_content_with_line_numbers,
    truncate_if_too_long,
    validate_path,
)
from atlas_engine.kernel.middleware._utils import append_to_system_message
from atlas_engine.kernel.tokens import chars_for

try:
    from langchain_openai import AzureChatOpenAI as _AzureChatOpenAI
    from langchain_openai import ChatOpenAI as _ChatOpenAI
except ImportError:
    _OPENAI_FILE_MODEL_TYPES: tuple[type[Any], ...] = ()
else:
    _OPENAI_FILE_MODEL_TYPES = (_AzureChatOpenAI, _ChatOpenAI)

try:
    from langchain_google_genai import ChatGoogleGenerativeAI as _ChatGoogleGenerativeAI
except ImportError:
    _GOOGLE_FILE_MODEL_TYPES: tuple[type[Any], ...] = ()
else:
    _GOOGLE_FILE_MODEL_TYPES = (_ChatGoogleGenerativeAI,)

if TYPE_CHECKING:
    from langchain.chat_models import BaseChatModel

_FS_WCMATCH_FLAGS = wcglob.BRACE | wcglob.GLOBSTAR

FilesystemOperation = Literal["read", "write"]

_READ_FILE_MEDIA_RESULT: Final = "read_file_media_result"

_MULTIMODAL_BLOCK_TYPES: Final = frozenset(_EXTENSION_TO_FILE_TYPE.values())

_PDF_MIME_TYPE: Final = "application/pdf"


def _emit_file_event(kind: Literal["file.written", "file.deleted"], path: str, size_bytes: int | None = None) -> None:
    size = {} if size_bytes is None else {"size_bytes": size_bytes}
    try:
        from langgraph.config import get_stream_writer

        get_stream_writer()({"kind": kind, "path": path, **size})
    except Exception:  # noqa: BLE001
        return


def _is_read_file_media_result(message: AnyMessage) -> bool:
    return isinstance(message, HumanMessage) and message.additional_kwargs.get(_READ_FILE_MEDIA_RESULT) is True


def _move_media_results_after_tool_results(messages: list[AnyMessage]) -> list[AnyMessage]:
    reordered: list[AnyMessage] = []
    i = 0
    while i < len(messages):
        message = messages[i]
        reordered.append(message)
        i += 1
        if not isinstance(message, AIMessage) or not message.tool_calls:
            continue

        batch: list[AnyMessage] = []
        while i < len(messages):
            next_message = messages[i]
            if isinstance(next_message, ToolMessage) or _is_read_file_media_result(next_message):
                batch.append(next_message)
                i += 1
                continue
            break
        if batch:
            reordered.extend(message for message in batch if isinstance(message, ToolMessage))
            reordered.extend(message for message in batch if _is_read_file_media_result(message))
    return reordered


_PROFILE_FIELD_BY_BLOCK_TYPE: Final = {"image": "image_inputs", "audio": "audio_inputs", "video": "video_inputs", "file": "pdf_inputs"}

_TOOL_MESSAGE_FIELD_BY_BLOCK_TYPE: Final = {"image": "image_tool_message", "file": "pdf_tool_message"}

def _model_tolerates_non_pdf_files(model: "BaseChatModel | None") -> bool:
    return isinstance(model, _OPENAI_FILE_MODEL_TYPES + _GOOGLE_FILE_MODEL_TYPES)


def _multimodal_block_supported(
    block: ContentBlock,
    *,
    profile: Mapping[str, Any],
    tolerates_non_pdf_files: bool,
    in_tool_message: bool,
) -> bool:
    block_type = block["type"]
    if block_type == "file" and "base64" not in block:
        return True
    if block_type == "file" and block.get("mime_type") != _PDF_MIME_TYPE:
        return tolerates_non_pdf_files

    field = _PROFILE_FIELD_BY_BLOCK_TYPE.get(block_type)
    if field is None:
        return True
    if in_tool_message:
        tool_field = _TOOL_MESSAGE_FIELD_BY_BLOCK_TYPE.get(block_type)
        if tool_field and profile.get(tool_field) is False:
            return False
    return profile.get(field) is not False


def _unsupported_multimodal_placeholder(block: ContentBlock, message: AnyMessage) -> ContentBlock:
    mime_type = block.get("mime_type", "unknown")
    path = message.additional_kwargs.get("read_file_path", "the requested file")
    return cast(
        "ContentBlock",
        {
            "type": "text",
            "text": f"[read_file: {path} was not attached because this model does not support {block['type']} content ({mime_type}).]",
        },
    )


def _scrub_message_multimodal_content(message: AnyMessage, *, profile: Mapping[str, Any], tolerates_non_pdf_files: bool) -> AnyMessage:
    if not isinstance(message, (ToolMessage, HumanMessage)):
        return message

    in_tool_message = isinstance(message, ToolMessage)
    blocks = message.content_blocks
    new_blocks = [
        block
        if block["type"] not in _MULTIMODAL_BLOCK_TYPES
        or _multimodal_block_supported(block, profile=profile, tolerates_non_pdf_files=tolerates_non_pdf_files, in_tool_message=in_tool_message)
        else _unsupported_multimodal_placeholder(block, message)
        for block in blocks
    ]
    if new_blocks == blocks:
        return message
    new_blocks = [block for block in new_blocks if block.get("text") != IMAGE_SEEN_ONCE_HINT]
    return message.model_copy(update={"content": new_blocks})


def _scrub_unsupported_multimodal_content(messages: list[AnyMessage], model: "BaseChatModel | None") -> list[AnyMessage]:
    profile = model.profile if model is not None else None
    if not isinstance(profile, dict):
        profile = {}
    tolerates_non_pdf_files = _model_tolerates_non_pdf_files(model)
    return [_scrub_message_multimodal_content(message, profile=profile, tolerates_non_pdf_files=tolerates_non_pdf_files) for message in messages]


def _get_read_file_type(path: str) -> FileType:
    file_type = _get_file_type(path)
    return file_type


@dataclass
class FilesystemPermission:
    operations: list[FilesystemOperation]
    paths: list[str]
    mode: Literal["allow", "deny"] = "allow"

    def __post_init__(self) -> None:
        if self.mode not in ("allow", "deny"):
            msg = f"Permission mode must be 'allow' or 'deny': {self.mode!r}"
            raise ValueError(msg)
        for path in self.paths:
            if not path.startswith("/"):
                msg = f"Permission path must start with '/': {path!r}"
                raise ValueError(msg)
            parts = PurePosixPath(path.replace("\\", "/")).parts
            if ".." in parts:
                msg = f"Permission path must not contain '..': {path!r}"
                raise ValueError(msg)
            if "~" in parts:
                msg = f"Permission path must not contain '~': {path!r}"
                raise NotImplementedError(msg)


def _check_fs_permission(
    rules: list[FilesystemPermission],
    operation: FilesystemOperation,
    path: str,
) -> Literal["allow", "deny"]:
    for rule in rules:
        if operation not in rule.operations:
            continue
        if any(wcglob.globmatch(path, pattern, flags=_FS_WCMATCH_FLAGS) for pattern in rule.paths):
            return rule.mode
    return "allow"


def _wildcard_delete_overlap(pattern: str, anchor: str, target: str) -> bool:
    if anchor == "/":
        return True
    if wcglob.globmatch(target, pattern, flags=_FS_WCMATCH_FLAGS):
        return True
    if PurePosixPath(anchor).is_relative_to(PurePosixPath(target)):
        return True
    if not PurePosixPath(target).is_relative_to(PurePosixPath(anchor)):
        return False
    anchor_parts = PurePosixPath(anchor).parts
    pattern_parts = PurePosixPath(pattern).parts
    suffix = pattern_parts[len(anchor_parts) :]
    if len(suffix) != 1 or "**" in suffix[0]:
        return True
    target_parts = PurePosixPath(target).parts
    return any(
        wcglob.globmatch(
            str(PurePosixPath(*target_parts[:depth])),
            pattern,
            flags=_FS_WCMATCH_FLAGS,
        )
        for depth in range(len(anchor_parts), len(target_parts))
    )


def _delete_target_may_have_descendants(
    filesystem: Any, target: str, *, permissions_configured: bool
) -> bool:
    if not permissions_configured:
        return False
    try:
        result = filesystem.search(target.lstrip("/"), max_keys=2)
    except (NotImplementedError, AttributeError):
        return True
    if result.error is not None:
        return True
    others = [k for k in result.keys if k.rstrip("/") != target.lstrip("/").rstrip("/")]
    return bool(others or result.common_prefixes)


async def _adelete_target_may_have_descendants(
    filesystem: Any, target: str, *, permissions_configured: bool
) -> bool:
    if not permissions_configured:
        return False
    try:
        result = await filesystem.asearch(target.lstrip("/"), max_keys=2)
    except (NotImplementedError, AttributeError):
        return True
    if result.error is not None:
        return True
    others = [k for k in result.keys if k.rstrip("/") != target.lstrip("/").rstrip("/")]
    return bool(others or result.common_prefixes)


def _find_delete_deny_patterns_for_leaf(rules: list[FilesystemPermission], target: str) -> list[str]:
    for rule in rules:
        if "write" not in rule.operations:
            continue
        matched = [pattern for pattern in rule.paths if wcglob.globmatch(target, pattern, flags=_FS_WCMATCH_FLAGS)]
        if not matched:
            continue
        return matched if rule.mode == "deny" else []
    return []


def _find_delete_deny_patterns(
    rules: list[FilesystemPermission],
    target: str,
    *,
    has_descendants: bool = True,
) -> list[str]:
    if not has_descendants:
        return _find_delete_deny_patterns_for_leaf(rules, target)

    denying: list[str] = []
    seen: set[str] = set()
    for rule in rules:
        if rule.mode != "deny" or "write" not in rule.operations:
            continue
        for pattern in rule.paths:
            if pattern in seen:
                continue
            anchor = _glob_anchor(pattern)
            if any(c in _GLOB_WILDCARD_CHARS for c in pattern):
                overlaps = _wildcard_delete_overlap(pattern, anchor, target)
            else:
                overlaps = _paths_overlap(target, anchor)
            if overlaps:
                seen.add(pattern)
                denying.append(pattern)
    return denying


def _format_file_paths(paths: list[str]) -> str:
    if not paths:
        return "No files found"
    return str(truncate_if_too_long(paths))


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
        return f"\n\n[Read {read_count} {read_unit} (lines {start_line}-{end_line}). More lines remain from offset {next_offset}.]"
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
    return f"\n\n[Requested offset {offset} is before the start of the file; read from line 1 instead.]"


EMPTY_CONTENT_WARNING = "System reminder: File exists but has empty contents"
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
    "For example, if this is JSON, use execute(command='jq . {file_path}') to pretty-print it with line breaks. "
    "For other formats, you can use appropriate formatting tools to split long lines.]"
)

NUM_CHARS_PER_TOKEN = 4


def _page_chars(content: str, token_limit: int) -> int:
    return chars_for(content, token_limit, ascii_chars=NUM_CHARS_PER_TOKEN)


def _truncate_paginated_read(
    content: str,
    file_path: str,
    read_result: ReadResult,
    token_limit: int | None,
) -> str:
    notice = _remaining_lines_notice(read_result)
    threshold = _page_chars(content, token_limit) if token_limit else None
    if threshold is None or len(content) + len(notice) < threshold:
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


class ReadFileSchema(BaseModel):
    file_path: str = Field(description="Absolute path to the file to read. Must be absolute, not relative.")

    offset: int = Field(
        default=DEFAULT_READ_OFFSET,
        description="Line number to start reading from (0-indexed). Use for pagination of large files.",
    )

    limit: int = Field(
        default=DEFAULT_READ_LIMIT,
        description="Maximum number of lines to read. Use for pagination of large files.",
    )


class WriteFileSchema(BaseModel):
    file_path: str = Field(description="Absolute path where the file should be written. Must be absolute, not relative.")

    content: str = Field(description="The text content to write to the file. This parameter is required.")


class EditFileSchema(BaseModel):
    file_path: str = Field(description="Absolute path to the file to edit. Must be absolute, not relative.")

    old_string: str = Field(description="The exact text to find and replace. Must be unique in the file unless replace_all is True.")

    new_string: str = Field(description="The text to replace old_string with. Must be different from old_string.")

    replace_all: bool = Field(
        default=False,
        description="If True, replace all occurrences of old_string. If False (default), old_string must be unique.",
    )


class DeleteSchema(BaseModel):
    file_path: str = Field(description="Absolute path to the file to delete. Must be absolute, not relative.")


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


class SearchSchema(BaseModel):
    prefix: str = Field(default="", description="Path prefix to list under. Empty = workspace root.")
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
- Images (`.png`, `.jpg`, etc.), audio, video, and PDFs return multimodal content blocks ().
{multimodal_bullets}
- Always read a file before editing it."""

_IMAGE_PDF_PAGINATION_BULLET = "- For images and PDFs, pagination via `offset`/`limit` is text-only - supply `file_path` only"

READ_FILE_TOOL_DESCRIPTION = _READ_FILE_TOOL_DESCRIPTION_TEMPLATE.format(
    first_line="By default, it reads up to 100 lines starting from the beginning of the file",
    multimodal_bullets=_IMAGE_PDF_PAGINATION_BULLET,
)


EDIT_FILE_TOOL_DESCRIPTION = """Performs exact string replacements in files.

Usage:
- You must read the file before editing; this tool errors otherwise.
- Preserve the exact indentation from the read output, and never include line-number prefixes in old_string or new_string.
- Prefer editing an existing file over creating a new one.
- Only use emojis if the user explicitly requests it."""


WRITE_FILE_TOOL_DESCRIPTION = """Writes content to a file. Creates the file if it does not exist; replaces it entirely if it does.

Usage:
- Use this tool when you intend to create a new file or replace the whole file. You do not need to read the file first.
- Prefer to edit existing files (with the edit_file tool) over creating new ones when possible.
"""

DELETE_TOOL_DESCRIPTION = """Deletes a file or directory from the filesystem.

Usage:
- Permanently removes the file or directory at the given absolute path.
- Deleting a directory removes it and everything inside it, recursively. Prefer
  deleting a directory in one call over deleting each file individually.
- This cannot be undone, so only delete paths you are sure are no longer needed.
"""


FsToolName = Literal["read_file", "write_file", "edit_file", "delete", "search"]

_FS_TOOL_ORDER: tuple[str, ...] = ("read_file", "write_file", "edit_file", "delete", "search")
_ALL_FS_TOOL_NAMES: frozenset[str] = frozenset(_FS_TOOL_ORDER)


def _supports_delete(filesystem: object) -> bool:
    return callable(getattr(filesystem, "delete", None))


class FilesystemMiddleware(AgentMiddleware[AgentState, ContextT, ResponseT]):
    def __init__(
        self,
        *,
        filesystem: Any = None,
        system_prompt: str | None = None,
        read_token_limit: int | None = 20000,
        tools: list[FsToolName] | Literal["all"] | None = None,
        _permissions: list[FilesystemPermission] | None = None,
    ) -> None:
        if filesystem is None or (isinstance(tools, list) and tools == []):
            tools = []
        elif isinstance(tools, list) and "read_file" not in tools:
            msg = "read_file must be included in tools; it is required by FilesystemMiddleware"
            raise ValueError(msg)
        self.filesystem = filesystem
        if self.filesystem is not None and callable(self.filesystem) and not isinstance(self.filesystem, FilesystemProtocol):
            msg = "filesystem must be a FilesystemProtocol instance, not a factory"
            raise TypeError(msg)

        self._custom_system_prompt = system_prompt
        self._read_token_limit = read_token_limit
        if isinstance(tools, list):
            self._enabled_tools: frozenset[str] | None = frozenset(tools)
        elif tools == "all":
            self._enabled_tools = frozenset(_ALL_FS_TOOL_NAMES)
        else:
            self._enabled_tools = None
        self._permissions = list(_permissions or [])

        tool_factories: tuple[tuple[str, Callable[[], BaseTool]], ...] = (
            ("read_file", self._create_read_file_tool),
            ("write_file", self._create_write_file_tool),
            ("edit_file", self._create_edit_file_tool),
            ("delete", self._create_delete_tool),
            ("search", self._create_search_tool),
        )
        self.tools = [factory() for name, factory in tool_factories if self._enabled_tools is None or name in self._enabled_tools]

    def _create_search_tool(self) -> BaseTool:
        tool_description = SEARCH_TOOL_DESCRIPTION

        def _shape(result: Any, tool_call_id: str | None) -> ToolMessage:
            if result.error:
                return ToolMessage(
                    content=f"Error: {result.error}",
                    name="search",
                    tool_call_id=tool_call_id,
                    status="error",
                )
            allowed = [
                p
                for p in result.keys
                if _check_fs_permission(self._permissions, "read", validate_path(f"/{p}")) != "deny"
            ]
            lines = [*result.common_prefixes, *allowed]
            content = _format_file_paths(lines)
            if result.truncated:
                content = f"{content}\n\n[Results were capped. Narrow the prefix to see more.]"
            return ToolMessage(content=content, name="search", tool_call_id=tool_call_id)

        def sync_search(
            runtime: ToolRuntime[None, AgentState],
            prefix: str = "",
            pattern: str | None = None,
        ) -> ToolMessage:
            return _shape(self.filesystem.search(prefix, pattern=pattern), runtime.tool_call_id)

        async def async_search(
            runtime: ToolRuntime[None, AgentState],
            prefix: str = "",
            pattern: str | None = None,
        ) -> ToolMessage:
            return _shape(await self.filesystem.asearch(prefix, pattern=pattern), runtime.tool_call_id)

        return StructuredTool.from_function(
            name="search",
            description=tool_description,
            func=sync_search,
            coroutine=async_search,
            infer_schema=False,
            args_schema=SearchSchema,
        )


    def _create_read_file_tool(self) -> BaseTool:  # noqa: C901
        tool_description = READ_FILE_TOOL_DESCRIPTION
        args_schema = ReadFileSchema
        token_limit = self._read_token_limit

        def _truncate(content: str, file_path: str, *, line_limit: int | None = None) -> str:
            if line_limit is not None:
                lines = content.splitlines(keepends=True)
                if len(lines) > line_limit:
                    content = "".join(lines[:line_limit])

            if token_limit and len(content) >= (page := _page_chars(content, token_limit)):
                truncation_msg = READ_FILE_TRUNCATION_MSG.format(file_path=file_path)
                max_content_length = page - len(truncation_msg)
                content = content[:max_content_length] + truncation_msg

            return content

        def _handle_read_result(
            read_result: ReadResult,
            validated_path: str,
            tool_call_id: str | None,
            offset: int,
            limit: int,
        ) -> ToolMessage | Command:
            if read_result.error:
                return ToolMessage(
                    content=f"Error: {read_result.error}",
                    name="read_file",
                    tool_call_id=tool_call_id,
                    status="error",
                )

            if read_result.file_data is None:
                return ToolMessage(
                    content=f"Error: no data returned for '{validated_path}'",
                    name="read_file",
                    tool_call_id=tool_call_id,
                    status="error",
                )

            file_type = _get_read_file_type(validated_path)
            encoding = read_result.file_data.get("encoding", "utf-8")
            content = read_result.file_data["content"]

            empty_msg = check_empty_content(content)
            if empty_msg:
                if not content and read_result.no_lines_requested:
                    empty_msg = NO_LINES_REQUESTED_WARNING.format(limit=limit)
                return ToolMessage(
                    content=empty_msg,
                    name="read_file",
                    tool_call_id=tool_call_id,
                    status="success",
                )

            if encoding == "base64" or file_type != "text":
                block_type = file_type if file_type != "text" else "file"
                mime_type = mimetypes.guess_type("file" + Path(validated_path).suffix)[0] or "application/octet-stream"
                blocks: list[dict[str, Any]] = [{"type": block_type, "base64": content, "mime_type": mime_type}]
                if block_type == "image":
                    blocks.append({"type": "text", "text": IMAGE_SEEN_ONCE_HINT})
                return ToolMessage(
                    content_blocks=cast("list[ContentBlock]", blocks),
                    name="read_file",
                    tool_call_id=tool_call_id,
                    additional_kwargs={"read_file_path": validated_path, "read_file_media_type": mime_type},
                    status="success",
                )

            content = format_content_with_line_numbers(content, start_line=read_result.start_line or max(offset, 0) + 1)
            return ToolMessage(
                content=_truncate_paginated_read(content, validated_path, read_result, token_limit) + _clamped_offset_notice(offset),
                name="read_file",
                tool_call_id=tool_call_id,
                status="success",
            )

        def sync_read_file(
            file_path: str,
            runtime: ToolRuntime[None, AgentState],
            offset: int = DEFAULT_READ_OFFSET,
            limit: int = DEFAULT_READ_LIMIT,
        ) -> ToolMessage | Command:
            resolved_filesystem = self.filesystem
            try:
                validated_path = validate_path(file_path)
            except ValueError as e:
                return ToolMessage(
                    content=f"Error: {e}",
                    name="read_file",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )
            if _check_fs_permission(self._permissions, "read", validated_path) == "deny":
                return ToolMessage(
                    content=f"Error: permission denied for read on {validated_path}",
                    name="read_file",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )
            read_result = resolved_filesystem.read(validated_path, offset=offset, limit=limit)
            return _handle_read_result(read_result, validated_path, runtime.tool_call_id, offset, limit)

        async def async_read_file(
            file_path: str,
            runtime: ToolRuntime[None, AgentState],
            offset: int = DEFAULT_READ_OFFSET,
            limit: int = DEFAULT_READ_LIMIT,
        ) -> ToolMessage | Command:
            resolved_filesystem = self.filesystem
            try:
                validated_path = validate_path(file_path)
            except ValueError as e:
                return ToolMessage(
                    content=f"Error: {e}",
                    name="read_file",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )
            if _check_fs_permission(self._permissions, "read", validated_path) == "deny":
                return ToolMessage(
                    content=f"Error: permission denied for read on {validated_path}",
                    name="read_file",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )
            read_result = await resolved_filesystem.aread(validated_path, offset=offset, limit=limit)
            return _handle_read_result(read_result, validated_path, runtime.tool_call_id, offset, limit)

        return StructuredTool.from_function(
            name="read_file",
            description=tool_description,
            func=sync_read_file,
            coroutine=async_read_file,
            infer_schema=False,
            args_schema=args_schema,
        )

    def _create_write_file_tool(self) -> BaseTool:
        tool_description = WRITE_FILE_TOOL_DESCRIPTION

        def sync_write_file(
            file_path: str,
            content: str,
            runtime: ToolRuntime[None, AgentState],
        ) -> ToolMessage:
            resolved_filesystem = self.filesystem
            try:
                validated_path = validate_path(file_path)
            except ValueError as e:
                return ToolMessage(
                    content=f"Error: {e}",
                    name="write_file",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )

            if _check_fs_permission(self._permissions, "write", validated_path) == "deny":
                return ToolMessage(
                    content=f"Error: permission denied for write on {validated_path}",
                    name="write_file",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )
            res: WriteResult = resolved_filesystem.write(validated_path, content)
            if res.error:
                return ToolMessage(
                    content=res.error,
                    name="write_file",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )
            _emit_file_event("file.written", validated_path, len(content.encode()))
            return ToolMessage(
                content=f"Updated file {res.path}",
                name="write_file",
                tool_call_id=runtime.tool_call_id,
                status="success",
            )

        async def async_write_file(
            file_path: str,
            content: str,
            runtime: ToolRuntime[None, AgentState],
        ) -> ToolMessage:
            resolved_filesystem = self.filesystem
            try:
                validated_path = validate_path(file_path)
            except ValueError as e:
                return ToolMessage(
                    content=f"Error: {e}",
                    name="write_file",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )

            if _check_fs_permission(self._permissions, "write", validated_path) == "deny":
                return ToolMessage(
                    content=f"Error: permission denied for write on {validated_path}",
                    name="write_file",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )
            res: WriteResult = await resolved_filesystem.awrite(validated_path, content)
            if res.error:
                return ToolMessage(
                    content=res.error,
                    name="write_file",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )
            _emit_file_event("file.written", validated_path, len(content.encode()))
            return ToolMessage(
                content=f"Updated file {res.path}",
                name="write_file",
                tool_call_id=runtime.tool_call_id,
                status="success",
            )

        return StructuredTool.from_function(
            name="write_file",
            description=tool_description,
            func=sync_write_file,
            coroutine=async_write_file,
            infer_schema=False,
            args_schema=WriteFileSchema,
        )

    def _create_edit_file_tool(self) -> BaseTool:
        tool_description = EDIT_FILE_TOOL_DESCRIPTION

        def sync_edit_file(
            file_path: str,
            old_string: str,
            new_string: str,
            runtime: ToolRuntime[None, AgentState],
            *,
            replace_all: bool = False,
        ) -> ToolMessage:
            resolved_filesystem = self.filesystem
            try:
                validated_path = validate_path(file_path)
            except ValueError as e:
                return ToolMessage(
                    content=f"Error: {e}",
                    name="edit_file",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )

            if _check_fs_permission(self._permissions, "write", validated_path) == "deny":
                return ToolMessage(
                    content=f"Error: permission denied for write on {validated_path}",
                    name="edit_file",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )
            res: EditResult = resolved_filesystem.edit(validated_path, old_string, new_string, replace_all=replace_all)
            if res.error:
                return ToolMessage(
                    content=res.error,
                    name="edit_file",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )
            _emit_file_event("file.written", validated_path, res.size_bytes)
            return ToolMessage(
                content=f"Successfully replaced {res.occurrences} instance(s) of the string in '{res.path}'",
                name="edit_file",
                tool_call_id=runtime.tool_call_id,
                status="success",
            )

        async def async_edit_file(
            file_path: str,
            old_string: str,
            new_string: str,
            runtime: ToolRuntime[None, AgentState],
            *,
            replace_all: bool = False,
        ) -> ToolMessage:
            resolved_filesystem = self.filesystem
            try:
                validated_path = validate_path(file_path)
            except ValueError as e:
                return ToolMessage(
                    content=f"Error: {e}",
                    name="edit_file",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )

            if _check_fs_permission(self._permissions, "write", validated_path) == "deny":
                return ToolMessage(
                    content=f"Error: permission denied for write on {validated_path}",
                    name="edit_file",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )
            res: EditResult = await resolved_filesystem.aedit(validated_path, old_string, new_string, replace_all=replace_all)
            if res.error:
                return ToolMessage(
                    content=res.error,
                    name="edit_file",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )
            _emit_file_event("file.written", validated_path, res.size_bytes)
            return ToolMessage(
                content=f"Successfully replaced {res.occurrences} instance(s) of the string in '{res.path}'",
                name="edit_file",
                tool_call_id=runtime.tool_call_id,
                status="success",
            )

        return StructuredTool.from_function(
            name="edit_file",
            description=tool_description,
            func=sync_edit_file,
            coroutine=async_edit_file,
            infer_schema=False,
            args_schema=EditFileSchema,
        )

    def _create_delete_tool(self) -> BaseTool:
        tool_description = DELETE_TOOL_DESCRIPTION

        def sync_delete(
            file_path: str,
            runtime: ToolRuntime[None, AgentState],
        ) -> ToolMessage:
            resolved_filesystem = self.filesystem
            try:
                validated_path = validate_path(file_path)
            except ValueError as e:
                return ToolMessage(
                    content=f"Error: {e}",
                    name="delete",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )

            has_descendants = _delete_target_may_have_descendants(resolved_filesystem, validated_path, permissions_configured=bool(self._permissions))
            denying_patterns = _find_delete_deny_patterns(self._permissions, validated_path, has_descendants=has_descendants)
            if denying_patterns:
                return ToolMessage(
                    content=f"Error: permission denied for write on {validated_path} (matches deny rule(s): {', '.join(denying_patterns)})",
                    name="delete",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )
            res: DeleteResult = resolved_filesystem.delete(validated_path)
            if res.error:
                return ToolMessage(
                    content=res.error,
                    name="delete",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )
            _emit_file_event("file.deleted", validated_path)
            return ToolMessage(
                content=f"Deleted {res.path}",
                name="delete",
                tool_call_id=runtime.tool_call_id,
                status="success",
            )

        async def async_delete(
            file_path: str,
            runtime: ToolRuntime[None, AgentState],
        ) -> ToolMessage:
            resolved_filesystem = self.filesystem
            try:
                validated_path = validate_path(file_path)
            except ValueError as e:
                return ToolMessage(
                    content=f"Error: {e}",
                    name="delete",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )

            has_descendants = await _adelete_target_may_have_descendants(
                resolved_filesystem, validated_path, permissions_configured=bool(self._permissions)
            )
            denying_patterns = _find_delete_deny_patterns(self._permissions, validated_path, has_descendants=has_descendants)
            if denying_patterns:
                return ToolMessage(
                    content=f"Error: permission denied for write on {validated_path} (matches deny rule(s): {', '.join(denying_patterns)})",
                    name="delete",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )
            res: DeleteResult = await resolved_filesystem.adelete(validated_path)
            if res.error:
                return ToolMessage(
                    content=res.error,
                    name="delete",
                    tool_call_id=runtime.tool_call_id,
                    status="error",
                )
            _emit_file_event("file.deleted", validated_path)
            return ToolMessage(
                content=f"Deleted {res.path}",
                name="delete",
                tool_call_id=runtime.tool_call_id,
                status="success",
            )

        return StructuredTool.from_function(
            name="delete",
            description=tool_description,
            func=sync_delete,
            coroutine=async_delete,
            infer_schema=False,
            args_schema=DeleteSchema,
        )


    @staticmethod
    def _tool_name(tool: object) -> str | None:
        if isinstance(tool, BaseTool):
            return tool.name
        if isinstance(tool, dict):
            return cast("str | None", cast("dict[str, Any]", tool).get("name"))
        if hasattr(tool, "name"):
            return cast("str | None", tool.name)
        get = getattr(tool, "get", None)
        if callable(get):
            return cast("str | None", get("name"))
        return None

    def _unsupported_tools(self, tool_names: set[str | None]) -> set[str | None]:
        if "delete" in tool_names and not _supports_delete(self.filesystem):
            return {"delete"}
        return set()

    def _filter_unsupported_tools_and_apply_prompt(self, request: ModelRequest[ContextT]) -> ModelRequest[ContextT]:
        tool_names: set[str | None] = {self._tool_name(tool) for tool in request.tools}
        unsupported = self._unsupported_tools(tool_names)
        visible_tools = [tool for tool in request.tools if self._tool_name(tool) not in unsupported]
        if unsupported:
            request = request.override(tools=visible_tools)

        system_prompt = (self._custom_system_prompt or "").strip()

        if system_prompt:
            new_system_message = append_to_system_message(request.system_message, system_prompt)
            request = request.override(system_message=new_system_message)

        return request

    def wrap_model_call(
        self,
        request: ModelRequest[ContextT],
        handler: Callable[[ModelRequest[ContextT]], ModelResponse[ResponseT]],
    ) -> ModelResponse[ResponseT]:
        return handler(self._prepare(request))

    async def awrap_model_call(
        self,
        request: ModelRequest[ContextT],
        handler: Callable[[ModelRequest[ContextT]], Awaitable[ModelResponse[ResponseT]]],
    ) -> ModelResponse[ResponseT]:
        return await handler(self._prepare(request))

    def _prepare(self, request: ModelRequest[ContextT]) -> ModelRequest[ContextT]:
        request = self._filter_unsupported_tools_and_apply_prompt(request)
        request_messages = _move_media_results_after_tool_results(list(request.messages))
        request_messages = _scrub_unsupported_multimodal_content(request_messages, request.model)
        if request_messages != list(request.messages):
            request = request.override(messages=request_messages)
        return request
