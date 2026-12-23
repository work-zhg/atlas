"""向量与重排模型。

    EmbeddingModel   同步接口（CPU 推理），由调用方放线程里跑
    FastEmbedModel   fastembed 本地 ONNX（开发与小规模）
    远程提供方        openai_compatible 向量、cohere_compatible / tei 重排（remote_models.py）
    带缓存的向量化    CachedEmbedder（index/embed_cache.py）

★ 模型对象进程级缓存：加载一次要几百毫秒到几秒，且占内存。
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from typing import Any, Protocol

import numpy as np
from atlas_appconfig import ConfigKey

from ..errors import Invalid
from .llm import Breaker

__all__ = [
    "DEFAULT_EMBEDDING_MODEL",
    "EmbeddingModel",
    "FastEmbedModel",
    "ModelHub",
    "Reranker",
]

logger = logging.getLogger(__name__)

#: 新建知识库（没指定向量模型时）用的模型。★ 远程模型不可用时建库会失败（加载要探测维度），
#: 清空就回到本地模型
DEFAULT_EMBEDDING_MODEL = ConfigKey(
    "embedding.default_model",
    str,
    default="",
    description=(
        "新建知识库默认的向量模型（模型平台上的名字，如 qwen3-embedding-4b）；空 = 镜像里的本地模型"
    ),
)


class EmbeddingModel(Protocol):
    provider: str
    model: str
    dim: int

    def embed_documents(self, texts: list[str]) -> list[list[float]]: ...
    def embed_query(self, text: str) -> list[float]: ...


class Reranker(Protocol):
    model: str

    def rerank(self, query: str, texts: list[str]) -> list[float]: ...


def _to_list(vec: Any) -> list[float]:
    return [float(x) for x in np.asarray(vec, dtype=np.float32).tolist()]


def _open_local(factory: Callable[..., Any], model: str, cache_dir: str | None, **kw: Any) -> Any:
    """本地模型先用镜像里预装的（在只读目录里，不联网），没有再下载到 cache_dir。"""
    try:
        return factory(model_name=model, local_files_only=True, **kw)
    except ValueError:  # fastembed 找不到模型时抛的就是它
        return factory(model_name=model, cache_dir=cache_dir, **kw)


class FastEmbedModel:
    provider = "fastembed"

    def __init__(self, model: str, cache_dir: str | None, threads: int | None = None) -> None:
        """threads：每次推理用几个线程（None = 核数）。"""
        from fastembed import TextEmbedding

        self.model = model
        self._impl = _open_local(TextEmbedding, model, cache_dir, threads=threads)
        self.dim = len(next(iter(self._impl.embed(["dim"]))))

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [_to_list(v) for v in self._impl.embed(texts)]

    def embed_query(self, text: str) -> list[float]:
        return _to_list(next(iter(self._impl.query_embed(text))))


class FastEmbedReranker:
    def __init__(self, model: str, cache_dir: str | None) -> None:
        from fastembed.rerank.cross_encoder import TextCrossEncoder

        self.model = model
        self._impl = _open_local(TextCrossEncoder, model, cache_dir)

    def rerank(self, query: str, texts: list[str]) -> list[float]:
        # 交叉编码输出 logit，sigmoid 归一到 0~1，才能和分数阈值比较
        scores = np.asarray(list(self._impl.rerank(query, texts)), dtype=np.float64)
        return [float(x) for x in 1.0 / (1.0 + np.exp(-scores))]


class ModelHub:
    """按 (provider, model) 取模型；测试注入假实现。"""

    def __init__(
        self,
        *,
        cache_dir: str | None = None,
        remote: dict[str, dict[str, Any]] | None = None,
        threads: int | None = None,
    ) -> None:
        """remote：{"embedding": {base_url, api_key, timeout_s}, "rerank": {...}}，没配就不支持。
        threads：本地向量模型每次推理的线程数（None = 核数）。"""
        self._cache_dir = cache_dir
        self._threads = threads
        self._remote = remote or {}
        self._embeddings: dict[tuple[str, str], EmbeddingModel] = {}
        self._rerankers: dict[tuple[str, str], Reranker] = {}
        #: 远程模型的熔断状态，按模型。★ 放在这里而不是模型对象上：模型不可用时加载（探测维度）
        #: 就会失败、对象不会缓存，熔断状态要跨过这些失败留下来
        self._breakers: dict[tuple[str, str, str], Breaker] = {}
        self._lock = threading.Lock()

    def embedding(self, provider: str, model: str) -> EmbeddingModel:
        key = (provider, model)
        with self._lock:
            hit = self._embeddings.get(key)
            if hit is not None:
                return hit
            logger.info("加载向量模型 %s/%s", provider, model)
            impl: EmbeddingModel
            if provider == "fastembed":
                impl = FastEmbedModel(model, self._cache_dir, self._threads)
            elif provider == "openai_compatible":
                from .remote_models import RemoteEmbedding

                impl = RemoteEmbedding(
                    model,
                    breaker=self._breaker("embedding", provider, model),
                    **self._remote_cfg("embedding"),
                )
            else:
                raise Invalid(f"不支持的向量模型提供方：{provider}")
            self._embeddings[key] = impl
            return impl

    def reranker(self, model: str, provider: str = "fastembed") -> Reranker:
        key = (provider, model)
        with self._lock:
            hit = self._rerankers.get(key)
            if hit is not None:
                return hit
            impl: Reranker
            if provider == "fastembed":
                logger.info("加载重排模型 %s（首次使用会下载）", model)
                impl = FastEmbedReranker(model, self._cache_dir)
            elif provider in ("cohere_compatible", "tei"):
                from .remote_models import RemoteReranker

                impl = RemoteReranker(
                    model,
                    provider=provider,
                    breaker=self._breaker("rerank", provider, model),
                    **self._remote_cfg("rerank"),
                )
            else:
                raise Invalid(f"不支持的重排提供方：{provider}")
            self._rerankers[key] = impl
            return impl

    def _breaker(self, kind: str, provider: str, model: str) -> Breaker:
        return self._breakers.setdefault((kind, provider, model), Breaker())

    def _remote_cfg(self, kind: str) -> dict[str, Any]:
        cfg = self._remote.get(kind) or {}
        if not cfg.get("base_url"):
            client = (
                "ATLAS_KB_EMBEDDING_CLIENT" if kind == "embedding" else "ATLAS_KB_RERANK_CLIENT"
            )
            raise Invalid(f"远程模型要经模型平台（ATLAS_KB_MODEL_PLATFORM_URL 与 {client}）")
        return cfg

    def register_embedding(self, impl: EmbeddingModel) -> None:
        self._embeddings[(impl.provider, impl.model)] = impl

    def register_reranker(self, impl: Reranker) -> None:
        self._rerankers[(getattr(impl, "provider", "fastembed"), impl.model)] = impl
