from __future__ import annotations

import asyncio
import copy
import json
from collections.abc import AsyncIterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from atlas_engine.contracts.calls import CallResult, Outcome, ToolCall
from atlas_engine.contracts.filesystem import (
    NO_FILE,
    DeleteResult,
    LoadResult,
    ReadResult,
    SearchResult,
    WriteResult,
    create_file_data,
    slice_read_response,
    version_of,
)
from atlas_engine.contracts.ledger import EntryKind, text_of
from atlas_engine.contracts.model import (
    CallPiece,
    ModelRequest,
    ModelTraits,
    Piece,
    Reply,
    StopReason,
    TextPiece,
    ThinkingPiece,
    Usage,
)
from atlas_engine.contracts.tools import CallContext, ToolSpec
from atlas_engine.kernel.runner import CallRunner
from atlas_engine.kernel.toolbox import checked

TRAITS = ModelTraits(
    "fake", "anthropic", context_window=200_000, max_output=64_000, inline_notes=True,
    inline_tools=True,
)  # fmt: skip


NO_USAGE = Usage()


@dataclass(frozen=True)
class Chunk:
    text: str = ""
    thinking: str = ""
    calls: tuple[tuple[str, str, str], ...] = ()
    usage: Usage = NO_USAGE


def says(text: str = "", *, thinking: str = "", usage: Usage | None = None) -> Chunk:
    return Chunk(text, thinking, usage=usage or NO_USAGE)


def tool_call_chunk(name: str, args_json: str, call_id: str) -> Chunk:
    return Chunk(calls=((call_id, name, args_json),))


def both(*chunks: Chunk) -> Chunk:
    return Chunk(calls=tuple(call for chunk in chunks for call in chunk.calls))


class TurnModel:
    def __init__(
        self, scripts: Sequence[Sequence[Chunk]] = (), *, traits: ModelTraits = TRAITS
    ) -> None:
        self.scripts = [list(script) for script in scripts]
        self.traits = traits
        self.seen: list[ModelRequest] = []
        self.call_count = 0
        self.delay_s = 0.0

    async def speak(self, request: ModelRequest) -> AsyncIterator[Chunk]:
        index = min(self.call_count, len(self.scripts) - 1)
        self.call_count += 1
        for chunk in self.scripts[index] if self.scripts else []:
            await asyncio.sleep(self.delay_s)
            yield chunk

    async def stream(self, request: ModelRequest) -> AsyncIterator[Piece | Reply]:
        self.seen.append(copy.deepcopy(request))
        text, thinking, usage = "", "", Usage()
        calls: list[tuple[str, str, str]] = []
        async for chunk in self.speak(request):
            usage = usage.plus(chunk.usage)
            if chunk.thinking:
                thinking += chunk.thinking
                yield ThinkingPiece(0, chunk.thinking)
            if chunk.text:
                text += chunk.text
                yield TextPiece(1, chunk.text)
            for call_id, name, args in chunk.calls:
                yield CallPiece(2 + len(calls), call_id, name, args)
                calls.append((call_id, name, args))
        blocks: list[dict[str, Any]] = []
        if thinking:
            blocks.append({"type": "thinking", "thinking": thinking, "signature": "sig"})
        if text:
            blocks.append({"type": "text", "text": text})
        blocks += [
            {"type": "tool_use", "id": call_id, "name": name, "input": json.loads(args)}
            for call_id, name, args in calls
        ]
        stop = StopReason.TOOLS if calls else StopReason.END
        yield Reply(blocks, stop, usage, self.traits.name, self.traits.protocol, spent=usage)

    async def ask(self, request: ModelRequest) -> Reply:
        async for piece in self.stream(request):
            if isinstance(piece, Reply):
                return piece
        raise AssertionError("没有给出回答")


def system_of(request: ModelRequest) -> str:
    return request.system


def results_of(request: ModelRequest) -> dict[str, str]:
    return {
        str(block["tool_use_id"]): text_of(block["content"])
        for entry in request.entries
        if entry.kind is EntryKind.RESULTS
        for block in entry.content
    }


