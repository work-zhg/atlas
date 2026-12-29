from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from typing import Any

import httpx

from ..errors import ModelUnavailable
from ..i18n import t
from .llm import Breaker

__all__ = ["RemoteEmbedding", "RemoteReranker", "RetryPolicy"]

_RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


@dataclass(frozen=True)
class RetryPolicy:
    retries: int
    delay: float
    breaker: Breaker
    label: str

    def post(self, client: httpx.Client, path: str, body: dict[str, Any]) -> Any:
        if self.breaker.is_open:
            raise ModelUnavailable(t("model.tripped", model=self.label))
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
        raise ModelUnavailable(t("model.unavailable", model=self.label, reason=reason))


def _client(
    base_url: str,
    api_key: str | None,
    timeout_s: float,
    transport: httpx.BaseTransport | None,
    headers: dict[str, str] | None = None,
    auth: httpx.Auth | None = None,
) -> httpx.Client:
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
            label=t("model.embedder", model=self.model),
        )
        data = policy.post(self._c, "/embeddings", {"model": self.model, "input": texts})
        rows = sorted(data["data"], key=lambda d: d.get("index", 0))
        if len(rows) != len(texts):
            raise RuntimeError(t("model.wrongCount", got=len(rows), asked=len(texts)))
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
        if provider not in ("cohere_compatible", "tei"):
            raise ValueError(t("model.badReranker", provider=provider))
        self.model = model
        self.provider = provider
        self._policy = RetryPolicy(
            max_retries, 0.5, breaker or Breaker(), t("model.reranker", model=model)
        )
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
