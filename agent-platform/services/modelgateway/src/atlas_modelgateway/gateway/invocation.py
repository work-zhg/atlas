from __future__ import annotations

import asyncio
import json
import logging
import time
from collections.abc import AsyncGenerator, Callable, Mapping
from contextlib import aclosing
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from math import ceil
from typing import Any
from uuid import UUID

from atlas_base import clipped, uuid7
from atlas_lifecycle import Background
from atlas_tenancy import TenantScope

from ..i18n import t
from ..shared.kernel import (
    Entry,
    ErrorCategory,
    FailureKind,
    Format,
    GatewayError,
    Interface,
    ParamPlan,
    RequestSummary,
    Route,
    UpstreamFailure,
    Usage,
)
from .admission import Admission, Grant
from .capability import CapabilityGate
from .format import KEEPALIVE, FormatGateway, Piece, UpstreamCall, UpstreamError
from .metering import CallRecord, Metering, UsageEstimator
from .routing import RouteSelector

__all__ = ["Answer", "Attempt", "Call", "ErrorMapper", "Invocation", "Timeouts"]

logger = logging.getLogger(__name__)

MSG_BUSY = t("call.busy")
MSG_NO_ROUTE = t("call.unusable")
MSG_UPSTREAM = t("common.systemBusy")
MSG_INTERRUPTED = t("call.brokenOff")


@dataclass(frozen=True)
class Timeouts:
    first_content_s: float = 600.0
    total_first_content_s: float | None = None
    idle_s: float = 300.0
    keepalive_s: float = 15.0
    max_attempts: int = 4

    @property
    def effective_total_first_s(self) -> float:
        if self.total_first_content_s is not None:
            return self.total_first_content_s
        return max(self.first_content_s * 1.5, self.first_content_s)


@dataclass
class Attempt:
    route: Route
    plan: ParamPlan
    started: float = field(default_factory=time.monotonic)
    path: str = ""
    outcome: str = ""
    message: str = ""
    first_content_ms: int | None = None
    dropped: list[str] = field(default_factory=list)
    param_notes: tuple[str, ...] = ()
    sent_params: dict[str, Any] = field(default_factory=dict)
    thinking_dropped: list[str] = field(default_factory=list)

    def as_json(self) -> dict[str, Any]:
        return {
            "route": str(self.route.uuid),
            "account": str(self.route.account.uuid),
            "provider": self.route.account.provider,
            "upstream_model": self.route.upstream_model,
            "path": self.path,
            "outcome": self.outcome,
            "message": clipped(self.message, 300),
            "ms": int((time.monotonic() - self.started) * 1000),
            "first_content_ms": self.first_content_ms,
        }


@dataclass
class Call:
    entry: Entry
    interface: Interface
    call_uuid: UUID = field(default_factory=uuid7)
    started: float = field(default_factory=time.monotonic)
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    summary: RequestSummary | None = None
    grant: Grant | None = None
    routes: list[Route] = field(default_factory=list)
    attempts: list[Attempt] = field(default_factory=list)
    committed: bool = False
    usage: Usage = field(default_factory=Usage)
    output_tokens: float = 0
    first_content_ms: int | None = None
    status: str = "ok"
    error: GatewayError | None = None

    def attempt(self, route: Route, plan: ParamPlan) -> Attempt:
        attempt = Attempt(route, plan)
        self.attempts.append(attempt)
        return attempt

    def commit(self, attempt: Attempt) -> None:
        self.committed = True
        attempt.first_content_ms = int((time.monotonic() - attempt.started) * 1000)
        self.first_content_ms = int((time.monotonic() - self.started) * 1000)

    @property
    def session_key(self) -> str | None:
        if self.interface is not Interface.CHAT:
            return None
        if self.summary and self.summary.session_key:
            return self.summary.session_key
        if self.grant and self.grant.key.kind == "user":
            return str(self.grant.key.key_uuid)
        return None


@dataclass
class Answer:
    status: int = 200
    body: bytes | None = None
    stream: AsyncGenerator[bytes] | None = None
    headers: dict[str, str] = field(default_factory=dict)