def offered(request: ModelRequest) -> set[str]:
    names = {tool.name for tool in request.tools}
    for entry in request.entries:
        for block in entry.content:
            if block.get("type") == "tools_added":
                names |= {tool["name"] for tool in block["tools"]}
    return names


def told(request: ModelRequest) -> str:
    return json.dumps([entry.content for entry in request.entries], ensure_ascii=False)


def text_model(*pieces: str) -> TurnModel:
    return TurnModel([[says(piece) for piece in pieces or ("你好，世界",)]])


class RaisingModel(TurnModel):
    def __init__(self, error: BaseException) -> None:
        super().__init__()
        self._error = error

    async def speak(self, request: ModelRequest) -> AsyncIterator[Chunk]:
        raise self._error
        yield


def raising_model(error: BaseException) -> TurnModel:
    return RaisingModel(error)


class MemoryFiles:
    def __init__(self, files: Mapping[str, str] | None = None) -> None:
        self.files = {self.canonical(path): text for path, text in (files or {}).items()}

    def canonical(self, path: str) -> str:
        return path.strip("/")

    async def aread(self, path: str, offset: int = 0, limit: int = 2000) -> ReadResult:
        text = self.files.get(self.canonical(path))
        if text is None:
            return ReadResult(error=f"File '{path}' not found")
        found = slice_read_response(create_file_data(text), offset, limit)
        found.version = version_of(text)
        return found

    async def aload(self, path: str) -> LoadResult:
        text = self.files.get(self.canonical(path))
        return LoadResult() if text is None else LoadResult(text, version_of(text))

    async def asearch(
        self, prefix: str, *, pattern: str | None = None, max_keys: int = 1000
    ) -> SearchResult:
        base = prefix.strip("/")
        return SearchResult(keys=[path for path in self.files if path.startswith(base)])

    async def awrite(self, path: str, content: str, *, expect: str | None = None) -> WriteResult:
        if expect is not None and expect != (await self.aload(path)).version:
            return WriteResult(path=path, conflict=True)
        self.files[self.canonical(path)] = content
        return WriteResult(path=path, version=version_of(content))

    async def adelete(
        self, path: str, *, recursive: bool = False, expect: str | None = None
    ) -> DeleteResult:
        if (now := (await self.aload(path)).version) == NO_FILE:
            return DeleteResult(error=f"File '{path}' not found")
        if expect not in (None, now):
            return DeleteResult(path=path, conflict=True)
        del self.files[self.canonical(path)]
        return DeleteResult(path=path)


JUDGE_MODEL = "fake-judge"


def allow_judge() -> TurnModel:
    return TurnModel([[says("ALLOW")]])


async def bind_service_model(purpose: str, model: str) -> None:
    from atlas_agent.db.session import get_sessionmaker
    from atlas_agent.redisx import shared_notices
    from atlas_agent.services.service_models import (
        ServiceModelService,
        reset_service_model_cache,
    )
    from atlas_agent.settings import get_settings

    async with get_sessionmaker()() as session:
        await ServiceModelService(session, get_settings(), shared_notices()).set(
            purpose, client_type="Service", client_code=purpose, model=model, actor=None
        )
        await session.commit()
    reset_service_model_cache()


async def unbind_service_model(purpose: str) -> None:
    from atlas_agent.db.session import get_sessionmaker
    from atlas_agent.redisx import shared_notices
    from atlas_agent.services.service_models import (
        ServiceModelService,
        reset_service_model_cache,
    )
    from atlas_agent.settings import get_settings

    async with get_sessionmaker()() as session:
        await ServiceModelService(session, get_settings(), shared_notices()).clear(purpose)
        await session.commit()
    reset_service_model_cache()


async def bind_allowing_judge() -> None:
    await bind_service_model("approval_judge", JUDGE_MODEL)


async def invoke(spec: ToolSpec, call_id: str = "c1", **args: Any) -> CallResult:
    async def begin(_: Any) -> None:
        return None

    ready, wrong = checked(spec, args)
    if wrong:
        return CallResult(call_id, spec.name, wrong, Outcome.NOT_RUN)
    call, context = ToolCall(call_id, spec.name, args), CallContext(call_id, begin)
    return (await CallRunner(retry_after_s=0).run(spec, call, ready, context)).result
