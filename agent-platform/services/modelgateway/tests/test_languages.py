from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import httpx
from atlas_base import localize
from atlas_modelgateway.gateway.app import build_runtime, create_gateway_app
from atlas_modelgateway.gateway.format import AddressGuard
from atlas_modelgateway.settings import get_settings
from atlas_modelgateway.shared.kernel import GatewayError
from atlas_modelgateway.shared.months import month_start
from gw_testkit import TENANT_A, FakeUpstream, RouteSpec, error, seed
from modelgw_testkit import ADMIN, BOB, as_user

EN = {"Accept-Language": "en-US"}
A = as_user(ADMIN)
CJK = re.compile(r"[一-鿿]")


async def _account(client: httpx.AsyncClient, **extra: Any) -> dict[str, Any]:
    r = await client.post(
        "/api/v1/accounts",
        headers=A,
        json={
            "name": "main",
            "provider": "custom_anthropic",
            "endpoints": {"anthropic": "https://a.test/anthropic"},
            "secret": "k-1234",
            **extra,
        },
    )
    assert r.status_code == 201, r.text
    return r.json()


async def test_a_failed_account_check_is_shown_in_the_language_of_each_reader(
    client: httpx.AsyncClient, upstream: FakeUpstream
) -> None:
    acc = await _account(client)
    upstream.script["a.test"] = [
        error(401, {"type": "error", "error": {"type": "authentication_error", "message": "no"}})
    ]
    path = f"/api/v1/accounts/{acc['id']}"
    r = await client.post(f"{path}/test", headers=A | EN, json={"upstream_model": "claude-x"})
    [step] = r.json()["steps"]
    assert step["name"] == "Send a 1-token request with claude-x"
    zh = (await client.get(path, headers=A)).json()
    en = (await client.get(path, headers=A | EN)).json()
    assert zh["check_error"].startswith("用 claude-x 发 1 token 的请求：")
    assert en["check_error"].startswith("Send a 1-token request with claude-x: ")
    assert en["provider_name"] == "Other (Anthropic-compatible)"


async def test_the_parameter_catalog_follows_the_reader(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/v1/param-catalog", headers=A | EN)
    assert r.status_code == 200, r.text
    generic = {g["key"]: g for g in r.json()["generic"]}
    assert generic["effort"]["label"] == "Thinking effort"
    assert generic["effort"]["choice_labels"]["low"] == "Low"
    assert not CJK.search(str(r.json()["generic"]))


async def test_who_disabled_a_key_is_said_in_each_language(client: httpx.AsyncClient) -> None:
    acc = await _account(client)
    await client.post(
        "/api/v1/models",
        headers=A,
        json={"name": "m1", "visibility": "public", "routes": [{"account_id": acc["id"]}]},
    )
    bob = as_user(BOB)
    key = (
        await client.post("/api/v1/keys/me", headers=bob, json={"label": "x", "models": ["m1"]})
    ).json()
    mine = f"/api/v1/keys/me/{key['id']}"
    r = await client.post(f"{mine}/block", headers=bob | EN)
    assert r.json()["block_reason"] == "Disabled by the holder"
    assert (await client.post(f"{mine}/unblock", headers=bob | EN)).status_code == 200
    r = await client.post(f"/api/v1/keys/{key['id']}/block", headers=A, json={"reason": ""})
    assert r.json()["block_reason"] == "管理员停用"
    r = await client.post(f"{mine}/unblock", headers=bob | EN)
    assert r.status_code == 403
    assert r.json()["message"].startswith("A model administrator disabled this key")


async def test_the_gateway_answers_callers_in_their_language(upstream: FakeUpstream) -> None:
    settings = get_settings()
    runtime = build_runtime(
        settings, transport=upstream.transport(), guard=AddressGuard(enabled=False)
    )
    app = create_gateway_app(settings, runtime=runtime)
    s = await seed(TENANT_A, routes=[RouteSpec("a.test")])
    asked = {"model": "other", "max_tokens": 1, "messages": [{"role": "user", "content": "hi"}]}
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw") as client,
    ):
        r = await client.post("/v1/messages", headers={"x-api-key": s.secret} | EN, json=asked)
    await runtime.upstream.aclose()
    assert r.status_code == 403
    assert r.json()["error"]["message"].startswith("This key can't use the model other")


def test_a_prompt_that_is_too_long_is_recognizable_in_every_language() -> None:
    err = GatewayError.context_length_exceeded("9 > 8")
    assert "prompt is too long" in str(err.message)
    assert "prompt is too long" in localize(err.message, "en-US")


def test_the_month_starts_at_midnight_of_the_platform_timezone() -> None:
    assert month_start(datetime(2026, 12, 31, 16, 30, tzinfo=UTC)).astimezone(UTC) == datetime(
        2026, 12, 31, 16, tzinfo=UTC
    )
    assert month_start(datetime(2026, 12, 31, 15, 30, tzinfo=UTC)).astimezone(UTC) == datetime(
        2026, 11, 30, 16, tzinfo=UTC
    )