class ErrorMapper:
    @staticmethod
    def from_failures(
        call: Call,
        *,
        routes_exist: bool,
        cooling_retry_after_s: float | None = None,
    ) -> GatewayError:
        failures = [a for a in call.attempts if a.outcome and a.outcome != "ok"]
        model = call.summary.model if call.summary else ""
        if not routes_exist:
            return GatewayError(
                ErrorCategory.NO_ROUTE,
                MSG_NO_ROUTE,
                detail=t("call.noRoutes", model=model),
                no_retry=True,
            )
        if not failures:
            if cooling_retry_after_s is not None:
                return GatewayError(
                    ErrorCategory.MODEL_BUSY,
                    MSG_BUSY,
                    no_retry=True,
                    retry_after_s=cooling_retry_after_s,
                    detail=t("call.allCooling"),
                )
            return GatewayError(
                ErrorCategory.NO_ROUTE,
                MSG_NO_ROUTE,
                detail=t("call.accountsDown"),
                no_retry=True,
            )
        kinds = {a.outcome for a in failures}
        last = failures[-1]
        if kinds <= {FailureKind.RATE_LIMITED.value}:
            return GatewayError(
                ErrorCategory.MODEL_BUSY,
                MSG_BUSY,
                no_retry=True,
                retry_after_s=cooling_retry_after_s,
                detail=last.message,
            )
        if kinds <= {FailureKind.NO_BALANCE.value, FailureKind.AUTH_FAILED.value}:
            return GatewayError(
                ErrorCategory.NO_ROUTE, MSG_NO_ROUTE, no_retry=True, detail=last.message
            )
        switched = len(failures) > 1
        if last.outcome == "timeout":
            return GatewayError(
                ErrorCategory.UPSTREAM_TIMEOUT, MSG_UPSTREAM, no_retry=switched, detail=last.message
            )
        return GatewayError(
            ErrorCategory.UPSTREAM_ERROR, MSG_UPSTREAM, no_retry=switched, detail=last.message
        )

    @staticmethod
    def rejected(failure: UpstreamFailure) -> GatewayError:
        _, message = _upstream_message(failure)
        if failure.kind is FailureKind.CONTEXT_LENGTH_EXCEEDED:
            return GatewayError.context_length_exceeded(
                message or failure.message, detail=failure.message
            )
        return GatewayError(
            ErrorCategory.BAD_REQUEST,
            message or t("call.upstreamRejected"),
            upstream_body=failure.body,
            detail=failure.message,
        )

    @staticmethod
    def interrupted(detail: str) -> GatewayError:
        return GatewayError(
            ErrorCategory.INTERRUPTED, MSG_INTERRUPTED, no_retry=True, detail=detail
        )


def _upstream_message(failure: UpstreamFailure) -> tuple[str, str]:
    from ..provider.dialect import error_fields

    kind, _, message = error_fields(failure.body)
    return kind, message


def _outcome(failure: UpstreamFailure) -> str:
    return "timeout" if failure.timeout else failure.kind.value


class StreamCommitPump:
    def __init__(self, call: Call, upstream: UpstreamCall, timeouts: Timeouts) -> None:
        self._call = call
        self._pieces = upstream.pieces().__aiter__()
        self._t = timeouts
        self._held: list[bytes] = []
        self.failure: UpstreamFailure | None = None
        self.error: GatewayError | None = None

    async def wait_before_commit(self, timeout_s: float) -> AsyncGenerator[bytes]:
        deadline = time.monotonic() + timeout_s
        while self.failure is None:
            task = asyncio.ensure_future(self._pieces.__anext__())
            try:
                while not task.done():
                    left = deadline - time.monotonic()
                    if left <= 0:
                        self.failure = UpstreamFailure(
                            FailureKind.OVERLOADED, t("call.firstContentTimeout"), timeout=True
                        )
                        break
                    done, _ = await asyncio.wait({task}, timeout=min(self._t.keepalive_s, left))
                    if not done:
                        yield KEEPALIVE
            finally:
                if not task.done():
                    task.cancel()
            if self.failure is not None:
                break
            try:
                piece: Piece = task.result()
            except StopAsyncIteration:
                self.failure = UpstreamFailure(FailureKind.OVERLOADED, t("call.emptyAnswer"))
                break
            except UpstreamError as exc:
                self.failure = exc.failure
                break
            except Exception as exc:
                self.failure = UpstreamFailure(
                    FailureKind.OVERLOADED, t("call.readFailed", problem=repr(exc))
                )
                break
            if piece.info.failure is not None:
                self.failure = piece.info.failure
                break
            self._absorb(piece)
            if piece.data:
                self._held.append(piece.data)
            if piece.info.is_content:
                break

    async def pump_after_commit(self) -> AsyncGenerator[bytes]:
        for data in self._held:
            yield data
        while True:
            idle_deadline = time.monotonic() + self._t.idle_s
            task = asyncio.ensure_future(self._pieces.__anext__())
            timed_out = False
            try:
                while not task.done():
                    left = idle_deadline - time.monotonic()
                    if left <= 0:
                        timed_out = True
                        break
                    done, _ = await asyncio.wait({task}, timeout=min(self._t.keepalive_s, left))
                    if not done:
                        yield KEEPALIVE
            finally:
                if not task.done():
                    task.cancel()
            if timed_out:
                self.error = ErrorMapper.interrupted(t("call.stalled", count=round(self._t.idle_s)))
                break
            try:
                piece = task.result()
            except StopAsyncIteration:
                break
            except Exception as exc:
                self.error = ErrorMapper.interrupted(t("call.readFailed", problem=repr(exc)))
                break
            self._absorb(piece)
            if piece.info.failure is not None:
                self.error = ErrorMapper.interrupted(piece.info.failure.message)
                if piece.data:
                    yield piece.data
                    self.error.detail = t("call.passedOn", detail=self.error.detail)
                    self._call.error, self._call.status = self.error, "interrupted"
                    self.error = None
                break
            if piece.data:
                yield piece.data

    def _absorb(self, piece: Piece) -> None:
        call = self._call
        if piece.info.usage is not None:
            call.usage = call.usage.merge(piece.info.usage)
        call.output_tokens += piece.info.output_tokens


