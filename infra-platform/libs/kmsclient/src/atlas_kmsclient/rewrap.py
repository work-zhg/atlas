"""RewrapJob：轮换以后，把旧版本的密文换成主版本加密的（c4-model/kms/design-kms.html 原理 5）。

KMS 不知道密文存在哪些表里，所以换新由持有密文的应用做：每天跑一次，分批读出自己表里的密文，
调 KMS 的换新接口（明文不出 KMS），只写回变了的行。要换新授权，不需要解密授权。

    async def rows():
        for a in await repo.all_accounts():
            yield a.uuid, a.secret_kms

    n = await RewrapJob(kms).run(rows(), save=repo.set_secret_kms)

可以重复跑、中途停了接着跑：已经是主版本的 KMS 原样返回，不会再写。
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterable, AsyncIterator, Awaitable, Callable, Iterable
from typing import TypeVar

from .client import KmsClient

__all__ = ["RewrapJob"]

logger = logging.getLogger(__name__)

K = TypeVar("K")


class RewrapJob:
    def __init__(self, client: KmsClient) -> None:
        self.client = client

    async def run(
        self,
        rows: Iterable[tuple[K, str]] | AsyncIterable[tuple[K, str]],
        save: Callable[[K, str], Awaitable[None]],
        batch: int = 100,
    ) -> int:
        """rows：（行的标识，密文）；save：把新密文写回这一行。返回换了几条。"""
        changed = 0
        chunk: list[tuple[K, str]] = []

        async def flush() -> None:
            nonlocal changed
            news = await asyncio.gather(*(self.client.rewrap(ct) for _, ct in chunk))
            for (key, old), new in zip(chunk, news, strict=True):
                if new != old:
                    await save(key, new)
                    changed += 1
            chunk.clear()

        async for row in _aiter(rows):
            if not row[1]:
                continue
            chunk.append(row)
            if len(chunk) >= batch:
                await flush()
        if chunk:
            await flush()
        logger.info("换新完成：换了 %d 条", changed)
        return changed


async def _aiter[T](rows: Iterable[T] | AsyncIterable[T]) -> AsyncIterator[T]:
    if isinstance(rows, AsyncIterable):
        async for r in rows:
            yield r
    else:
        for r in rows:
            yield r
