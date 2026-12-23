"""远程向量与重排模型（doc/knowledge-enterprise-design.html §6.1）。

    RemoteEmbedding   POST {base}/embeddings（模型网关、TEI、vLLM、云厂商都兼容）
    RemoteReranker              cohere_compatible：POST {base}/rerank {model, query, documents}
                                                   → {results: [{index, relevance_score}]}
                                                   （Cohere / Jina / SiliconFlow / Xinference）
                                tei：POST {base}/rerank {query, texts} → [{index, score}]

★ 同步接口（与 fastembed 一致，调用方放线程里跑）；批量由调用方控制（CachedEmbedder 按批调用）。
★ 429 / 5xx / 超时按指数退避重试；维度在第一次加载时探测，知识库记录的维度对不上直接报错。
  入库（embed_documents）重试 3 次；用户等着的查询向量、重排只重试 1 次、间隔短。
★ 熔断（breaker，按模型、由 ModelHub 持有）：重试完仍连不上 / 5xx 的调用连续 3 次，
  60 秒内直接抛 ModelUnavailable（503），不再每次检索都等一轮重试（模型在 Colab 上、隧道断了时
  每次检索要白等约 7 秒）。请求本身的问题（4xx）不算模型不可用。
★ token 用量（usage.total_tokens）：embed_with_usage 返回本次用量，CachedEmbedder 写进当前 span
  （knowledge.embedding.tokens）；tokens 是进程内累计。
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any

import httpx

from ..errors import ModelUnavailable
from .llm import Breaker

__all__ = ["RemoteEmbedding", "RemoteReranker", "RetryPolicy"]

_RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


@dataclass(frozen=True)
class RetryPolicy:
    """429、5xx、超时按指数退避重试，次数用完就抛给调用方，由调用方决定降级。

    重试完仍连不上或 5xx / 429：记一次失败、抛 ModelUnavailable；4xx 是请求本身的问题，照原样抛
    HTTPStatusError、不算失败。
    """

    retries: int
    #: 第一次重试前等几秒，之后每次翻倍
    delay: float
    breaker: Breaker
    #: 报错里叫它什么
    label: str

    def post(self, client: httpx.Client, path: str, body: dict[str, Any]) -> Any:
        """→ 响应 JSON。"""
        if self.breaker.is_open:
            raise ModelUnavailable(f"{self.label}暂时不可用（连续调用失败，稍后自动恢复）")
        reason, delay = "", self.delay
        for attempt in range(self.retries + 1):
            try:
                r = client.post(path, json=body)
            except httpx.TransportError as exc:
                reason = type(exc).__name__
            else:
                if r.status_code < 400:
                    self.breaker.succeeded()
                    return r.json()
                if r.status_code not in _RETRY_STATUS:
                    r.raise_for_status()
                reason = f"HTTP {r.status_code}"
            if attempt < self.retries:
                time.sleep(delay)
                delay *= 2
        self.breaker.failed()
        raise ModelUnavailable(f"{self.label}暂时不可用（{reason}）")


def _client(
    base_url: str,
    api_key: str | None,
    timeout_s: float,
    transport: httpx.BaseTransport | None,
    headers: dict[str, str] | None = None,
    auth: httpx.Auth | None = None,
) -> httpx.Client:
    """auth：经模型管理平台时每个请求现取客户端 Key（models/model_platform.PlatformKeyAuth）。"""
    headers = {**({"Authorization": f"Bearer {api_key}"} if api_key else {}), **(headers or {})}
    return httpx.Client(
        base_url=base_url.rstrip("/"),
        headers=headers,
        timeout=timeout_s,
        transport=transport,
        auth=auth,
    )


class RemoteEmbedding:
    provider = "openai_compatible"

    def __init__(
        self,
        model: str,
        *,
        base_url: str,
        api_key: str | None = None,
        timeout_s: float = 60.0,
        max_retries: int = 3,
        query_retries: int = 1,
        transport: httpx.BaseTransport | None = None,
        headers: dict[str, str] | None = None,
        auth: httpx.Auth | None = None,
        breaker: Breaker | None = None,
    ) -> None:
        """max_retries：入库时的重试次数；query_retries：查询向量（用户等着）的重试次数。"""
        self.model = model
        self._retries = max_retries
        self._query_retries = query_retries
        self._breaker = breaker or Breaker()
        self._c = _client(base_url, api_key, timeout_s, transport, headers, auth)
        self._lock = threading.Lock()
        self.tokens = 0
        self.dim = len(self.embed_query("dim"))

    def embed_with_usage(
        self, texts: list[str], *, query: bool = False
    ) -> tuple[list[list[float]], int]:
        if not texts:
            return [], 0
        policy = RetryPolicy(
            retries=self._query_retries if query else self._retries,
            delay=0.5 if query else 1.0,
            breaker=self._breaker,
            label=f"向量模型 {self.model} ",
        )
        data = policy.post(self._c, "/embeddings", {"model": self.model, "input": texts})
        rows = sorted(data["data"], key=lambda d: d.get("index", 0))
        if len(rows) != len(texts):
            raise RuntimeError(f"向量接口返回 {len(rows)} 条，请求 {len(texts)} 条")
        used = int((data.get("usage") or {}).get("total_tokens") or 0)
        with self._lock:
            self.tokens += used
        return [[float(x) for x in d["embedding"]] for d in rows], used

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.embed_with_usage(texts)[0]

    def embed_query(self, text: str) -> list[float]:
        return self.embed_with_usage([text], query=True)[0][0]


class RemoteReranker:
    def __init__(
        self,
        model: str,
        *,
        provider: str,
        base_url: str,
        api_key: str | None = None,
        timeout_s: float = 60.0,
        max_retries: int = 1,
        transport: httpx.BaseTransport | None = None,
        headers: dict[str, str] | None = None,
        auth: httpx.Auth | None = None,
        breaker: Breaker | None = None,
    ) -> None:
        """重排只在检索时用（用户等着）：默认只重试 1 次。"""
        if provider not in ("cohere_compatible", "tei"):
            raise ValueError(f"不支持的重排提供方：{provider}")
        self.model = model
        self.provider = provider
        self._policy = RetryPolicy(max_retries, 0.5, breaker or Breaker(), f"重排模型 {model} ")
        self._c = _client(base_url, api_key, timeout_s, transport, headers, auth)

    def rerank(self, query: str, texts: list[str]) -> list[float]:
        if not texts:
            return []
        scores = [0.0] * len(texts)
        if self.provider == "tei":
            body: dict[str, Any] = {"query": query, "texts": texts, "raw_scores": False}
            for item in self._post(body):
                scores[int(item["index"])] = float(item["score"])
        else:
            body = {
                "model": self.model,
                "query": query,
                "documents": texts,
                "top_n": len(texts),
                "return_documents": False,
            }
            data = self._post(body)
            for item in data.get("results") or []:
                scores[int(item["index"])] = float(item["relevance_score"])
        return scores

    def _post(self, body: dict[str, Any]) -> Any:
        return self._policy.post(self._c, "/rerank", body)
