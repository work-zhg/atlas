from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import httpx
from atlas_base import said
from atlas_base.sse import KEEPALIVE, SSEEvent, iter_sse

from ...i18n import t
from ...provider import Op, ProviderCatalog, ProviderDialect
from ...shared.kernel import (
    Entry,
    ErrorCategory,
    FailureKind,
    Format,
    GatewayError,
    Interface,
    ParamPlan,
    RequestSummary,
    Route,
    SecretUnavailable,
    UpstreamFailure,
    Usage,
)
from ...shared.params import deep_merge
from ...shared.upstream import AddressGuard, UpstreamClient, UpstreamError
from .codecs import (
    AnthropicCodec,
    FormatCodec,
    OpenAICodec,
    OutContext,
    carry_input_usage,
    dropped_thinking,
)
from .convert import AnthropicToOpenAI, Converter, StreamTranscoder
from .convert_google import AnthropicToGoogle

__all__ = [
    "KEEPALIVE",
    "AddressGuard",
    "FormatGateway",
    "FrameInfo",
    "Path",
    "PathChooser",
    "Piece",
    "UpstreamCall",
    "UpstreamClient",
    "UpstreamError",
]

_PASS_HEADERS = ("anthropic-beta", "anthropic-version")

_THINKING_BINDING_BETA = "thinking-binding-controls-2026-08-01"

_LABEL = {Format.ANTHROPIC: "Anthropic", Format.OPENAI: "OpenAI", Format.GOOGLE: "Google"}

_OPS = {
    (Format.ANTHROPIC, Interface.CHAT): Op.MESSAGES,
    (Format.OPENAI, Interface.CHAT): Op.CHAT,
    (Format.OPENAI, Interface.EMBEDDING): Op.EMBEDDINGS,
    (Format.OPENAI, Interface.RERANK): Op.RERANK,
}


@dataclass(frozen=True)
class FrameInfo:
    is_content: bool = False
    usage: Usage | None = None
    failure: UpstreamFailure | None = None
    stop_reason: str | None = None
    output_tokens: float = 0


@dataclass(frozen=True)
class Piece:
    data: bytes | None
    info: FrameInfo


@dataclass(frozen=True)
class Path:
    upstream: Format
    base_url: str
    converter: Converter | None = None

    @property
    def direct(self) -> bool:
        return self.converter is None


_CONVERT_TO: tuple[tuple[Format, Callable[[ProviderDialect], Converter]], ...] = (
    (Format.OPENAI, AnthropicToOpenAI),
    (Format.GOOGLE, AnthropicToGoogle),
)


class PathChooser:
    @staticmethod
    def _target(
        entry: Entry, route: Route, *, has_documents: bool = False
    ) -> tuple[Format, Callable[[ProviderDialect], Converter] | None] | None:
        endpoints = route.account.endpoints
        if endpoints.get(entry.wire):
            return entry.wire, None
        if entry.converts:
            for fmt, converter in _CONVERT_TO:
                if has_documents and fmt is Format.OPENAI:
                    continue
                if endpoints.get(fmt):
                    return fmt, converter
        return None

    @classmethod
    def serves(cls, entry: Entry, route: Route, *, has_documents: bool = False) -> bool:
        return cls._target(entry, route, has_documents=has_documents) is not None

    @classmethod
    def choose(
        cls, entry: Entry, route: Route, dialect: ProviderDialect, *, has_documents: bool = False
    ) -> Path:
        target = cls._target(entry, route, has_documents=has_documents)
        if target is None:
            raise UpstreamError(
                UpstreamFailure(
                    FailureKind.OVERLOADED,
                    t(
                        "route.noEntryAddress",
                        entry=str(entry),
                        formats=[str(f) for f in route.account.endpoints] or t("route.none"),
                    ),
                )
            )
        fmt, converter = target
        endpoint = route.account.endpoints[fmt]
        return Path(fmt, endpoint, converter(dialect) if converter else None)


