from __future__ import annotations

import asyncio
import base64
import logging
from collections.abc import Mapping, Sequence
from typing import Any

import numpy as np
from opentelemetry import trace
from sqlalchemy.ext.asyncio import AsyncSession

from ..models.embedding import EmbeddingModel
from ..ragdoc import text_hash
from .repository import IndexRepository

__all__ = ["CachedEmbedder"]

logger = logging.getLogger(__name__)


def _record_usage(tokens: int, *, cached: int | None = None) -> None:
    span = trace.get_current_span()
    if not span.is_recording():
        return
    attrs = getattr(span, "attributes", None) or {}
    if tokens:
        prev = int(attrs.get("knowledge.embedding.tokens") or 0)
        span.set_attribute("knowledge.embedding.tokens", prev + tokens)
    if cached is not None:
        prev = int(attrs.get("knowledge.embedding.cached") or 0)
        span.set_attribute("knowledge.embedding.cached", prev + cached)


def _pack(vec: list[float]) -> bytes:
    return np.asarray(vec, dtype="<f4").tobytes()


def _unpack(raw: bytes) -> list[float]:
    return [float(x) for x in np.frombuffer(raw, dtype="<f4")]


def _pack_text(vec: list[float]) -> str:
    return base64.b64encode(_pack(vec)).decode("ascii")


def _unpack_text(raw: str | bytes) -> list[float]:
    return _unpack(base64.b64decode(raw))


class CachedEmbedder:
    def __init__(self, model: EmbeddingModel, *, redis: Any = None, query_ttl_s: int = 600) -> None:
        self._model = model
        self._redis = redis
        self._ttl = query_ttl_s

    @property
    def model(self) -> EmbeddingModel:
        return self._model

    async def embed_documents(
        self, session: AsyncSession, texts: list[str], *, batch: int = 32
    ) -> list[list[float]]:
        repo = IndexRepository(session)
        hashes = [text_hash(t) for t in texts]
        found: dict[str, list[float]] = {}
        unique = list(dict.fromkeys(hashes))
        for i in range(0, len(unique), 500):
            raws = await repo.cached(self._model.provider, self._model.model, unique[i : i + 500])
            found.update({h: _unpack(raw) for h, raw in raws.items()})

        missing = [
            (h, t) for h, t in dict(zip(hashes, texts, strict=True)).items() if h not in found
        ]
        tokens = 0
        for i in range(0, len(missing), batch):
            part = missing[i : i + batch]
            vectors, used = await asyncio.to_thread(self._embed, [t for _, t in part])
            tokens += used
            for (h, _), vec in zip(part, vectors, strict=True):
                found[h] = vec
            await repo.put_cache(
                self._model.provider, self._model.model, {h: _pack(found[h]) for h, _ in part}
            )
        _record_usage(tokens, cached=len(unique) - len(missing))
        return [found[h] for h in hashes]

    def _embed(self, texts: list[str]) -> tuple[list[list[float]], int]:
        with_usage = getattr(self._model, "embed_with_usage", None)
        if with_usage is not None:
            return with_usage(texts)
        return self._model.embed_documents(texts), 0

    async def embed_query(self, text: str) -> list[float]:
        return (await self.embed_queries([text]))[text]

    async def embed_queries(self, texts: Sequence[str]) -> dict[str, list[float]]:
        found = await self._cached({text: self._query_key(text) for text in texts})
        missing = [text for text in dict.fromkeys(texts) if text not in found]
        if not missing:
            trace.get_current_span().set_attribute("knowledge.embedding.cache_hit", True)
            return found
        if getattr(self._model, "embed_with_usage", None) is not None:
            vecs, used = await asyncio.to_thread(
                self._model.embed_with_usage,  # type: ignore[attr-defined]
                missing,
                query=True,
            )
            _record_usage(used)
        else:
            vecs = await asyncio.to_thread(lambda: [self._model.embed_query(t) for t in missing])
        fresh = dict(zip(missing, vecs, strict=True))
        if self._redis is not None:
            try:
                async with self._redis.pipeline(transaction=False) as pipe:
                    for text, vec in fresh.items():
                        pipe.set(self._query_key(text), _pack_text(vec), ex=self._ttl)
                    await pipe.execute()
            except Exception:
                logger.warning("查询向量缓存写入失败", exc_info=True)
        return found | fresh

    def _query_key(self, text: str) -> str:
        return f"kb:qemb:v2:{self._model.provider}:{self._model.model}:{text_hash(text)}"

    async def _cached(self, keys: Mapping[str, str]) -> dict[str, list[float]]:
        if self._redis is None or not keys:
            return {}
        try:
            async with self._redis.pipeline(transaction=False) as pipe:
                for key in keys.values():
                    pipe.get(key)
                    pipe.expire(key, self._ttl)
                raws = (await pipe.execute())[::2]
            return {t: _unpack_text(raw) for t, raw in zip(keys, raws, strict=True) if raw}
        except Exception:
            logger.warning("查询向量缓存读取失败", exc_info=True)
            return {}