class Invocation:
    def __init__(
        self,
        admission: Admission,
        capability: CapabilityGate,
        routing: RouteSelector,
        fmt: FormatGateway,
        metering: Metering,
        timeouts: Timeouts | Callable[[], Timeouts] | None = None,
        background: Background | None = None,
    ) -> None:
        self.admission = admission
        self.capability = capability
        self.routing = routing
        self.fmt = fmt
        self.metering = metering
        self._timeouts = timeouts or Timeouts()
        self._background = background or Background()

    @property
    def t(self) -> Timeouts:
        t = self._timeouts
        return t() if callable(t) else t

    async def call(
        self,
        entry: Entry,
        interface: Interface,
        secret: str | None,
        body: Mapping[str, Any],
        headers: Mapping[str, str],
    ) -> Answer:
        call = Call(entry, interface)
        call.summary = self.fmt.read(entry, body, headers, interface)
        try:
            call.grant = await self.admission.admit(
                secret, call.summary.model, interface, consume_rpm=False
            )
        except GatewayError as err:
            self._finish(call, err)
            raise
        TenantScope.bind(call.grant.tenant_uuid)
        try:
            self.capability.check(call.summary.model, call.grant.model.caps, call.summary)
            call.routes = self.fmt.routes_for(
                entry, call.summary.model, call.grant.model.routes, summary=call.summary
            )
            await self.admission.consume_rpm(call.grant)
        except GatewayError as err:
            self._finish(call, err)
            raise
        if call.summary.stream:
            return Answer(stream=self._stream(call, body, headers), headers=_stream_headers())
        return await self._once(call, body, headers)

    async def _once(
        self, call: Call, body: Mapping[str, Any], headers: Mapping[str, str]
    ) -> Answer:
        assert call.grant and call.summary
        routes = call.routes
        tried: set[UUID] = set()
        total_deadline = call.started + self.t.effective_total_first_s
        try:
            while len(call.attempts) < self.t.max_attempts:
                remaining_total = total_deadline - time.monotonic()
                if remaining_total <= 0 and call.attempts:
                    break
                route = await self.routing.pick(routes, call.session_key, tried=tried)
                if route is None:
                    break
                tried.add(route.uuid)
                attempt = call.attempt(
                    route, self.capability.plan(call.grant.model.caps, route, call.summary)
                )
                timeout_s = min(self._first_timeout(route), max(remaining_total, 0.05))
                upstream: UpstreamCall | None = None
                try:
                    upstream = await self._open(
                        call, attempt, body, headers, stream=False, read_timeout_s=timeout_s
                    )
                    data, usage = await asyncio.wait_for(upstream.read(), timeout_s)
                except GatewayError:
                    raise
                except (UpstreamError, TimeoutError) as exc:
                    failure = _failure_of(exc)
                    if not await self._failed(attempt, failure):
                        raise ErrorMapper.rejected(failure) from None
                    continue
                finally:
                    if upstream is not None:
                        await upstream.aclose()
                call.commit(attempt)
                attempt.outcome = "ok"
                call.usage = usage
                answer = Answer(body=json.dumps(data, ensure_ascii=False).encode())
                self._finish(call)
                return answer
            retry_after = await self.routing.cooling_retry_after(routes) if routes else None
            raise ErrorMapper.from_failures(
                call, routes_exist=bool(routes), cooling_retry_after_s=retry_after
            )
        except GatewayError as err:
            self._finish(call, err)
            raise

    async def _stream(
        self, call: Call, body: Mapping[str, Any], headers: Mapping[str, str]
    ) -> AsyncGenerator[bytes]:
        assert call.grant and call.summary
        routes = call.routes
        tried: set[UUID] = set()
        sent = False
        completed = False
        upstream: UpstreamCall | None = None
        error: GatewayError | None = None
        total_deadline = call.started + self.t.effective_total_first_s
        try:
            while True:
                remaining_total = total_deadline - time.monotonic()
                route = (
                    await self.routing.pick(routes, call.session_key, tried=tried)
                    if len(call.attempts) < self.t.max_attempts
                    and (remaining_total > 0 or not call.attempts)
                    else None
                )
                if route is None:
                    retry_after = await self.routing.cooling_retry_after(routes) if routes else None
                    error = ErrorMapper.from_failures(
                        call, routes_exist=bool(routes), cooling_retry_after_s=retry_after
                    )
                    break
                tried.add(route.uuid)
                attempt = call.attempt(
                    route, self.capability.plan(call.grant.model.caps, route, call.summary)
                )
                attempt_timeout = min(self._first_timeout(route), max(remaining_total, 0.05))
                try:
                    upstream = await self._open(
                        call,
                        attempt,
                        body,
                        headers,
                        stream=True,
                        read_timeout_s=attempt_timeout,
                    )
                except GatewayError as err:
                    error = err
                    break
                except UpstreamError as exc:
                    if await self._failed(attempt, exc.failure):
                        continue
                    error = ErrorMapper.rejected(exc.failure)
                    break

                pump = StreamCommitPump(call, upstream, self.t)
                async with aclosing(pump.wait_before_commit(attempt_timeout)) as waiting:
                    async for data in waiting:
                        sent = True
                        yield data
                if pump.failure is not None:
                    await upstream.aclose()
                    upstream = None
                    if await self._failed(attempt, pump.failure):
                        continue
                    error = ErrorMapper.rejected(pump.failure)
                    break

                call.commit(attempt)
                attempt.outcome = "ok"
                sent = True
                async with aclosing(pump.pump_after_commit()) as passing:
                    async for data in passing:
                        yield data
                error = pump.error
                break

            if error is not None:
                if not sent:
                    raise error
                call.error, call.status = error, ("interrupted" if call.committed else "error")
                yield self.fmt.error_event(call.entry, error)
            completed = True
        except asyncio.CancelledError:
            call.status = "interrupted"
            call.error = ErrorMapper.interrupted(t("call.callerLeft"))
            raise
        except GatewayError as err:
            call.error, call.status = err, "error"
            raise
        finally:
            if not completed and call.error is None:
                call.error = ErrorMapper.interrupted(t("call.callerLeft"))
                call.status = "interrupted" if call.committed else "error"
            if upstream is not None:
                try:
                    await upstream.aclose()
                except Exception:
                    logger.debug("关上游连接失败", exc_info=True)
            self._finish(call, call.error)

    async def count_tokens(
        self, entry: Entry, secret: str | None, body: Mapping[str, Any], headers: Mapping[str, str]
    ) -> dict[str, Any]:
        summary = self.fmt.read(entry, body, headers, Interface.CHAT)
        grant = await self.admission.admit(secret, summary.model, Interface.CHAT, consume_rpm=False)
        TenantScope.bind(grant.tenant_uuid)
        routes = self.fmt.routes_for(entry, summary.model, grant.model.routes, summary=summary)
        session_key = summary.session_key or (
            str(grant.key.key_uuid) if grant.key.kind == "user" else None
        )
        route = await self.routing.pick(routes, session_key)
        if route is not None and route.account.endpoints.get(Format.ANTHROPIC):
            plan = self.capability.plan(grant.model.caps, route, summary)
            try:
                return await self.fmt.count_tokens(body, headers, route, plan)
            except UpstreamError:
                logger.info("上游数 token 失败，改为估算", exc_info=True)
        return {"input_tokens": summary.approx_input_tokens, "estimated": True}

    def _first_timeout(self, route: Route) -> float:
        return route.account.first_content_timeout_s or self.t.first_content_s

    async def _open(
        self,
        call: Call,
        attempt: Attempt,
        body: Mapping[str, Any],
        headers: Mapping[str, str],
        *,
        stream: bool,
        read_timeout_s: float | None = None,
    ) -> UpstreamCall:
        assert call.summary
        upstream = await self.fmt.open(
            call.entry,
            call.interface,
            body,
            headers,
            attempt.route,
            attempt.plan,
            model=call.summary.model,
            stream=stream,
            read_timeout_s=read_timeout_s or self._first_timeout(attempt.route),
            has_documents=call.summary.has_documents,
        )
        attempt.path = "direct" if upstream.path.direct else f"convert:{upstream.path.upstream}"
        attempt.dropped = upstream.dropped
        attempt.param_notes = upstream.param_notes
        attempt.sent_params = upstream.sent_params
        attempt.thinking_dropped = upstream.thinking_dropped
        return upstream

    async def _failed(self, attempt: Attempt, failure: UpstreamFailure) -> bool:
        attempt.outcome = _outcome(failure)
        attempt.message = failure.message
        verdict = await self.routing.report(attempt.route, failure)
        logger.info(
            "线路失败：%s %s → %s（%s）",
            attempt.route.account.provider,
            attempt.route.upstream_model,
            attempt.outcome,
            "换下一条" if verdict.switch else "不换",
        )
        return verdict.switch

    def _finish(self, call: Call, error: GatewayError | None = None) -> None:
        if error is not None and call.error is None:
            call.error = error
            call.status = "interrupted" if call.committed else "error"
        grant, summary = call.grant, call.summary
        usage = call.usage
        if call.committed and (usage.output == 0 or call.status != "ok"):
            usage = UsageEstimator.estimate(
                usage,
                input_tokens=summary.approx_input_tokens if summary else 0,
                output_tokens=ceil(call.output_tokens),
            )
            call.usage = usage
        price = grant.model.price if grant else None
        cost = self.metering.settle(usage, price) if price else Decimal(0)
        if grant is None:
            return
        if grant.market_lease is not None:
            with TenantScope.isolated():
                self._background.spawn(self.admission.release(grant), name="释放市场模型的并发格")
        if cost:
            with TenantScope.isolated():
                self._background.spawn(self.admission.settle(grant, cost), name="累加花费")
        self.metering.record(
            CallRecord(
                call_uuid=call.call_uuid,
                tenant_uuid=grant.tenant_uuid,
                started_at=call.started_at,
                model=summary.model if summary else "",
                entry_format=call.entry.value,
                status=call.status,
                duration_ms=int((time.monotonic() - call.started) * 1000),
                key_uuid=grant.key.key_uuid,
                key_kind=grant.key.kind,
                session_key=summary.session_key if summary else None,
                error_category=call.error.category.value if call.error else None,
                attempts=[a.as_json() for a in call.attempts],
                first_content_ms=call.first_content_ms,
                usage=usage,
                price=grant.model.price,
                cost=cost,
                notes=_notes(call),
            )
        )


def _notes(call: Call) -> dict[str, Any]:
    notes: dict[str, Any] = {}
    if call.summary is not None and call.summary.params:
        notes["params_in"] = dict(call.summary.params)
    if call.attempts:
        last = call.attempts[-1]
        if last.plan.notes or last.param_notes:
            notes["params"] = [*last.plan.notes, *last.param_notes]
        if last.sent_params:
            notes["params_out"] = last.sent_params
        if last.dropped:
            notes["dropped"] = last.dropped
        if last.thinking_dropped:
            notes["thinking_dropped"] = {
                "count": len(last.thinking_dropped),
                "reasons": sorted(set(last.thinking_dropped)),
            }
    if call.error is not None and call.error.detail:
        notes["error"] = clipped(call.error.detail, 500)
    return notes


def _failure_of(exc: Exception) -> UpstreamFailure:
    if isinstance(exc, UpstreamError):
        return exc.failure
    return UpstreamFailure(FailureKind.OVERLOADED, t("call.upstreamTimeout"), timeout=True)


def _stream_headers() -> dict[str, str]:
    return {"cache-control": "no-cache", "x-accel-buffering": "no"}
