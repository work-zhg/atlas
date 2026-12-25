from __future__ import annotations

import asyncio
import hashlib
import logging
import os
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

import httpx
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pydantic import SecretStr

from .api import HttpKmsApi, KmsApi
from .errors import KmsError, KmsErrorKind
from .sealed import SealedBlob

__all__ = ["KmsClient", "SecretCache"]

logger = logging.getLogger(__name__)

Outcome = SecretStr | KmsError


@dataclass
class _Entry:
    value: SecretStr
    fresh_until: float


class SecretCache:
    def __init__(
        self,
        *,
        ttl: float = 300.0,
        retry_after: float = 60.0,
        max_entries: int = 10_000,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.ttl = ttl
        self.retry_after = retry_after
        self.max_entries = max_entries
        self._clock = clock
        self._entries: dict[str, _Entry] = {}
        self._inflight: dict[str, asyncio.Future[Outcome]] = {}

    async def load(
        self, ciphertexts: Iterable[str], loader: Callable[[list[str]], Awaitable[list[Outcome]]]
    ) -> dict[str, Outcome]:
        out: dict[str, Outcome] = {}
        mine: dict[str, tuple[str, asyncio.Future[Outcome]]] = {}
        others: dict[str, asyncio.Future[Outcome]] = {}
        for ciphertext in dict.fromkeys(ciphertexts):
            key = hashlib.sha256(ciphertext.encode()).hexdigest()
            hit = self._entries.get(key)
            if hit is not None and self._clock() < hit.fresh_until:
                out[ciphertext] = hit.value
            elif (pending := self._inflight.get(key)) is not None:
                others[ciphertext] = pending
            else:
                fut: asyncio.Future[Outcome] = asyncio.get_running_loop().create_future()
                self._inflight[key] = fut
                mine[ciphertext] = (key, fut)
        if mine:
            try:
                loaded = await _load(loader, list(mine))
                for (ciphertext, (key, fut)), outcome in zip(mine.items(), loaded, strict=True):
                    out[ciphertext] = self._settle(key, outcome)
                    fut.set_result(out[ciphertext])
            finally:
                for key, fut in mine.values():
                    self._inflight.pop(key, None)
                    if not fut.done():
                        fut.set_result(KmsError(KmsErrorKind.UNAVAILABLE, "解密的请求中断了"))
        for ciphertext, pending in others.items():
            out[ciphertext] = await asyncio.shield(pending)
        return out

    def _settle(self, key: str, outcome: Outcome) -> Outcome:
        if not isinstance(outcome, KmsError):
            self._put(key, _Entry(outcome, self._clock() + self.ttl))
            return outcome
        if outcome.kind is not KmsErrorKind.UNAVAILABLE:
            self._entries.pop(key, None)
            return outcome
        hit = self._entries.get(key)
        if hit is None:
            return outcome
        logger.warning("KMS 不可用，继续用缓存里的旧值：%s", outcome.message)
        hit.fresh_until = self._clock() + self.retry_after
        return hit.value

    def _put(self, key: str, entry: _Entry) -> None:
        self._entries.pop(key, None)
        self._entries[key] = entry
        if len(self._entries) > self.max_entries:
            now = self._clock()
            for k in [k for k, e in self._entries.items() if e.fresh_until <= now]:
                del self._entries[k]
            while len(self._entries) > self.max_entries:
                del self._entries[next(iter(self._entries))]

    def clear(self) -> None:
        self._entries.clear()


async def _load(
    loader: Callable[[list[str]], Awaitable[list[Outcome]]], ciphertexts: list[str]
) -> list[Outcome]:
    try:
        return await loader(ciphertexts)
    except KmsError as exc:
        return [exc] * len(ciphertexts)


def _text(raw: bytes) -> Outcome:
    try:
        return SecretStr(raw.decode())
    except UnicodeDecodeError:
        return KmsError(KmsErrorKind.INVALID, "解出来的不是文本：二进制数据用 seal / open")


class KmsClient:
    def __init__(self, api: KmsApi, *, cache: SecretCache | None = None) -> None:
        self.api = api
        self.cache = cache or SecretCache()

    @classmethod
    def http(
        cls,
        base_url: str,
        caller: str,
        *,
        timeout: float = 5.0,
        headers: Callable[[], Mapping[str, str]] | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
        cache: SecretCache | None = None,
    ) -> KmsClient:
        api = HttpKmsApi(base_url, caller, timeout=timeout, headers=headers, transport=transport)
        return cls(api, cache=cache)

    async def aclose(self) -> None:
        close = getattr(self.api, "aclose", None)
        if close is not None:
            await close()

    async def encrypt(self, code: str, plaintext: str | bytes | SecretStr) -> str:
        if isinstance(plaintext, SecretStr):
            plaintext = plaintext.get_secret_value()
        raw = plaintext.encode() if isinstance(plaintext, str) else plaintext
        return await self.api.encrypt(code, raw)

    async def encrypt_many(self, code: str, plaintexts: Sequence[str | SecretStr]) -> list[str]:
        if not plaintexts:
            return []
        raw = [p.get_secret_value() if isinstance(p, SecretStr) else p for p in plaintexts]
        out: list[str] = []
        for sealed in await self.api.encrypt_many(code, [t.encode() for t in raw]):
            if isinstance(sealed, KmsError):
                raise sealed
            out.append(sealed)
        return out

    async def decrypt(self, ciphertext: str) -> SecretStr:
        outcome = (await self.decrypt_many([ciphertext]))[ciphertext]
        if isinstance(outcome, KmsError):
            raise outcome
        return outcome

    async def decrypt_many(self, ciphertexts: Iterable[str]) -> dict[str, SecretStr | KmsError]:
        return await self.cache.load(ciphertexts, self._open_all)

    async def _open_all(self, ciphertexts: list[str]) -> list[SecretStr | KmsError]:
        if len(ciphertexts) == 1:
            return [_text(await self.api.decrypt(ciphertexts[0]))]
        return [
            r if isinstance(r, KmsError) else _text(r)
            for r in await self.api.decrypt_many(ciphertexts)
        ]

    async def rewrap(self, ciphertext: str) -> str:
        return await self.api.rewrap(ciphertext)

    async def rewrap_many(self, ciphertexts: Sequence[str]) -> list[str | KmsError]:
        return await self.api.rewrap_many(ciphertexts) if ciphertexts else []

    async def seal(self, code: str, data: bytes) -> bytes:
        plain_key, key_ct = await self.api.data_key(code)
        nonce = os.urandom(12)
        blob = SealedBlob(key_ct, nonce, b"")
        body = AESGCM(plain_key).encrypt(nonce, data, blob.aad())
        del plain_key
        return SealedBlob(key_ct, nonce, body).to_bytes()

    async def open(self, sealed: bytes) -> bytes:
        try:
            blob = SealedBlob.from_bytes(sealed)
        except ValueError as exc:
            raise KmsError(KmsErrorKind.DECRYPT_FAILED, str(exc), code="DECRYPT_FAILED") from exc
        plain_key = await self.api.decrypt(blob.key_ciphertext)
        try:
            return AESGCM(plain_key).decrypt(blob.nonce, blob.body, blob.aad())
        except (InvalidTag, ValueError) as exc:
            raise KmsError(KmsErrorKind.DECRYPT_FAILED, "解不开", code="DECRYPT_FAILED") from exc
        finally:
            del plain_key
