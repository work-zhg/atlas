from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int


class FakeModel:
    def __init__(self, control_url: str) -> None:
        self._http = httpx.Client(base_url=control_url, timeout=10, trust_env=False)

    def _call(self, method: str, path: str, **kw: Any) -> Any:
        response = self._http.request(method, path, **kw)
        response.raise_for_status()
        return response.json() if response.content else None

    def reset(self) -> None:
        self._call("POST", "/__aimock/reset")

    def answer(
        self,
        text: str,
        *,
        model: str,
        usage: Usage,
        user_message: str | None = None,
        chars_per_chunk: int = 20,
        ms_per_chunk: int = 0,
    ) -> None:
        match: dict[str, Any] = {"model": model}
        if user_message is not None:
            match["userMessage"] = user_message
        fixture = {
            "match": match,
            "response": {
                "content": text,
                "usage": {
                    "input_tokens": usage.input_tokens,
                    "output_tokens": usage.output_tokens,
                },
            },
            "chunkSize": chars_per_chunk,
            "latency": ms_per_chunk,
        }
        self._call("POST", "/__aimock/fixtures", json={"fixtures": [fixture]})

    def requests(self, model: str) -> list[dict[str, Any]]:
        entries = self._call("GET", "/__aimock/journal")
        return [e for e in entries if (e.get("body") or {}).get("model") == model]
