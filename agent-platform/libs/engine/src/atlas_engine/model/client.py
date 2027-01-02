from __future__ import annotations

import asyncio
import json
import logging
import random
from collections.abc import AsyncGenerator, AsyncIterator, Mapping, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Any
from uuid import uuid4

import httpx
from atlas_base.sse import SSEEvent, iter_sse

from atlas_engine.contracts.model import (
    ModelObserver,
    ModelRequest,
    ModelTraits,
    Piece,
    Reply,
    Retracted,
    StopReason,
    Usage,
)
from atlas_engine.contracts.spec import ModelSpec
from atlas_engine.model.adapter import CallSettings, Ending, StreamFailed
from atlas_engine.model.failures import BAD_FORMAT, INTERRUPTED, NO_ANSWER, ModelFailure
from atlas_engine.model.registry import adapter_for
from atlas_engine.model.reply import ReplyBuilder

__all__ = ["ModelClient", "ModelConnection"]

logger = logging.getLogger(__name__)

_DISPLAY = {"thinking_display": "summarized"}
_SCHEMA_FAILED = "schema_enforcement_failed"
_FIRST_WAIT_S = 0.5
_LONGEST_WAIT_S = 8.0
_LONGEST_TOLD_S = 120.0


@dataclass(frozen=True)
class ModelConnection:
    http: httpx.AsyncClient
    base_url: str
    idle_s: float = 120.0
    cache_ttl: str = "5m"
    headers: Mapping[str, str] = field(default_factory=dict)


class ModelClient:
    def __init__(
        self,
        spec: ModelSpec,
        traits: ModelTraits,
        connection: ModelConnection,
        *,
        api_key: str,
        observers: Sequence[ModelObserver] = (),
    ) -> None:
        spec.validate()
        self._adapter = adapter_for(traits.protocol)
        self._traits = traits
        self._spec = spec
        self._connection = connection
        self._key = api_key
        self._observers = tuple(observers)

    @property
    def traits(self) -> ModelTraits:
        return self._traits

    async def ask(self, request: ModelRequest) -> Reply:
        async with aclosing(self.stream(request)) as pieces:
            async for piece in pieces:
                if isinstance(piece, Reply):
                    return piece
        raise ModelFailure(INTERRUPTED).explain(self._traits.name)

    async def stream(self, request: ModelRequest) -> AsyncGenerator[Piece | Reply]:
        call_id = uuid4()
        for observer in self._observers:
            observer.started(call_id, model=self._traits.name, messages=_observed(request))
        try:
            async with aclosing(self._tries(request)) as pieces:
                async for piece in pieces:
                    if isinstance(piece, Reply):
                        self._done(call_id, piece)
                    yield piece
        except ModelFailure as failure:
            for observer in self._observers:
                observer.failed(call_id, failure)
            raise failure.explain(self._traits.name) from failure
        except BaseException as error:
            for observer in self._observers:
                observer.failed(call_id, error)
            raise

    def _done(self, call_id: Any, reply: Reply) -> None:
        for observer in self._observers:
            observer.finished(
                call_id,
                usage=reply.spent.to_json(),
                message={"role": "ai", "content": reply.content},
                response_model=reply.model or None,
                stop_reason=reply.stop.value,
            )

    async def _tries(self, request: ModelRequest) -> AsyncGenerator[Piece | Reply]:
        spent = Usage()
        attempt = 0
        while True:
            attempt += 1
            once = _Once(self, request)
            try:
                async with aclosing(once.pieces()) as pieces:
                    async for piece in pieces:
                        yield piece
                reply = once.reply(spent)
                yield reply
                return
            except ModelFailure as failure:
                spent = spent.plus(once.usage)
                if not failure.again or not request.redials.take():
                    raise
                wait_s = _wait(attempt, failure.retry_after_s)
                if wait_s is None:
                    raise
                logger.warning(
                    "问模型 %s 没成，%.1f 秒后重来：%s", self._traits.name, wait_s, failure
                )
                if once.builder.spoke:
                    yield Retracted(failure.category, attempt)
                await asyncio.sleep(wait_s)

    def settings(self, request: ModelRequest) -> CallSettings:
        return CallSettings(
            traits=self._traits,
            max_output=request.max_output or self._spec.max_output_tokens,
            params={**_DISPLAY, **dict(self._spec.params)},
            cache=self._spec.prompt_cache,
            cache_ttl=self._connection.cache_ttl,
        )

    @property
    def adapter(self) -> Any:
        return self._adapter

    @property
    def connection(self) -> ModelConnection:
        return self._connection

    @property
    def key(self) -> str:
        return self._key


