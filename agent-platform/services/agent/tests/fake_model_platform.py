from __future__ import annotations

import httpx

from tests.fakes import JUDGE_MODEL

MODELS = (
    "claude-fable-5",
    "claude-haiku-4-5",
    "claude-opus-5",
    "claude-sonnet-5",
    "deepseek-chat",
    "deepseek-flash",
    "deepseek-v4-pro",
    "m",
    JUDGE_MODEL,
)
KEY = "sk-test"


PARAMS = [
    {"key": "thinking", "type": "enum", "label": "思考", "choices": ["adaptive", "budget", "off"]},
    {"key": "thinking_budget", "type": "int", "label": "思考额度"},
    {"key": "effort", "type": "enum", "label": "思考力度"},
    {"key": "temperature", "type": "float", "label": "温度"},
    {"key": "top_p", "type": "float", "label": "top_p"},
    {"key": "top_k", "type": "int", "label": "top_k"},
    {"key": "thinking_display", "type": "enum", "label": "思考正文"},
]


class FakeModelPlatform:
    def __init__(self) -> None:
        self.catalog = [
            {
                "name": m,
                "display_name": m,
                "provider": "test",
                "protocol": "anthropic",
                "params": PARAMS,
            }
            for m in MODELS
        ]

    def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/v1/models":
            return httpx.Response(200, json=self.catalog)
        slot = request.url.path.removeprefix("/api/v1/keys/clients/").split("/")
        return httpx.Response(
            200,
            json={
                "client_type": slot[0],
                "client_code": slot[1],
                "name": slot[1],
                "status": "active",
                "key": KEY,
                "models": self.catalog,
            },
        )
