"""调用编排（c4-model/modelgateway/code-gateway-invocation.html）：一次调用的流程，自己不含规则。

    读共同信息 → 准入与预算 → 查能力 → 按入口筛线路 → 扣每分钟配额 → 选线路 → 按线路算参数 → 发出
    → 等第一段内容（提交点）→ 读一段写一段 → 记用量、累加花费

★ 提交点是「第一段内容到了」，不是上游返回 200：之前出的错（包括 200 之后流里来的过载）照样换线路，
  调用方只看到保活注释；之后出的错只能在流里报错结束。
★ 跨多次尝试设有总首字截止时间（total_first_content_s），防止 4 条慢线路叠加挂住数十分钟；
  提交之后两段之间若上游长考（如拼大工具参数），按 keepalive_s 持续写保活注释防反向代理断连，
  超过 idle_s 才判卡住中断。
★ 网关已经换过线路仍然失败时，告诉 SDK 不要再重试（官方 SDK 认 x-should-retry: false）；
  只有一条线路（没换成）时不说，交给 SDK 重试。
"""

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
from typing import Any
from uuid import UUID

from atlas_base import uuid7
from atlas_lifecycle import Background
from atlas_tenancy import TenantScope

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

MSG_BUSY = "模型繁忙，请稍后重试或换个模型"
MSG_NO_ROUTE = "这个模型暂时用不了，请换个模型"
MSG_UPSTREAM = "系统忙不过来了，请稍后再试"
MSG_INTERRUPTED = "回答中断了，请重试"


@dataclass(frozen=True)
class Timeouts:
    first_content_s: float = 600.0
    #: 跨多次换线路等待第一段内容的总上限；None = 默认按 1.5 倍 first_content_s 封顶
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
    #: 按写法渲染参数时的说明、实际写进上游请求的参数字段
    param_notes: tuple[str, ...] = ()
    sent_params: dict[str, Any] = field(default_factory=dict)

    def as_json(self) -> dict[str, Any]:
        return {
            "route": str(self.route.uuid),
            "account": str(self.route.account.uuid),
            "provider": self.route.account.provider,
            "upstream_model": self.route.upstream_model,
            "path": self.path,
            "outcome": self.outcome,
            "message": self.message[:300],
            "ms": int((time.monotonic() - self.started) * 1000),
            "first_content_ms": self.first_content_ms,
        }


@dataclass
class Call:
    """一次调用从进门到结束的全部事实；计量按它算费用、写调用记录。"""

    entry: Entry
    interface: Interface
    call_uuid: UUID = field(default_factory=uuid7)
    started: float = field(default_factory=time.monotonic)
    started_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    summary: RequestSummary | None = None
    grant: Grant | None = None
    #: 这个入口能走的线路（不转换的入口只留同格式的）
    routes: list[Route] = field(default_factory=list)
    attempts: list[Attempt] = field(default_factory=list)
    committed: bool = False
    usage: Usage = field(default_factory=Usage)
    output_chars: int = 0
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
        """对话带了会话标识按会话粘连；个人 Key 未带标识时按 Key 粘连；
        客户端无会话调用与向量、重排返回 None，走加权随机负载均衡。"""
        if self.interface is not Interface.CHAT:
            return None
        if self.summary and self.summary.session_key:
            return self.summary.session_key
        if self.grant and self.grant.key.kind == "user":
            return str(self.grant.key.key_uuid)
        return None


@dataclass
class Answer:
    """给入口的结果：流式时是逐段的字节，非流式时是整个回答体。"""

    status: int = 200
    body: bytes | None = None
    stream: AsyncGenerator[bytes] | None = None
    headers: dict[str, str] = field(default_factory=dict)


