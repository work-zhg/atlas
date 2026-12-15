"""知识库用到的 LLM（doc/knowledge-enterprise-design.html §5.3 / §5.5 / §7.1）。

上下文补全、表格摘要、查询理解都只要一次「消息进、文本出」的调用；走 OpenAI 兼容的
chat/completions（模型网关、DeepSeek、vLLM 都兼容）。

★ 没配 LLM 时 Runtime.llm 为 None：所有依赖 LLM 的增强都降级为不做，入库与检索不受影响。
★ 失败自己兜：429 / 5xx / 超时按指数退避重试，仍失败就抛 —— 由调用方决定降级。
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from collections.abc import Callable
from typing import Any, Protocol

import httpx

__all__ = ["Breaker", "ChatModel", "OpenAICompatibleChat", "parse_json"]

logger = logging.getLogger(__name__)

_RETRY_STATUS = {408, 409, 425, 429, 500, 502, 503, 504}


class Breaker:
    """熔断：连续失败 threshold 次后，cooldown_s 秒内 is_open（调用方直接跳过，不再等一次失败）。
    冷却过后放行，下一次成功就恢复、失败就再冷却一轮。进程内状态，多进程各管各的。"""

    def __init__(
        self,
        threshold: int = 3,
        cooldown_s: float = 60.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._threshold = threshold
        self._cooldown = cooldown_s
        self._clock = clock
        self._failures = 0
        self._until = 0.0

    @property
    def is_open(self) -> bool:
        return self._clock() < self._until

    def succeeded(self) -> None:
        self._failures = 0

    def failed(self) -> None:
        self._failures += 1
        if self._failures >= self._threshold:
            self._until = self._clock() + self._cooldown
            self._failures = 0


class ChatModel(Protocol):
    model: str

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 512,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> str: ...


class OpenAICompatibleChat:
    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        *,
        timeout_s: float = 60.0,
        max_retries: int = 3,
        transport: httpx.AsyncBaseTransport | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.model = model
        self._retries = max_retries
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/"),
            # headers：额外的请求头
            headers={
                **({"Authorization": f"Bearer {api_key}"} if api_key else {}),
                **(headers or {}),
            },
            timeout=timeout_s,
            transport=transport,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    def set_api_key(self, api_key: str) -> None:
        """换 Key（经模型管理平台时，客户端 Key 随时可能被重置）。"""
        if api_key:
            self._client.headers["Authorization"] = f"Bearer {api_key}"
        else:
            self._client.headers.pop("Authorization", None)

    async def complete(
        self,
        messages: list[dict[str, str]],
        *,
        max_tokens: int = 512,
        temperature: float = 0.0,
        json_mode: bool = False,
    ) -> str:
        body: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
        }
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        delay = 1.0
        for attempt in range(self._retries + 1):
            try:
                r = await self._client.post("/chat/completions", json=body)
            except httpx.TransportError:
                if attempt == self._retries:
                    raise
            else:
                if r.status_code < 400:
                    data = r.json()
                    return str(data["choices"][0]["message"].get("content") or "")
                if r.status_code not in _RETRY_STATUS or attempt == self._retries:
                    r.raise_for_status()
            await asyncio.sleep(delay)
            delay *= 2
        raise RuntimeError("unreachable")


def parse_json(text: str) -> Any:
    """模型输出 → JSON。容忍 ```json 代码块包裹与前后的说明文字。"""
    text = text.strip()
    if m := re.search(r"```(?:json)?\s*(.*?)```", text, re.S):
        text = m.group(1).strip()
    try:
        return json.loads(text)
    except ValueError:
        start = min((i for i in (text.find("{"), text.find("[")) if i >= 0), default=-1)
        if start < 0:
            raise
        return json.loads(text[start : max(text.rfind("}"), text.rfind("]")) + 1])
