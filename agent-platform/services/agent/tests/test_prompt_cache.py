from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from atlas_agent.executor.run_models import GatewayModels
from atlas_agent.providers.llm.model_platform import ModelEndpoint, ModelNotAllowed, PlatformModel
from atlas_agent.settings import Settings
from atlas_engine.contracts.model import ModelRequest, user_says
from atlas_engine.contracts.spec import ModelSpec

ENDPOINT = ModelEndpoint("http://gateway.test", "demo_key")
SAID = (
    {"type": "message_start", "message": {"usage": {"input_tokens": 1, "output_tokens": 0}}},
    {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
    {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": "好"}},
    {"type": "content_block_stop", "index": 0},
    {
        "type": "message_delta",
        "delta": {"stop_reason": "end_turn"},
        "usage": {"output_tokens": 1},
    },
    {"type": "message_stop"},
)
STREAM = "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in SAID)


def _entry(protocol: str = "anthropic") -> PlatformModel:
    return PlatformModel("m", "模型", "demo", protocol=protocol, max_input_tokens=200_000)


async def _sent(*, cache: bool = True, ttl: str = "1h") -> list[dict[str, Any]]:
    bodies: list[dict[str, Any]] = []

    def handle(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, text=STREAM, headers={"content-type": "text/event-stream"})

    settings = Settings(prompt_cache_ttl=ttl)  # type: ignore[arg-type]
    models = GatewayModels(settings, transport=httpx.MockTransport(handle))
    model = models(ModelSpec("m", prompt_cache=cache), _entry(), ENDPOINT)
    await model.ask(ModelRequest([user_says("你好")], system="你是客服助手。"))
    await models.aclose()
    return bodies


@pytest.mark.parametrize("ttl", ["5m", "1h"])
async def test_the_cache_is_marked_with_the_configured_ttl(ttl: str) -> None:
    [body] = await _sent(ttl=ttl)
    marked = body["system"][-1]["cache_control"]
    assert marked["type"] == "ephemeral" and marked.get("ttl", "5m") == ttl


async def test_the_editor_switch_turns_the_cache_off() -> None:
    [body] = await _sent(cache=False)
    assert "cache_control" not in json.dumps(body)


def test_a_model_without_a_known_protocol_is_not_opened() -> None:
    models = GatewayModels(Settings())
    with pytest.raises(ModelNotAllowed, match="模型"):
        models(ModelSpec("m"), _entry(protocol=""), ENDPOINT)


def test_clearing_after_a_pause_follows_the_same_ttl() -> None:
    assert Settings(prompt_cache_ttl="5m").prompt_cache_ttl_s == 300.0
    assert Settings(prompt_cache_ttl="1h").prompt_cache_ttl_s == 3600.0


def test_only_the_two_known_ttls_are_accepted() -> None:
    with pytest.raises(ValueError, match="prompt_cache_ttl"):
        Settings(prompt_cache_ttl="10m")  # type: ignore[arg-type]


def test_unknown_timezone_fails_at_startup() -> None:
    with pytest.raises(ValueError, match="prompt_timezone"):
        Settings(prompt_timezone="Mars/Olympus")
