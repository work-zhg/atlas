"""加解密接口（c4-model/kms/component-server.html）：只在集群内，API 网关不登记。

    POST /v1/encrypt    {key, plaintext}   → {ciphertext, key, version}
    POST /v1/decrypt    {ciphertext}       → {plaintext, key, version}
    POST /v1/rewrap     {ciphertext}       → {ciphertext, version, rewrapped}
    POST /v1/data-keys  {key}              → {plaintext, ciphertext, version}
    POST /v1/decrypt/batch、/v1/rewrap/batch  {ciphertexts}      → {items}：逐条的结果或 error，
    POST /v1/encrypt/batch                    {key, plaintexts}  → {items}  和请求里的顺序一致

明文在线路上是 base64。每个请求：认调用方（X-Caller-App）→ 按编码（或密文头）取密钥 → 查授权 →
加解密 → 记审计。被拒、失败的也记，审计和这次请求同步写：写不进去这次请求就失败（503）。
★ 不用请求级的事务依赖：被拒的请求也要先把审计提交了再回 403。
"""

from __future__ import annotations

import base64
import binascii
from collections.abc import Awaitable, Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Annotated, Any, TypedDict
from uuid import UUID

from fastapi import APIRouter, Request, Response
from pydantic import AfterValidator, BaseModel, Field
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