@dataclass
class UpstreamCall:
    response: httpx.Response
    codec: FormatCodec
    dialect: ProviderDialect
    entry: Format
    path: Path
    ctx: OutContext
    dropped: list[str] = field(default_factory=list)
    param_notes: tuple[str, ...] = ()
    sent_params: dict[str, Any] = field(default_factory=dict)
    thinking_dropped: list[str] = field(default_factory=list)
    _started_usage: Mapping[str, Any] | None = None

    async def pieces(self) -> AsyncIterator[Piece]:
        transcoder: StreamTranscoder | None = (
            self.path.converter.transcoder() if self.path.converter else None
        )
        async for event in iter_sse(self.response.aiter_lines()):
            outs = transcoder.feed(event) if transcoder else [event]
            for out in outs:
                yield self._piece(out)
        if transcoder:
            for out in transcoder.finish():
                yield self._piece(out)

    def _piece(self, event: SSEEvent) -> Piece:
        event = carry_input_usage(event, self._started_usage)
        peek = self.codec.inspect(event, self.ctx)
        self.thinking_dropped.extend(peek.thinking_dropped)
        if event.event == "message_start":
            self._started_usage = peek.usage
        failure = self.dialect.classify(None, {}, peek.error) if peek.error is not None else None
        usage = self.dialect.usage(self.entry, peek.usage) if peek.usage else None
        data = None if peek.drop else self.codec.outgoing(event, self.ctx).encode()
        return Piece(
            data, FrameInfo(peek.is_content, usage, failure, peek.stop_reason, peek.output_tokens)
        )

    async def read(self) -> tuple[dict[str, Any], Usage]:
        data = json.loads(await self.response.aread())
        if self.path.converter:
            data = self.path.converter.response(data)
        self.thinking_dropped.extend(dropped_thinking(data))
        raw = self.codec.body_usage(data) or {}
        usage = self.dialect.usage(self.entry, raw)
        return self.codec.outgoing_body(data, self.ctx), usage

    async def aclose(self) -> None:
        await self.response.aclose()


