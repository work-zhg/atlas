from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Any

from atlas_engine.contracts.tools import ToolSpec
from langchain_core.callbacks import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from pydantic import Field, PrivateAttr


class ScriptedChatModel(BaseChatModel):
    chunks: list[AIMessageChunk] = Field(default_factory=list)
    delay: float = 0.0
    error: Any = None

    @property
    def _llm_type(self) -> str:
        return "scripted-fake"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Any:
        return self

    def _iter_chunks(self) -> Iterator[AIMessageChunk]:
        yield from self.chunks

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        if self.error is not None:
            raise self.error
        for chunk in self._iter_chunks():
            if self.delay:
                await asyncio.sleep(self.delay)
            yield ChatGenerationChunk(message=chunk)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        if self.error is not None:
            raise self.error
        text = "".join(c.content if isinstance(c.content, str) else "" for c in self.chunks)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])


def text_model(text: str = "你好，世界", *, pieces: int = 1) -> ScriptedChatModel:
    if pieces <= 1:
        parts = [text]
    else:
        size = max(1, len(text) // pieces)
        parts = [text[i : i + size] for i in range(0, len(text), size)]
    return ScriptedChatModel(chunks=[AIMessageChunk(content=p) for p in parts])


def usage_model(text: str, usage: dict[str, Any]) -> ScriptedChatModel:
    return ScriptedChatModel(
        chunks=[
            AIMessageChunk(content=text),
            AIMessageChunk(content="", usage_metadata=usage),
        ]
    )


def blocks_model(blocks_per_chunk: Sequence[list[dict]]) -> ScriptedChatModel:
    return ScriptedChatModel(
        chunks=[AIMessageChunk(content=b) for b in blocks_per_chunk]  # type: ignore[arg-type]
    )


class TurnModel(BaseChatModel):
    scripts: list[list[AIMessageChunk]] = Field(default_factory=list)
    _calls: int = PrivateAttr(default=0)
    _seen: list[list[BaseMessage]] = PrivateAttr(default_factory=list)

    @property
    def _llm_type(self) -> str:
        return "turn-fake"

    @property
    def seen(self) -> list[list[BaseMessage]]:
        return self._seen

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Any:
        return self

    @property
    def call_count(self) -> int:
        return self._calls

    def _script(self) -> list[AIMessageChunk]:
        index = min(self._calls, len(self.scripts) - 1)
        self._calls += 1
        return self.scripts[index] if self.scripts else []

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        self._seen.append(list(messages))
        for chunk in self._script():
            yield ChatGenerationChunk(message=chunk)

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self._seen.append(list(messages))
        text = "".join(c.content if isinstance(c.content, str) else "" for c in self._script())
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=text))])


class ReplyModel(BaseChatModel):
    replies: list[AIMessage] = Field(default_factory=list)
    _calls: int = PrivateAttr(default=0)

    @property
    def _llm_type(self) -> str:
        return "reply-fake"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> Any:
        return self

    @property
    def call_count(self) -> int:
        return self._calls

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        index = min(self._calls, len(self.replies) - 1)
        self._calls += 1
        message = self.replies[index] if self.replies else AIMessage(content="")
        return ChatResult(generations=[ChatGeneration(message=message)])


def tool_call_chunk(name: str, args_json: str, call_id: str) -> AIMessageChunk:
    return AIMessageChunk(
        content="",
        tool_call_chunks=[{"name": name, "args": args_json, "id": call_id, "index": 0}],
    )


def raising_model(exc: Exception) -> ScriptedChatModel:
    return ScriptedChatModel(chunks=[], error=exc)


def slow_model(text: str, delay: float = 0.3, *, pieces: int = 5) -> ScriptedChatModel:
    model = text_model(text, pieces=pieces)
    model.delay = delay
    return model


class Spawner:
    def __init__(self, reply: str = "子结论", *, error: Exception | None = None) -> None:
        self.reply = reply
        self.error = error
        self.calls: list[tuple[str, str, bool]] = []
        self.modes: list[str | None] = []

    async def spawn(
        self, name: str, task: str, *, fresh: bool = False, approval_mode: str | None = None
    ) -> str:
        if self.error is not None:
            raise self.error
        self.calls.append((name, task, fresh))
        self.modes.append(approval_mode)
        return f"sub-{len(self.calls)}"

    def result(self, sub_run_id: str) -> str:
        return self.reply


JUDGE_MODEL = "fake-judge"


def allow_judge() -> ReplyModel:
    return ReplyModel(replies=[AIMessage(content="ALLOW")])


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


def tool_spec(tool: Any) -> ToolSpec:
    async def call(**arguments: Any) -> str:
        return str(await tool.ainvoke(arguments))

    return ToolSpec(
        name=tool.name,
        description=tool.description,
        parameters=tool.args_schema,
        call=call,
        annotations=dict(tool.metadata or {}),
    )


async def invoke(spec: ToolSpec, call_id: str = "c1", **args: Any) -> Any:
    from atlas_engine.runtime.tools import to_langchain

    return await to_langchain(spec).ainvoke(
        {"type": "tool_call", "id": call_id, "name": spec.name, "args": args}
    )
