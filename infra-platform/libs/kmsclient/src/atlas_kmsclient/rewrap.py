from __future__ import annotations

import logging
from collections.abc import AsyncIterable, AsyncIterator, Callable, Iterable
from typing import TypeVar

from .client import KmsClient
from .errors import KmsError

__all__ = ["RewrapJob"]

logger = logging.getLogger(__name__)

K = TypeVar("K")


class RewrapJob:
    def __init__(self, client: KmsClient) -> None:
        self.client = client

    async def run(
        self,
        rows: Iterable[tuple[K, str]] | AsyncIterable[tuple[K, str]],
        save: Callable[[K, str], None],
        batch: int = 100,
    ) -> int:
        changed = 0
        chunk: list[tuple[K, str]] = []

        async def flush() -> None:
            nonlocal changed
            news = await self.client.rewrap_many([ct for _, ct in chunk])
            for (key, old), new in zip(chunk, news, strict=True):
                if isinstance(new, KmsError):
                    logger.warning("%s 的密文换不了新，跳过：%s", key, new)
                elif new != old:
                    save(key, new)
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