class ErrorMapper:
    """把各种失败归成统一的类别和给用户的话。"""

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
                detail=f"模型 {model} 没有配置线路",
                no_retry=True,
            )
        if not failures:
            if cooling_retry_after_s is not None:
                return GatewayError(
                    ErrorCategory.MODEL_BUSY,
                    MSG_BUSY,
                    no_retry=True,
                    retry_after_s=cooling_retry_after_s,
                    detail="全部可用线路都在限流冷却中（半开保护拦截并发重试）",
                )
            return GatewayError(
                ErrorCategory.NO_ROUTE,
                MSG_NO_ROUTE,
                detail="线路的账号都停用或异常（余额不足、密钥失效）",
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
        # ★ 只有真的换过线路才叫 SDK 别重试：只有一条线路时网关一次也没换成，
        #   同一线路的偶发失败（空流、过载）交给 SDK 退避重试
        #   （2026-11-20 MiniMax 偶发空流，单线路直接回「别重试」，长任务整个失败）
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
        """上游说这个请求不行（换线路也没用）：太长的单独一类，其余原样返回上游的错误体。"""
        _, message = _upstream_message(failure)
        if failure.kind is FailureKind.CONTEXT_LENGTH_EXCEEDED:
            return GatewayError.context_length_exceeded(
                message or failure.message, detail=failure.message
            )
        return GatewayError(
            ErrorCategory.BAD_REQUEST,
            message or "请求有误（上游拒绝）",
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
    """流式回答的提交点：第一段正文、思考或工具调用出现之前，一个字节的内容都不写出去——这时失败还能换
    线路；之后读一段写一段，不能再换。两边空等时都定期发 `: keepalive`。"""

    def __init__(self, call: Call, upstream: UpstreamCall, timeouts: Timeouts) -> None:
        self._call = call
        self._pieces = upstream.pieces().__aiter__()
        self._t = timeouts
        #: 提交前压着的段（message_start 等），提交时一起写出
        self._held: list[bytes] = []
        #: 提交前失败了：由调用方决定换不换线路
        self.failure: UpstreamFailure | None = None
        #: 提交后断了：只能在流里发错误事件
        self.error: GatewayError | None = None

    async def wait_before_commit(self, timeout_s: float) -> AsyncGenerator[bytes]:
        """等到第一段内容，或者 failure。只会写出保活注释。"""
        deadline = time.monotonic() + timeout_s
        while self.failure is None:
            task = asyncio.ensure_future(self._pieces.__anext__())
            try:
                while not task.done():
                    left = deadline - time.monotonic()
                    if left <= 0:
                        self.failure = UpstreamFailure(
                            FailureKind.OVERLOADED, "等不到第一段内容（超时）", timeout=True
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
                self.failure = UpstreamFailure(FailureKind.OVERLOADED, "上游没给任何内容就结束了")
                break
            except UpstreamError as exc:
                self.failure = exc.failure
                break
            except Exception as exc:
                self.failure = UpstreamFailure(
                    FailureKind.OVERLOADED, f"读上游的回答时出错：{exc!r}"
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
        """压着的先写出，再把剩下的逐段透传；断了看 error。"""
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
                self.error = ErrorMapper.interrupted(
                    f"两段之间超过 {self._t.idle_s:.0f} 秒没有新内容"
                )
                break
            try:
                piece = task.result()
            except StopAsyncIteration:
                break
            except Exception as exc:
                self.error = ErrorMapper.interrupted(f"读上游的回答时出错：{exc!r}")
                break
            self._absorb(piece)
            if piece.info.failure is not None:
                self.error = ErrorMapper.interrupted(piece.info.failure.message)
                if piece.data:  # 上游的错误事件本身已经是入口格式，原样转出
                    yield piece.data
                    self.error.detail += "（已转给调用方）"
                    self._call.error, self._call.status = self.error, "interrupted"
                    self.error = None
                break
            if piece.data:
                yield piece.data

    def _absorb(self, piece: Piece) -> None:
        call = self._call
        if piece.info.usage is not None:
            call.usage = call.usage.merge(piece.info.usage)
        if piece.info.is_content and piece.data:
            call.output_chars += max(len(piece.data) - 60, 1)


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
        """timeouts 给函数时每次调用都取一次：超时是系统参数，运营中心改了下一次调用就用新的。
        background：记花费、释放并发格在这里面做，停机时等它们做完。"""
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

    # ── 入口 ───────────────────────────────────────────────────────────

    async def call(
        self,
        entry: Entry,
        interface: Interface,
        secret: str | None,
        body: Mapping[str, Any],
        headers: Mapping[str, str],
    ) -> Answer:
        """跑一次调用。流式时返回逐段的字节（第一段之前的错误直接抛 GatewayError）。"""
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

    # ── 非流式 ─────────────────────────────────────────────────────────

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

    # ── 流式 ───────────────────────────────────────────────────────────

    async def _stream(
        self, call: Call, body: Mapping[str, Any], headers: Mapping[str, str]
    ) -> AsyncGenerator[bytes]:
        """逐段的字节。还没写出任何东西时出错就抛 GatewayError（入口回正常的错误状态码），
        写出过（哪怕只是保活注释）就只能在流里发错误事件。"""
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

                # ── 提交点之前：压住不含内容的段，等第一段内容；定期发保活注释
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

                # ── 提交：压着的连同第一段一起写出，之后读一段写一段（长间隔期间持续发保活注释）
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
            call.error = ErrorMapper.interrupted("调用方断开了")
            raise
        except GatewayError as err:
            call.error, call.status = err, "error"
            raise
        finally:
            if not completed and call.error is None:
                # 调用方断开（写失败、生成器被关掉）：不再计费，记成中途中断
                call.error = ErrorMapper.interrupted("调用方断开了")
                call.status = "interrupted" if call.committed else "error"
            if upstream is not None:
                try:
                    await upstream.aclose()
                except Exception:
                    logger.debug("关上游连接失败", exc_info=True)
            self._finish(call, call.error)

    # ── 数 token（Claude Code 会调） ───────────────────────────────────

    async def count_tokens(
        self, entry: Entry, secret: str | None, body: Mapping[str, Any], headers: Mapping[str, str]
    ) -> dict[str, Any]:
        """有 Anthropic 地址的线路转给上游数；没有就按字符估算。不计费、不扣 RPM、不写记录。"""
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

    # ── 小步骤 ─────────────────────────────────────────────────────────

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
        return upstream

    async def _failed(self, attempt: Attempt, failure: UpstreamFailure) -> bool:
        """记下这次尝试失败、交给线路判断；返回要不要换下一条线路。"""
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
        """记用量、累加花费、写调用记录。不 await 数据库：记录进队列，花费在后台加。"""
        if error is not None and call.error is None:
            call.error = error
            call.status = "interrupted" if call.committed else "error"
        grant, summary = call.grant, call.summary
        usage = call.usage
        if call.committed and (usage.output == 0 or call.status != "ok"):
            usage = UsageEstimator.estimate(
                usage,
                input_tokens=summary.approx_input_tokens if summary else 0,
                output_chars=call.output_chars,
            )
            call.usage = usage
        price = grant.model.price if grant else None
        cost = self.metering.settle(usage, price) if price else Decimal(0)
        if grant is None:
            return  # 没认出是谁（Key 无效）：没有租户可记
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
    """调用记录里的说明：收到的参数、实际发出的参数字段、去掉了哪些以及原因（排查「为什么没关思考」）。"""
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
    if call.error is not None and call.error.detail:
        notes["error"] = call.error.detail[:500]
    return notes


def _failure_of(exc: Exception) -> UpstreamFailure:
    if isinstance(exc, UpstreamError):
        return exc.failure
    return UpstreamFailure(FailureKind.OVERLOADED, "等不到上游的回答（超时）", timeout=True)


def _stream_headers() -> dict[str, str]:
    return {"cache-control": "no-cache", "x-accel-buffering": "no"}
