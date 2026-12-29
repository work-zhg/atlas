from __future__ import annotations

import asyncio
import contextvars
from collections.abc import Awaitable, Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any
from uuid import UUID

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import AccessControl, CallerDenied, Operation
from ..audit import AuditAction, AuditLog, Outcome, RequestMeta
from ..crypto import CryptoFailure, CryptoService
from ..errors import Forbidden, KmsError, TooLarge, Unavailable
from ..i18n import t
from ..keys import Key
from ..wiring import Kms
from .deps import request_id, uuid_header

__all__ = ["CryptoDesk", "Done", "Item", "Merger"]

MERGE_MAX = 100
AT_ONCE = 2

type Done[T] = tuple[T, int | None, dict[str, Any] | None]
type Work[T] = Callable[[CryptoService, Key], Awaitable[Done[T]]]


@dataclass(frozen=True)
class Item[T]:
    code: str | None
    version: int | None
    work: Work[T]


@dataclass(eq=False)
class _Call:
    meta: RequestMeta
    denied: CallerDenied | None
    op: Operation
    action: AuditAction
    items: Sequence[Item[Any]]
    done: asyncio.Future[list[Any]] = field(
        default_factory=lambda: asyncio.get_running_loop().create_future()
    )

    @property
    def caller(self) -> str:
        return self.meta.caller_code or ""

    def answer(self, result: list[Any] | Exception) -> None:
        if self.done.done():
            return
        if isinstance(result, Exception):
            self.done.set_exception(result)
        else:
            self.done.set_result(result)


class Merger:
    def __init__(
        self,
        run: Callable[[list[_Call]], Awaitable[None]],
        *,
        at_once: int = AT_ONCE,
        most: int = MERGE_MAX,
    ) -> None:
        self._run = run
        self._at_once = at_once
        self._most = most
        self._waiting: list[_Call] = []
        self._runners: set[asyncio.Task[None]] = set()

    async def submit(self, call: _Call) -> list[Any]:
        self._waiting.append(call)
        if len(self._runners) < self._at_once:
            runner = asyncio.create_task(self._drain(), context=contextvars.Context())
            self._runners.add(runner)
            runner.add_done_callback(self._runners.discard)
        return await call.done

    async def _drain(self) -> None:
        while batch := self._take():
            try:
                await self._run(batch)
            except Exception as exc:
                for call in batch:
                    call.answer(exc)

    def _take(self) -> list[_Call]:
        self._waiting = [c for c in self._waiting if not c.done.done()]
        size, count = 0, 0
        for call in self._waiting:
            if count and size + len(call.items) > self._most:
                break
            size, count = size + len(call.items), count + 1
        batch, self._waiting = self._waiting[:count], self._waiting[count:]
        return batch


class CryptoDesk:
    def __init__(self, kms: Kms) -> None:
        self._kms = kms
        self._merger = Merger(self._run)

    async def handle[T](
        self, request: Request, *, op: Operation, action: AuditAction, items: Sequence[Item[T]]
    ) -> list[T | KmsError]:
        meta = RequestMeta(
            caller_code=(request.headers.get("x-caller-app") or "").strip()[:64] or None,
            actor_uid=uuid_header(request, "x-uid"),
            tenant_uuid=uuid_header(request, "x-tenant-id"),
            request_id=request_id(),
            instance=self._kms.settings.instance,
        )
        denied = None
        try:
            meta = replace(meta, caller_code=AccessControl.caller(request.headers))
        except CallerDenied as d:
            denied = d
        return await self._merger.submit(_Call(meta, denied, op, action, items))

    async def _run(self, calls: list[_Call]) -> None:
        kms = self._kms
        allowed = [c for c in calls if c.denied is None]
        async with kms.sessions() as session:
            audit, access = AuditLog(session), kms.access(session)
            keys = await kms.keys(session).by_codes(
                item.code for call in allowed for item in call.items if item.code
            )
            granted = await access.granted(
                {call.caller for call in allowed}, [k.key_uuid for k in keys.values()]
            )
            await kms.vault(session).prefetch(
                version
                for call in allowed
                for version in _versions(call, keys, granted.get((call.caller, call.op), ()))
            )
            crypto = kms.crypto(session)
            answers: list[list[Any] | Exception] = []
            # 逐个：密钥、授权、材料上面已经一次取齐，这里只在内存里加解密
            for call in calls:
                try:
                    answers.append(await _answer(call, keys, granted, crypto, audit))
                except Exception as exc:
                    answers.append(exc)
            await _commit(session)
        for call, answer in zip(calls, answers, strict=True):
            call.answer(answer)


async def _answer(
    call: _Call,
    keys: Mapping[str, Key],
    granted: Mapping[tuple[str, Operation], Collection[UUID]],
    crypto: CryptoService,
    audit: AuditLog,
) -> list[Any]:
    if call.denied is not None:
        for item in call.items:
            audit.record(
                call.meta,
                call.action,
                key_code=item.code[:64] if item.code else None,
                version=item.version,
                outcome=Outcome.DENIED,
                reason=call.denied.reason,
            )
        raise call.denied.error
    mine = granted.get((call.caller, call.op), ())
    out: list[Any] = []
    # 逐个：只在内存里加解密，要用的已经一次取齐；一条不成不影响别的
    for item in call.items:
        key = keys.get(item.code) if item.code else None
        used, params, outcome, reason = item.version, None, Outcome.OK, None
        result: Any
        try:
            if item.code is None:
                raise CryptoFailure(
                    "DECRYPT_FAILED",
                    "malformed",
                    t("crypto.decryptFailed"),
                )
            AccessControl.authorize(
                call.caller, key.key_uuid if key else None, item.code, call.op, mine
            )
            assert key is not None
            result, used, params = await item.work(crypto, key)
        except CallerDenied as d:
            result, outcome, reason = d.error, Outcome.DENIED, d.reason
        except CryptoFailure as f:
            denied = f.code in ("KEY_DISABLED", "VERSION_UNUSABLE")
            result, reason = _public(f), f.reason
            outcome = Outcome.DENIED if denied else Outcome.FAILED
            used = f.version if f.version is not None else item.version
        except Unavailable as e:
            result, outcome, reason = e, Outcome.FAILED, e.code.lower()[:64]
        audit.record(
            call.meta,
            call.action,
            key_uuid=key.key_uuid if key else None,
            key_code=key.code if key else (item.code[:64] if item.code else None),
            version=used,
            outcome=outcome,
            reason=reason,
            params=params,
        )
        out.append(result)
    return out


def _versions(
    call: _Call, keys: Mapping[str, Key], granted: Collection[UUID]
) -> Iterator[tuple[UUID, int]]:
    for item in call.items:
        key = keys.get(item.code) if item.code else None
        if key is None or key.key_uuid not in granted:
            continue
        yield key.key_uuid, key.primary_version
        written = key.version(item.version) if item.version is not None else None
        if written is not None and written.can_decrypt():
            yield key.key_uuid, written.version


def _public(f: CryptoFailure) -> KmsError:
    if f.code == "TOO_LARGE":
        return TooLarge(f.code, f.message)
    if f.code == "DECRYPT_FAILED":
        return KmsError(f.code, f.message)
    details: dict[str, Any] = {}
    if f.version is not None:
        details["version"] = f.version
    if f.state:
        details["state"] = f.state
    return Forbidden(f.code, f.message, **details)


async def _commit(session: AsyncSession) -> None:
    try:
        await session.commit()
    except Exception as exc:
        await session.rollback()
        raise Unavailable("AUDIT_FAILED", t("crypto.auditFailed")) from exc
