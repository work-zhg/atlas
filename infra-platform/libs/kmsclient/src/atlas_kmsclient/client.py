"""KmsClient：应用存机密前加密、用之前解密（c4-model/kms/code-client.html）。

    kms = KmsClient.http("http://atlas-kms.atlas-system:8110", caller="mcp-gateway")
    row.secret_kms = await kms.encrypt("mcp.upstream", secret)      # 一行密文，原样存
    row.secret_tail = secret[-4:]                                   # 页面显示 ••••a1f3 用
    token = await kms.decrypt(row.secret_kms)                       # SecretStr，用时再取值

★ 解密结果在进程内存里缓存 5 分钟（按密文的摘要）：同一条密文 5 分钟内只问一次 KMS。到期后再用就
  重新解；KMS 不可用时继续用旧值、打告警、1 分钟后再试 —— 已经用过的机密不受 KMS 故障影响，
  从没解过的这次失败。代价：从密钥上去掉调用方、停用版本，最多晚 5 分钟在应用里生效。
★ 不带加密上下文：encrypt 只要编码和明文，decrypt 只要密文。
★ 超过 32 KB 的数据用 seal / open：向 KMS 要一把一次性数据密钥，在本地加解密。
"""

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

#: 一条密文的结果：明文，或没解开的原因
Outcome = SecretStr | KmsError


@dataclass
class _Entry:
    value: SecretStr
    #: 到这个时刻（monotonic）之前直接用，不问 KMS
    fresh_until: float


class SecretCache:
    """解出来的明文（SecretStr），按密文的摘要存在进程内存里。

    不进 Redis：那等于把明文又存了一份。
    """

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
        #: 同一条密文同时只问一次 KMS（缓存到期那一刻常有一批请求一起来）
        self._inflight: dict[str, asyncio.Future[Outcome]] = {}

    async def load(
        self, ciphertexts: Iterable[str], loader: Callable[[list[str]], Awaitable[list[Outcome]]]
    ) -> dict[str, Outcome]:
        """密文 → 明文，或这一条为什么没解开。缓存里没有、过期了的合成一次 loader 调用；
        别人正在解的等它的结果。"""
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
                    if not fut.done():  # 这次请求中途被取消：等着它的人按「连不上」处理
                        fut.set_result(KmsError(KmsErrorKind.UNAVAILABLE, "解密的请求中断了"))
        for ciphertext, pending in others.items():
            out[ciphertext] = await asyncio.shield(pending)
        return out

    def _settle(self, key: str, outcome: Outcome) -> Outcome:
        """KMS 给的结果 → 交给调用方的：成了就放进缓存；连不上就用旧值；被拒就丢掉旧值。"""
        if not isinstance(outcome, KmsError):
            self._put(key, _Entry(outcome, self._clock() + self.ttl))
            return outcome
        if outcome.kind is not KmsErrorKind.UNAVAILABLE:
            # 被拒、解不开：收回授权、停用版本到这里生效，旧值不能再用
            self._entries.pop(key, None)
            return outcome
        hit = self._entries.get(key)
        if hit is None:
            return outcome
        # KMS 出故障：继续用旧值，1 分钟后再试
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
    except KmsError as exc:  # 整批没成：每条都是这个原因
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
        """连集群里的 KMS。

        caller 是出站写的 X-Caller-App（一般就是应用编码）；headers 取要透传的身份头。
        """
        api = HttpKmsApi(base_url, caller, timeout=timeout, headers=headers, transport=transport)
        return cls(api, cache=cache)

    async def aclose(self) -> None:
        close = getattr(self.api, "aclose", None)
        if close is not None:
            await close()

    async def encrypt(self, code: str, plaintext: str | bytes | SecretStr) -> str:
        """返回一行密文 kms:v1:<编码>:<版本>:<正文>，原样存进自己的表。"""
        if isinstance(plaintext, SecretStr):
            plaintext = plaintext.get_secret_value()
        raw = plaintext.encode() if isinstance(plaintext, str) else plaintext
        return await self.api.encrypt(code, raw)

    async def encrypt_many(self, code: str, plaintexts: Sequence[str | SecretStr]) -> list[str]:
        """用同一把密钥加密几条，一次请求，和给的顺序一致。有一条没成就整批抛。"""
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
        """拿回明文（UTF-8 文本）。5 分钟缓存；KMS 不可用时用旧值。"""
        outcome = (await self.decrypt_many([ciphertext]))[ciphertext]
        if isinstance(outcome, KmsError):
            raise outcome
        return outcome

    async def decrypt_many(self, ciphertexts: Iterable[str]) -> dict[str, SecretStr | KmsError]:
        """密文 → 明文，一次请求解完；没解开的是 KmsError，不影响别的。缓存规则同 decrypt。

        ★ 有几条要解就用它，不要循环调 decrypt。
        """
        return await self.cache.load(ciphertexts, self._open_all)

    async def _open_all(self, ciphertexts: list[str]) -> list[SecretStr | KmsError]:
        if len(ciphertexts) == 1:
            return [_text(await self.api.decrypt(ciphertexts[0]))]
        return [
            r if isinstance(r, KmsError) else _text(r)
            for r in await self.api.decrypt_many(ciphertexts)
        ]

    async def rewrap(self, ciphertext: str) -> str:
        """把旧版本的密文换成主版本加密的，明文不经过应用；已是主版本的原样返回。"""
        return await self.api.rewrap(ciphertext)

    async def rewrap_many(self, ciphertexts: Sequence[str]) -> list[str | KmsError]:
        """逐条的新密文，和给的顺序一致；没换成的是 KmsError。"""
        return await self.api.rewrap_many(ciphertexts) if ciphertexts else []

    async def seal(self, code: str, data: bytes) -> bytes:
        """大数据：要一把一次性数据密钥，本地加密，用完丢掉明文。返回要存的字节。"""
        plain_key, key_ct = await self.api.data_key(code)
        nonce = os.urandom(12)
        blob = SealedBlob(key_ct, nonce, b"")
        body = AESGCM(plain_key).encrypt(nonce, data, blob.aad())
        del plain_key
        return SealedBlob(key_ct, nonce, body).to_bytes()

    async def open(self, sealed: bytes) -> bytes:
        """seal 的反过程：数据密钥的密文走普通解密（授权、版本状态、审计照常），再在本地解开。"""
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
