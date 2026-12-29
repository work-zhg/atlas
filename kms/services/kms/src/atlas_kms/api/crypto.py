from __future__ import annotations

import base64
import binascii
from collections.abc import Sequence
from typing import Annotated, Any, TypedDict

from fastapi import APIRouter, Request, Response
from pydantic import AfterValidator, BaseModel, Field

from ..access import Operation
from ..audit import AuditAction
from ..crypto import Ciphertext, CryptoService, MalformedCiphertext
from ..errors import KmsError
from ..i18n import t
from ..keys import Key
from .desk import CryptoDesk, Done, Item

router = APIRouter(prefix="/v1", tags=["crypto"])

_NO_STORE = {"Cache-Control": "no-store"}


def _require_b64(v: str) -> str:
    try:
        base64.b64decode(v, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ValueError(t("crypto.notBase64")) from exc
    return v


Plaintext = Annotated[str, AfterValidator(_require_b64)]


class EncryptIn(BaseModel):
    key: str = Field(max_length=64)
    plaintext: Plaintext


class CiphertextIn(BaseModel):
    ciphertext: str = Field(max_length=200_000)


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


class EncryptedOut(TypedDict):
    ciphertext: str
    key: str
    version: int


class DecryptedOut(TypedDict):
    plaintext: str
    key: str
    version: int


class RewrappedOut(TypedDict):
    ciphertext: str
    version: int
    rewrapped: bool


class DataKeyOut(TypedDict):
    plaintext: str
    ciphertext: str
    version: int


class ItemFault(TypedDict):
    status: int
    code: str
    message: str
    details: dict[str, Any]


class ItemFailedOut(TypedDict):
    error: ItemFault


class BatchOut[T](TypedDict):
    """和请求里的条目一一对应：每条要么是单条接口的响应，要么是 error。"""

    items: list[T | ItemFailedOut]


async def _handle[T](
    request: Request, *, op: Operation, action: AuditAction, items: Sequence[Item[T]]
) -> list[T | KmsError]:
    desk: CryptoDesk = request.app.state.crypto
    return await desk.handle(request, op=op, action=action, items=items)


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


def _parse(text: str) -> Ciphertext | None:
    try:
        return Ciphertext.parse(text)
    except MalformedCiphertext:
        return None


def _decrypt(text: str) -> Item[DecryptedOut]:
    ct = _parse(text)

    async def work(c: CryptoService, key: Key) -> Done[DecryptedOut]:
        assert ct is not None
        plain = await c.decrypt(key, ct)
        return {"plaintext": _b64(plain), "key": key.code, "version": ct.version}, ct.version, None

    return Item(ct.code if ct else None, ct.version if ct else None, work)


def _rewrap(text: str) -> Item[RewrappedOut]:
    ct = _parse(text)

    async def work(c: CryptoService, key: Key) -> Done[RewrappedOut]:
        assert ct is not None
        sealed, changed = await c.rewrap(key, ct)
        out: RewrappedOut = {
            "ciphertext": str(sealed.ciphertext),
            "version": sealed.version,
            "rewrapped": changed,
        }
        return out, ct.version, ({"to": sealed.version} if changed else None)

    return Item(ct.code if ct else None, ct.version if ct else None, work)


def _encrypt(code: str, text: str) -> Item[EncryptedOut]:
    plain = base64.b64decode(text)

    async def work(c: CryptoService, key: Key) -> Done[EncryptedOut]:
        sealed = await c.encrypt(key, plain)
        return (
            {"ciphertext": str(sealed.ciphertext), "key": key.code, "version": sealed.version},
            sealed.version,
            None,
        )

    return Item(code, None, work)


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

    async def work(c: CryptoService, key: Key) -> Done[DataKeyOut]:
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

    item = Item(body.key, None, work)
    return _only(
        await _handle(request, op=Operation.DATA_KEY, action=AuditAction.DATA_KEY, items=[item])
    )