class _Once:
    def __init__(self, client: ModelClient, request: ModelRequest) -> None:
        self._client = client
        self._request = request
        self._reader = client.adapter.reader()
        self._waited = 0.0
        self.builder = ReplyBuilder()

    @property
    def usage(self) -> Usage:
        ending: Ending = self._reader.ending()
        return ending.usage

    def reply(self, spent: Usage) -> Reply:
        ending: Ending = self._reader.ending()
        if ending.raw_stop == _SCHEMA_FAILED:
            raise ModelFailure(BAD_FORMAT)
        if ending.stop is None:
            raise ModelFailure(INTERRUPTED, detail=f"没说完就断了，停下的原因：{ending.raw_stop}")
        content = self.builder.content()
        called = any(block.get("type") == "tool_use" for block in content)
        stop = StopReason.TOOLS if called and ending.stop is StopReason.END else ending.stop
        if stop is StopReason.TOOLS and not called:
            stop = StopReason.END
        return Reply(
            content=content,
            stop=stop,
            usage=ending.usage,
            model=ending.model,
            protocol=self._client.adapter.mark,
            spent=spent.plus(ending.usage),
        )

    async def pieces(self) -> AsyncGenerator[Piece]:
        client, adapter = self._client, self._client.adapter
        connection, settings = client.connection, client.settings(self._request)
        request = connection.http.build_request(
            "POST",
            f"{connection.base_url.rstrip('/')}{adapter.path}",
            json=adapter.body(self._request, settings),
            headers={**connection.headers, **adapter.headers(client.key, self._request, settings)},
            timeout=httpx.Timeout(connection.idle_s, read=None),
        )
        response = await self._answered(connection.http.send(request, stream=True))
        try:
            if response.is_error:
                raise await self._refused(response)
            async with aclosing(iter_sse(response.aiter_lines())) as events:
                while (event := await self._next(events)) is not None:
                    fresh = self._read(event)
                    if fresh:
                        self._waited = 0.0
                    for piece in fresh:
                        self.builder.add(piece)
                        yield piece
            for piece in self._reader.close():
                self.builder.add(piece)
                yield piece
        finally:
            await response.aclose()

    async def _answered(self, sending: Any) -> httpx.Response:
        try:
            async with asyncio.timeout(self._client.connection.idle_s):
                return await sending
        except TimeoutError as exc:
            raise ModelFailure(NO_ANSWER, detail="很久没有回应") from exc
        except httpx.TransportError as exc:
            raise ModelFailure(NO_ANSWER, detail=repr(exc)) from exc

    async def _next(self, events: AsyncIterator[SSEEvent]) -> SSEEvent | None:
        clock = asyncio.get_running_loop()
        began = clock.time()
        try:
            async with asyncio.timeout(self._client.connection.idle_s - self._waited):
                event = await anext(events, None)
        except TimeoutError as exc:
            raise ModelFailure(INTERRUPTED, detail="很久没有一个新字") from exc
        except httpx.TransportError as exc:
            if self._reader.ending().stop is not None:
                return None
            raise ModelFailure(
                INTERRUPTED if self.builder.spoke else NO_ANSWER, detail=repr(exc)
            ) from exc
        self._waited += clock.time() - began
        return event

    def _read(self, event: SSEEvent) -> Sequence[Piece]:
        try:
            pieces: Sequence[Piece] = self._reader.feed(event)
            return pieces
        except StreamFailed as failed:
            category = self._client.adapter.category(failed.body)
            raise ModelFailure(category or INTERRUPTED, detail=str(failed)) from failed
        except json.JSONDecodeError as exc:
            raise ModelFailure(INTERRUPTED, detail=f"收到看不懂的一帧：{exc}") from exc

    async def _refused(self, response: httpx.Response) -> ModelFailure:
        raw = await response.aread()
        try:
            body: Any = json.loads(raw)
        except ValueError:
            body = None
        about = {
            "detail": raw[:2000].decode("utf-8", "replace"),
            "retry_after_s": _seconds(response.headers.get("retry-after")),
            "give_up": response.headers.get("x-should-retry") == "false",
        }
        if category := self._client.adapter.category(body):
            return ModelFailure(category, status=response.status_code, **about)
        return ModelFailure.of_status(response.status_code, **about)


def _seconds(value: str | None) -> float | None:
    try:
        return max(0.0, float(value)) if value else None
    except ValueError:
        return None


def _wait(attempt: int, told_s: float | None) -> float | None:
    if told_s is not None:
        return told_s if told_s <= _LONGEST_TOLD_S else None
    longest = min(_LONGEST_WAIT_S, _FIRST_WAIT_S * 2 ** (attempt - 1))
    return longest * random.uniform(0.75, 1.0)


def _observed(request: ModelRequest) -> list[dict[str, Any]]:
    opening = [{"role": "system", "content": request.system}] if request.system else []
    return opening + [
        {"role": entry.kind.value, "content": entry.content} for entry in request.entries
    ]