def _require_b64(v: str) -> str:
    try:
        base64.b64decode(v, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError("plaintext 要 base64") from exc
    return v


Plaintext = Annotated[str, AfterValidator(_require_b64)]


class EncryptIn(BaseModel):
    key: str = Field(max_length=64)
    plaintext: Plaintext


class CiphertextIn(BaseModel):
    ciphertext: str = Field(max_length=200_000)


#: 批量接口一次最多几条
BATCH_MAX = 100


class PlaintextsIn(BaseModel):
    key: str = Field(max_length=64)
    plaintexts: list[Plaintext] = Field(max_length=BATCH_MAX)


class CiphertextsIn(BaseModel):
    ciphertexts: list[Annotated[str, Field(max_length=200_000)]] = Field(max_length=BATCH_MAX)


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


class EncryptedOut(TypedDict):
    ciphertext: str
    key: str
    version: int


class DecryptedOut(TypedDict):
    #: base64
    plaintext: str
    key: str
    version: int


class RewrappedOut(TypedDict):
    ciphertext: str
    version: int
    #: 本来就是主版本加密的：原样还回来，不用存
    rewrapped: bool


class DataKeyOut(TypedDict):
    #: base64。只在内存里用，用完就丢；存的是 ciphertext
    plaintext: str
    ciphertext: str
    version: int


class ItemFault(TypedDict):
    #: 单条接口这时会回的状态码
    status: int
    code: str
    message: str
    details: dict[str, Any]


class ItemFailedOut(TypedDict):
    error: ItemFault


class BatchOut[T](TypedDict):
    """和请求里的条目一一对应：每条要么是单条接口的响应，要么是 error。"""

    items: list[T | ItemFailedOut]


#: 做完的结果，审计里记的版本和补充说明
type _Done[T] = tuple[T, int | None, dict[str, Any] | None]
type Work[T] = Callable[[CryptoService, Key], Awaitable[_Done[T]]]


@dataclass(frozen=True)
class _Item[T]:
    """请求里的一条：用哪把密钥的哪个版本、做什么。code 为空 = 密文头解不开。"""

    code: str | None
    version: int | None
    work: Work[T]


async def _handle[T](
    request: Request, *, op: Operation, action: AuditAction, items: Sequence[_Item[T]]
) -> list[T | KmsError]:
    """逐条的结果或失败原因，和 items 一一对应。单条接口就是只有一条的批量（_only）。

    ★ 一条没过（没授权、解不开、版本停用）不影响别的；认不出调用方是整个请求被拒。
    ★ 密钥、授权、材料各查一次库，不随条数增长；审计一条一行，和这次请求一起提交。
    """
    kms: Kms = request.app.state.kms
    meta = RequestMeta(
        caller_code=(request.headers.get("x-caller-app") or "").strip()[:64] or None,
        actor_uid=uuid_header(request, "x-uid"),
        tenant_uuid=uuid_header(request, "x-tenant-id"),
        request_id=request_id(),
        instance=kms.settings.instance,
    )
    async with kms.sessions() as session:
        audit = AuditLog(session)
        access = kms.access(session)
        try:
            caller = access.caller(request.headers)
        except CallerDenied as d:
            for item in items:
                audit.record(
                    meta,
                    action,
                    key_code=item.code[:64] if item.code else None,
                    version=item.version,
                    outcome=Outcome.DENIED,
                    reason=d.reason,
                )
            await _commit(session)
            raise d.error from None
        meta = replace(meta, caller_code=caller)
        keys = await kms.keys(session).by_codes(item.code for item in items if item.code)
        granted = await access.granted(caller, [k.key_uuid for k in keys.values()], op)
        await kms.vault(session).prefetch(_versions(items, keys, granted))
        crypto = kms.crypto(session)
        out: list[T | KmsError] = []
        # 逐个：密钥、授权、材料上面已经一次取齐，这里只在内存里加解密
        for item in items:
            key = keys.get(item.code) if item.code else None
            used, params, outcome, reason = item.version, None, Outcome.OK, None
            result: T | KmsError
            try:
                if item.code is None:
                    raise CryptoFailure(
                        "DECRYPT_FAILED",
                        "malformed",
                        "解不开：密文不对（被改过、截断了，或不是 KMS 的密文）",
                    )
                access.authorize(caller, key.key_uuid if key else None, item.code, op, granted)
                assert key is not None
                result, used, params = await item.work(crypto, key)
            except CallerDenied as d:
                result, outcome, reason = d.error, Outcome.DENIED, d.reason
            except CryptoFailure as f:
                denied = f.code in ("KEY_DISABLED", "VERSION_UNUSABLE")
                result, reason = _public(f), f.reason
                outcome = Outcome.DENIED if denied else Outcome.FAILED
                used = f.version if f.version is not None else item.version
            except Unavailable as e:  # 材料或根密钥出了问题：记下来，这一条回 503
                result, outcome, reason = e, Outcome.FAILED, e.code.lower()[:64]
            audit.record(
                meta,
                action,
                key_uuid=key.key_uuid if key else None,
                key_code=key.code if key else (item.code[:64] if item.code else None),
                version=used,
                outcome=outcome,
                reason=reason,
                params=params,
            )
            out.append(result)
        await _commit(session)
        return out


def _versions(
    items: Sequence[_Item[Any]], keys: Mapping[str, Key], granted: Collection[UUID]
) -> Iterator[tuple[UUID, int]]:
    """这一批会用到哪些版本的材料：密文写的那个版本，和主版本（加密、换新用）。"""
    for item in items:
        key = keys.get(item.code) if item.code else None
        if key is None or key.key_uuid not in granted:
            continue
        yield key.key_uuid, key.primary_version
        written = key.version(item.version) if item.version is not None else None
        if written is not None and written.can_decrypt():
            yield key.key_uuid, written.version


def _only[T](results: list[T | KmsError]) -> T:
    [result] = results
    if isinstance(result, KmsError):
        raise result from None
    return result


def _rows[T](results: list[T | KmsError]) -> BatchOut[T]:
    return {"items": [_failed(r) if isinstance(r, KmsError) else r for r in results]}


def _failed(exc: KmsError) -> ItemFailedOut:
    return {
        "error": {
            "status": exc.status_code,
            "code": exc.code,
            "message": exc.message,
            "details": exc.details,
        }
    }


async def _commit(session: AsyncSession) -> None:
    try:
        await session.commit()
    except Exception as exc:
        await session.rollback()
        raise Unavailable("AUDIT_FAILED", "审计写不进去，这次请求不做") from exc


def _parse(text: str) -> Ciphertext | None:
    """解不开头的返回 None：和「被改过」一样回 DECRYPT_FAILED，不说是哪种原因。"""
    try:
        return Ciphertext.parse(text)
    except MalformedCiphertext:
        return None


def _decrypt(text: str) -> _Item[DecryptedOut]:
    ct = _parse(text)

    async def work(c: CryptoService, key: Key) -> _Done[DecryptedOut]:
        assert ct is not None
        plain = await c.decrypt(key, ct)
        return {"plaintext": _b64(plain), "key": key.code, "version": ct.version}, ct.version, None

    return _Item(ct.code if ct else None, ct.version if ct else None, work)


def _rewrap(text: str) -> _Item[RewrappedOut]:
    ct = _parse(text)

    async def work(c: CryptoService, key: Key) -> _Done[RewrappedOut]:
        assert ct is not None
        sealed, changed = await c.rewrap(key, ct)
        out: RewrappedOut = {
            "ciphertext": str(sealed.ciphertext),
            "version": sealed.version,
            "rewrapped": changed,
        }
        # 审计里的版本是读的那个（旧版本）：「最近一次解密」据此判断旧版本还有没有人用
        return out, ct.version, ({"to": sealed.version} if changed else None)

    return _Item(ct.code if ct else None, ct.version if ct else None, work)


def _encrypt(code: str, text: str) -> _Item[EncryptedOut]:
    plain = base64.b64decode(text)

    async def work(c: CryptoService, key: Key) -> _Done[EncryptedOut]:
        sealed = await c.encrypt(key, plain)
        return (
            {"ciphertext": str(sealed.ciphertext), "key": key.code, "version": sealed.version},
            sealed.version,
            None,
        )

    return _Item(code, None, work)


@router.post("/encrypt")
async def encrypt(body: EncryptIn, request: Request) -> EncryptedOut:
    items = [_encrypt(body.key, body.plaintext)]
    return _only(
        await _handle(request, op=Operation.ENCRYPT, action=AuditAction.ENCRYPT, items=items)
    )


@router.post("/encrypt/batch")
async def encrypt_batch(body: PlaintextsIn, request: Request) -> BatchOut[EncryptedOut]:
    """用同一把密钥加密多条。逐条给结果。"""
    items = [_encrypt(body.key, text) for text in body.plaintexts]
    return _rows(
        await _handle(request, op=Operation.ENCRYPT, action=AuditAction.ENCRYPT, items=items)
    )


@router.post("/decrypt")
async def decrypt(body: CiphertextIn, request: Request, response: Response) -> DecryptedOut:
    response.headers.update(_NO_STORE)
    items = [_decrypt(body.ciphertext)]
    return _only(
        await _handle(request, op=Operation.DECRYPT, action=AuditAction.DECRYPT, items=items)
    )


@router.post("/decrypt/batch")
async def decrypt_batch(
    body: CiphertextsIn, request: Request, response: Response
) -> BatchOut[DecryptedOut]:
    """一次解开多条（一个会话要用的全部凭据）。逐条给结果，一条解不开不影响别的。"""
    response.headers.update(_NO_STORE)
    items = [_decrypt(text) for text in body.ciphertexts]
    return _rows(
        await _handle(request, op=Operation.DECRYPT, action=AuditAction.DECRYPT, items=items)
    )


@router.post("/rewrap")
async def rewrap(body: CiphertextIn, request: Request) -> RewrappedOut:
    items = [_rewrap(body.ciphertext)]
    return _only(
        await _handle(request, op=Operation.REWRAP, action=AuditAction.REWRAP, items=items)
    )


@router.post("/rewrap/batch")
async def rewrap_batch(body: CiphertextsIn, request: Request) -> BatchOut[RewrappedOut]:
    """一次换新多条（轮换以后，应用的维护任务分批换自己表里的密文）。逐条给结果。"""
    items = [_rewrap(text) for text in body.ciphertexts]
    return _rows(
        await _handle(request, op=Operation.REWRAP, action=AuditAction.REWRAP, items=items)
    )


@router.post("/data-keys")
async def data_key(body: DataKeyIn, request: Request, response: Response) -> DataKeyOut:
    response.headers.update(_NO_STORE)

    async def work(c: CryptoService, key: Key) -> _Done[DataKeyOut]:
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

    item = _Item(body.key, None, work)
    return _only(
        await _handle(request, op=Operation.DATA_KEY, action=AuditAction.DATA_KEY, items=[item])
    )
