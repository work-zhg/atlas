"""加解密接口（c4-model/kms/component-server.html）：只在集群内，API 网关不登记。

    POST /v1/encrypt    {key, plaintext}   → {ciphertext, key, version}
    POST /v1/decrypt    {ciphertext}       → {plaintext, key, version}
    POST /v1/rewrap     {ciphertext}       → {ciphertext, version, rewrapped}
    POST /v1/data-keys  {key}              → {plaintext, ciphertext, version}

明文在线路上是 base64。每个请求：认调用方（X-Caller-App）→ 按编码（或密文头）取密钥 → 查授权 →
加解密 → 记审计。被拒、失败的也记，审计和这次请求同步写：写不进去这次请求就失败（503）。
★ 不用请求级的事务依赖：被拒的请求也要先把审计提交了再回 403。
"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Awaitable, Callable
from dataclasses import replace
from typing import Any

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from ..access import CallerDenied, Operation
from ..audit import AuditAction, AuditLog, Outcome, RequestMeta
from ..crypto import Ciphertext, CryptoFailure, CryptoService, MalformedCiphertext
from ..errors import Forbidden, KmsError, TooLarge, Unavailable
from ..keys import Key
from ..wiring import Kms
from .deps import request_id, uuid_header

router = APIRouter(prefix="/v1", tags=["crypto"])

_NO_STORE = {"Cache-Control": "no-store"}


class EncryptIn(BaseModel):
    key: str = Field(max_length=64)
    #: base64
    plaintext: str

    @field_validator("plaintext")
    @classmethod
    def _b64(cls, v: str) -> str:
        try:
            base64.b64decode(v, validate=True)
        except (binascii.Error, ValueError) as exc:
            raise ValueError("plaintext 要 base64") from exc
        return v


class CiphertextIn(BaseModel):
    ciphertext: str = Field(max_length=200_000)


class DataKeyIn(BaseModel):
    key: str = Field(max_length=64)


def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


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


Work = Callable[
    [CryptoService, Key], Awaitable[tuple[dict[str, Any], int | None, dict[str, Any] | None]]
]


async def _handle(
    request: Request,
    *,
    op: Operation,
    action: AuditAction,
    code: str | None,
    version: int | None,
    malformed: bool,
    work: Work,
) -> dict[str, Any]:
    kms: Kms = request.app.state.kms
    raw_caller = (request.headers.get("x-caller-app") or "").strip()[:64] or None
    meta = RequestMeta(
        caller_code=raw_caller,
        actor_uid=uuid_header(request, "x-uid"),
        tenant_uuid=uuid_header(request, "x-tenant-id"),
        request_id=request_id(request),
        instance=kms.settings.instance,
    )
    async with kms.sessions() as session:
        audit = AuditLog(session)
        #: 取到的密钥（uuid，编码）先抄下来：回滚之后 ORM 对象就不能再读了
        found: tuple[Any, str] | None = None

        def record(
            outcome: Outcome, reason: str | None = None, v: int | None = None, **kw: Any
        ) -> None:
            audit.record(
                meta,
                action,
                key_uuid=found[0] if found else None,
                key_code=found[1] if found else (code[:64] if code else None),
                version=v if v is not None else version,
                outcome=outcome,
                reason=reason,
                **kw,
            )

        try:
            access = kms.access(session)
            caller = access.caller(request.headers)
            meta = replace(meta, caller_code=caller)
            if malformed or code is None:
                raise CryptoFailure(
                    "DECRYPT_FAILED",
                    "malformed",
                    "解不开：密文不对（被改过、截断了，或不是 KMS 的密文）",
                )
            key = await kms.keys(session).by_code(code)
            found = (key.key_uuid, key.code) if key else None
            await access.authorize(caller, key.key_uuid if key else None, code, op)
            assert key is not None
            result, used, params = await work(kms.crypto(session), key)
            record(Outcome.OK, v=used, params=params)
        except CallerDenied as d:
            record(Outcome.DENIED, d.reason)
            await _commit(session)
            raise d.error from None
        except CryptoFailure as f:
            denied = f.code in ("KEY_DISABLED", "VERSION_UNUSABLE")
            record(Outcome.DENIED if denied else Outcome.FAILED, f.reason, v=f.version)
            await _commit(session)
            raise _public(f) from None
        except Unavailable as e:
            # 材料或根密钥出了问题：记下来再回 503
            await session.rollback()
            record(Outcome.FAILED, e.code.lower()[:64])
            await _commit(session)
            raise
        await _commit(session)
        return result


async def _commit(session: AsyncSession) -> None:
    try:
        await session.commit()
    except Exception as exc:
        await session.rollback()
        raise Unavailable("AUDIT_FAILED", "审计写不进去，这次请求不做") from exc


def _parse(text: str) -> tuple[Ciphertext | None, bool]:
    try:
        return Ciphertext.parse(text), False
    except MalformedCiphertext:
        return None, True


@router.post("/encrypt")
async def encrypt(body: EncryptIn, request: Request) -> dict[str, Any]:
    plain = base64.b64decode(body.plaintext)

    async def work(c: CryptoService, key: Key):  # type: ignore[no-untyped-def]
        sealed = await c.encrypt(key, plain)
        return (
            {"ciphertext": str(sealed.ciphertext), "key": key.code, "version": sealed.version},
            sealed.version,
            None,
        )

    return await _handle(
        request,
        op=Operation.ENCRYPT,
        action=AuditAction.ENCRYPT,
        code=body.key,
        version=None,
        malformed=False,
        work=work,
    )


@router.post("/decrypt")
async def decrypt(body: CiphertextIn, request: Request, response: Response) -> dict[str, Any]:
    ct, malformed = _parse(body.ciphertext)
    response.headers.update(_NO_STORE)

    async def work(c: CryptoService, key: Key):  # type: ignore[no-untyped-def]
        assert ct is not None
        plain = await c.decrypt(key, ct)
        return {"plaintext": _b64(plain), "key": key.code, "version": ct.version}, ct.version, None

    return await _handle(
        request,
        op=Operation.DECRYPT,
        action=AuditAction.DECRYPT,
        code=ct.code if ct else None,
        version=ct.version if ct else None,
        malformed=malformed,
        work=work,
    )


@router.post("/rewrap")
async def rewrap(body: CiphertextIn, request: Request) -> dict[str, Any]:
    ct, malformed = _parse(body.ciphertext)

    async def work(c: CryptoService, key: Key):  # type: ignore[no-untyped-def]
        assert ct is not None
        sealed, changed = await c.rewrap(key, ct)
        out = {
            "ciphertext": str(sealed.ciphertext),
            "version": sealed.version,
            "rewrapped": changed,
        }
        # 审计里的版本是读的那个（旧版本）：「最近一次解密」据此判断旧版本还有没有人用
        return out, ct.version, ({"to": sealed.version} if changed else None)

    return await _handle(
        request,
        op=Operation.REWRAP,
        action=AuditAction.REWRAP,
        code=ct.code if ct else None,
        version=ct.version if ct else None,
        malformed=malformed,
        work=work,
    )


@router.post("/data-keys")
async def data_key(body: DataKeyIn, request: Request, response: Response) -> dict[str, Any]:
    response.headers.update(_NO_STORE)

    async def work(c: CryptoService, key: Key):  # type: ignore[no-untyped-def]
        dk = await c.data_key(key)
        return (
            {
                "plaintext": _b64(dk.plaintext),
                "ciphertext": str(dk.ciphertext),
                "version": dk.ciphertext.version,
            },
            dk.ciphertext.version,
            None,
        )

    return await _handle(
        request,
        op=Operation.DATA_KEY,
        action=AuditAction.DATA_KEY,
        code=body.key,
        version=None,
        malformed=False,
        work=work,
    )