class FormatGateway:
    def __init__(self, catalog: ProviderCatalog, client: UpstreamClient) -> None:
        self.catalog = catalog
        self.client = client
        self._codecs: dict[Format, FormatCodec] = {
            Format.ANTHROPIC: AnthropicCodec(),
            Format.OPENAI: OpenAICodec(),
        }

    def codec(self, fmt: Format) -> FormatCodec:
        return self._codecs[fmt]

    def read(
        self,
        entry: Entry,
        body: Mapping[str, Any],
        headers: Mapping[str, str],
        interface: Interface,
    ) -> RequestSummary:
        return self.codec(entry.wire).summarize(body, headers, interface)

    @staticmethod
    def routes_for(
        entry: Entry,
        model: str,
        routes: Sequence[Route],
        *,
        summary: RequestSummary | None = None,
    ) -> list[Route]:
        usable = [r for r in routes if PathChooser.serves(entry, r)]
        if routes and not usable:
            raise GatewayError(
                ErrorCategory.FORMAT_UNSUPPORTED,
                t(
                    "route.noNativeFormat",
                    model=model,
                    label=_LABEL[entry.wire],
                ),
                no_retry=True,
            )
        if summary is not None and summary.has_documents and entry is Entry.UNIVERSAL:
            doc_usable = [r for r in usable if PathChooser.serves(entry, r, has_documents=True)]
            if usable and not doc_usable:
                raise GatewayError(
                    ErrorCategory.BEYOND_CAPABILITY,
                    t(
                        "route.noBinaryDocuments",
                        model=model,
                    ),
                    no_retry=True,
                )
            return doc_usable
        return usable

    async def open(
        self,
        entry: Entry,
        interface: Interface,
        body: Mapping[str, Any],
        headers: Mapping[str, str],
        route: Route,
        plan: ParamPlan,
        *,
        model: str,
        stream: bool,
        read_timeout_s: float | None,
        has_documents: bool = False,
    ) -> UpstreamCall:
        dialect = self.catalog.dialect(route.account.provider)
        path = PathChooser.choose(entry, route, dialect, has_documents=has_documents)
        codec = self.codec(entry.wire)
        payload = codec.apply(codec.strip(body), plan)
        dropped: list[str] = []
        if path.converter:
            payload, dropped = path.converter.request(payload, plan)
            if path.upstream in self._codecs:
                payload = self.codec(path.upstream).apply(payload, plan)
        rendered = plan.fragment(path.upstream)
        deep_merge(payload, rendered.fragment)
        op = _OPS.get((path.upstream, interface))
        if path.upstream is Format.GOOGLE and interface is Interface.CHAT:
            op = Op.STREAM_GENERATE if stream else Op.GENERATE
        if op is None:
            raise UpstreamError(
                UpstreamFailure(
                    FailureKind.OVERLOADED,
                    t(
                        "route.noInterface",
                        format=str(path.upstream),
                        interface=interface.label,
                    ),
                )
            )
        url = dialect.url(path.upstream, path.base_url, op, plan.upstream_model)
        send_headers = {
            "content-type": "application/json",
            **dialect.auth(path.upstream, await _account_secret(route)),
        }
        if path.direct and path.upstream is Format.ANTHROPIC:
            lower = {k.lower(): v for k, v in headers.items()}
            for name in _PASS_HEADERS:
                if lower.get(name):
                    send_headers[name] = lower[name]
            send_headers.setdefault("anthropic-version", "2023-06-01")
            if dialect.spec.checks_thinking and tolerate_old_thinking(payload, plan):
                send_headers["anthropic-beta"] = _with_beta(send_headers.get("anthropic-beta"))
        if stream:
            send_headers["accept"] = "text/event-stream"
        response = await self.client.send(
            url,
            headers=send_headers,
            body=payload,
            egress=route.account.egress,
            stream=stream,
            read_timeout_s=read_timeout_s,
        )
        if response.status_code >= 400:
            raw = await response.aread()
            await response.aclose()
            raise UpstreamError(dialect.classify(response.status_code, response.headers, raw))
        ctx = OutContext(
            model=model,
            stamp=plan.stamp,
            caller_wants_usage=bool((body.get("stream_options") or {}).get("include_usage"))
            or entry.wire is not Format.OPENAI,
        )
        return UpstreamCall(
            response,
            codec,
            dialect,
            entry.wire,
            path,
            ctx,
            dropped,
            param_notes=rendered.notes,
            sent_params=rendered.fragment,
        )

    async def count_tokens(
        self, body: Mapping[str, Any], headers: Mapping[str, str], route: Route, plan: ParamPlan
    ) -> dict[str, Any]:
        dialect = self.catalog.dialect(route.account.provider)
        codec = self.codec(Format.ANTHROPIC)
        payload = codec.apply(codec.strip(body), plan)
        deep_merge(payload, plan.fragment(Format.ANTHROPIC).fragment)
        for key in (
            "stream",
            "max_tokens",
            "temperature",
            "top_p",
            "top_k",
            "metadata",
            "stop_sequences",
        ):
            payload.pop(key, None)
        url = dialect.url(
            Format.ANTHROPIC, route.account.endpoints[Format.ANTHROPIC], Op.COUNT_TOKENS
        )
        send_headers = {
            "content-type": "application/json",
            **dialect.auth(Format.ANTHROPIC, await _account_secret(route)),
        }
        send_headers.setdefault("anthropic-version", "2023-06-01")
        response = await self.client.send(
            url,
            headers=send_headers,
            body=payload,
            egress=route.account.egress,
            stream=False,
            read_timeout_s=30.0,
        )
        if response.status_code >= 400:
            raise UpstreamError(
                dialect.classify(response.status_code, response.headers, response.content)
            )
        return response.json()

    def error_body(self, entry: Entry, err: GatewayError) -> bytes:
        return json.dumps(self.codec(entry.wire).error_body(err), ensure_ascii=False).encode()

    def error_event(self, entry: Entry, err: GatewayError) -> bytes:
        return self.codec(entry.wire).error_event(err).encode()


def tolerate_old_thinking(payload: dict[str, Any], plan: ParamPlan) -> bool:
    thinking = payload.get("thinking")
    if thinking is None and plan.always_thinks:
        thinking = {"type": "adaptive"}
    if not isinstance(thinking, Mapping) or thinking.get("type") != "adaptive":
        return False
    payload["thinking"] = {**thinking, "block_binding": {"prefix_mismatch_behavior": "drop_block"}}
    return True


def _with_beta(asked: str | None) -> str:
    listed = [v.strip() for v in (asked or "").split(",") if v.strip()]
    return ",".join(dict.fromkeys([*listed, _THINKING_BINDING_BETA]))


async def _account_secret(route: Route) -> str:
    try:
        return await route.account.secret.reveal()
    except SecretUnavailable as exc:
        raise UpstreamError(UpstreamFailure(FailureKind.OVERLOADED, said(exc))) from exc
