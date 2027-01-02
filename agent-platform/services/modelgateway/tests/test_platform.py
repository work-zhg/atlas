from __future__ import annotations

from collections.abc import AsyncIterator
from decimal import Decimal
from typing import Any
from uuid import UUID

import httpx
import pytest
from atlas_modelgateway.accounts import AccountService
from gw_testkit import FakeUpstream, anthropic_json, error
from modelgw_testkit import (
    ADMIN,
    ALICE,
    BOB,
    DEPT,
    OTHER_TENANT,
    FakePermissions,
    as_app,
    as_user,
)

A = as_user(ADMIN)


async def _account(
    client: httpx.AsyncClient, name: str = "公司账号", host: str = "a.test", **extra: Any
) -> dict[str, Any]:
    body = {
        "name": name,
        "provider": extra.pop("provider", "deepseek"),
        "endpoints": extra.pop("endpoints", {"anthropic": f"https://{host}/anthropic"}),
        "secret": "sk-upstream-1234",
        **extra,
    }
    r = await client.post("/api/v1/accounts", headers=A, json=body)
    assert r.status_code == 201, r.text
    return r.json()


async def _model(
    client: httpx.AsyncClient, name: str, routes: list[dict[str, Any]], **extra: Any
) -> dict[str, Any]:
    r = await client.post(
        "/api/v1/models", headers=A, json={"name": name, "routes": routes, **extra}
    )
    assert r.status_code == 201, r.text
    return r.json()


async def test_account_crud_and_validation(client: httpx.AsyncClient) -> None:
    acc = await _account(client)
    assert (
        acc["secret_masked"] == "…1234"
        and acc["status"] == "ok"
        and acc["provider_name"] == "DeepSeek"
    )
    r = await client.get(f"/api/v1/accounts/{acc['id']}", headers=A)
    assert "secret" not in r.json()
    r = await client.post(
        "/api/v1/accounts",
        headers=A,
        json={
            "name": "x",
            "provider": "siliconflow",
            "endpoints": {"anthropic": "https://x"},
            "secret": "k",
        },
    )
    assert r.status_code == 400 and "不提供" in r.json()["message"]
    assert (await client.get("/api/v1/accounts", headers=as_user(ALICE))).status_code == 403
    upd = {
        **{k: acc[k] for k in ("name", "provider", "endpoints", "egress")},
        "name": "主账号",
        "remark": "财务每月充值",
    }
    r = await client.put(f"/api/v1/accounts/{acc['id']}", headers=A, json=upd)
    assert r.json()["name"] == "主账号" and r.json()["secret_masked"] == "…1234"
    await _model(client, "m1", [{"account_id": acc["id"], "upstream_model": "deepseek-v4-pro"}])
    r = await client.delete(f"/api/v1/accounts/{acc['id']}", headers=A)
    assert r.status_code == 409


async def test_account_probe(client: httpx.AsyncClient, upstream: FakeUpstream) -> None:
    acc = await _account(client, provider="custom_anthropic")
    upstream.on("a.test", anthropic_json("hi"))
    r = await client.post(
        f"/api/v1/accounts/{acc['id']}/test", headers=A, json={"upstream_model": "claude-x"}
    )
    assert r.json()["ok"] is True
    sent = upstream.hits("a.test")[0]
    assert (
        sent.body["max_tokens"] == 1 and sent.headers["authorization"] == "Bearer sk-upstream-1234"
    )
    upstream.script["a.test"] = [
        error(
            401, {"type": "error", "error": {"type": "authentication_error", "message": "bad key"}}
        )
    ]
    r = await client.post(
        f"/api/v1/accounts/{acc['id']}/test", headers=A, json={"upstream_model": "claude-x"}
    )
    assert r.json()["ok"] is False and "auth_failed" in r.json()["steps"][0]["message"]
    r = await client.get(f"/api/v1/accounts/{acc['id']}", headers=A)
    assert r.json()["check_error"]


async def test_model_routes_and_caps(client: httpx.AsyncClient) -> None:
    a = await _account(client, "A")
    b = await _account(
        client, "B", "b.test", provider="anthropic", endpoints={"anthropic": "https://b.test"}
    )
    m = await _model(
        client,
        "claude",
        [{"account_id": b["id"], "upstream_model": "claude-opus-5"}],
        visibility="public",
        price={"input": "4", "cache_hit": "0.4", "output": "16"},
    )
    assert m["caps"]["interfaces"] == ["chat"] and m["caps"]["params"] == []
    assert m["caps"]["vision"] is False
    assert m["status"] == "available" and m["routes"][0]["account_name"] == "B"
    assert m["routes"][0]["param_style"] == "standard"
    caps = {
        **m["caps"],
        "vision": True,
        "context_window": 1_000_000,
        "params": [
            {"key": "thinking", "choices": ["adaptive", "off"], "default": "adaptive"},
            {"key": "effort", "default": "high"},
            {
                "key": "enable_search",
                "custom": True,
                "type": "bool",
                "field": "enable_search",
                "accounts": [a["id"]],
            },
        ],
        "off_max_effort": "high",
    }
    upd = {
        "display_name": "Claude",
        "visibility": "public",
        "caps": caps,
        "price": m["price"],
        "routes": [
            {"account_id": b["id"], "upstream_model": "claude-opus-5"},
            {
                "account_id": a["id"],
                "upstream_model": "deepseek-v4-pro",
                "priority": 2,
                "param_style": "qwen",
            },
        ],
    }
    r = await client.put(f"/api/v1/models/{m['id']}", headers=A, json=upd)
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["caps"]["vision"] is True and got["caps"]["off_max_effort"] == "high"
    assert [p["key"] for p in got["caps"]["params"]] == ["thinking", "effort", "enable_search"]
    assert [x["param_style"] for x in got["routes"]] == ["standard", "qwen"]
    bad = {**caps, "params": [{"key": "thinking", "choices": ["always"]}]}
    r = await client.put(f"/api/v1/models/{m['id']}", headers=A, json={**upd, "caps": bad})
    assert r.status_code == 400 and "思考" in r.json()["message"]
    r = await client.put(
        f"/api/v1/models/{m['id']}",
        headers=A,
        json={**upd, "routes": [{**upd["routes"][0], "param_style": "nope"}, upd["routes"][1]]},
    )
    assert r.status_code == 400 and "nope" in r.json()["message"]
    r = await client.put(
        f"/api/v1/models/{m['id']}", headers=A, json={**upd, "routes": upd["routes"][:1]}
    )
    assert r.status_code == 400 and "enable_search" in r.json()["message"]
    upd["routes"] = [{"account_id": b["id"], "upstream_model": "claude-opus-5"}] * 2
    r = await client.put(f"/api/v1/models/{m['id']}", headers=A, json={**upd, "caps": m["caps"]})
    assert r.status_code == 400 and "两次" in r.json()["message"]
    r = await client.get("/api/v1/param-catalog", headers=A)
    catalog = r.json()
    assert {g["key"] for g in catalog["generic"]} >= {"thinking", "effort", "temperature"}
    assert {x["code"] for x in catalog["styles"]} >= {"standard", "qwen"}
    r = await client.post(
        "/api/v1/models", headers=A, json={"name": "claude", "routes": [{"account_id": a["id"]}]}
    )
    assert r.status_code == 409
    r = await client.post(
        "/api/v1/models", headers=A, json={"name": "坏 名字", "routes": [{"account_id": a["id"]}]}
    )
    assert r.status_code == 400


async def test_private_model_grants_and_key_refresh(
    client: httpx.AsyncClient, perms: FakePermissions
) -> None:
    a = await _account(client)
    pub = await _model(client, "pub", [{"account_id": a["id"]}], visibility="public")
    priv = await _model(client, "priv", [{"account_id": a["id"]}], visibility="private")
    names = [m["name"] for m in (await client.get("/api/v1/models", headers=as_user(BOB))).json()]
    assert names == ["pub"]
    r = await client.post(
        "/api/v1/keys/me", headers=as_user(BOB), json={"label": "Cursor", "models": ["pub", "priv"]}
    )
    assert r.status_code == 400
    r = await client.post(
        f"/api/v1/models/{priv['id']}/grants",
        headers=A,
        json=[{"subject_type": "dept", "subject_id": DEPT}],
    )
    assert r.status_code == 200
    r = await client.post(
        "/api/v1/keys/me",
        headers=as_user(ALICE),
        json={"label": "Cursor", "models": ["pub", "priv"]},
    )
    assert r.status_code == 201
    key = r.json()
    assert key["secret"].startswith("sk-") and key["masked"].endswith(key["secret"][-4:])
    assert [m["state"] for m in key["models"]] == ["ok", "ok"]
    acl = next(
        g
        for g in (await client.get(f"/api/v1/models/{priv['id']}/grants", headers=A)).json()
        if g["subject_type"] == "dept"
    )
    await client.delete(f"/api/v1/models/{priv['id']}/grants/{acl['id']}", headers=A)
    [mine] = (await client.get("/api/v1/keys/me", headers=as_user(ALICE))).json()
    assert {m["name"]: m["state"] for m in mine["models"]} == {"pub": "ok", "priv": "revoked"}
    await client.post(f"/api/v1/models/{pub['id']}/disable", headers=A)
    [mine] = (await client.get("/api/v1/keys/me", headers=as_user(ALICE))).json()
    assert {m["name"]: m["state"] for m in mine["models"]}["pub"] == "disabled"
    await client.delete(f"/api/v1/models/{pub['id']}", headers=A)
    [mine] = (await client.get("/api/v1/keys/me", headers=as_user(ALICE))).json()
    assert [m["name"] for m in mine["models"]] == ["priv"]
    assert "pub" in perms.removed


async def test_user_keys_many_and_limits(client: httpx.AsyncClient) -> None:
    a = await _account(client)
    await _model(client, "m1", [{"account_id": a["id"]}], visibility="public")
    k1 = (
        await client.post(
            "/api/v1/keys/me", headers=as_user(BOB), json={"label": "Cursor", "models": ["m1"]}
        )
    ).json()
    k2 = (
        await client.post(
            "/api/v1/keys/me",
            headers=as_user(BOB),
            json={"label": "脚本", "models": ["m1"], "rpm": 10},
        )
    ).json()
    assert len((await client.get("/api/v1/keys/me", headers=as_user(BOB))).json()) == 2
    r = await client.put(
        f"/api/v1/keys/me/{k2['id']}", headers=as_user(BOB), json={"monthly_budget": "50"}
    )
    assert r.json()["rpm"] == 10 and Decimal(r.json()["monthly_budget"]) == 50
    assert (
        await client.post(f"/api/v1/keys/me/{k1['id']}/block", headers=as_user(ALICE))
    ).status_code == 404
    await client.post(
        f"/api/v1/keys/{k1['id']}/block", headers=A, json={"reason": "Key 出现在公开仓库里"}
    )
    r = await client.post(f"/api/v1/keys/me/{k1['id']}/unblock", headers=as_user(BOB))
    assert r.status_code == 403
    [first] = [
        k
        for k in (await client.get("/api/v1/keys/me", headers=as_user(BOB))).json()
        if k["id"] == k1["id"]
    ]
    assert first["block_reason"] == "Key 出现在公开仓库里"
    assert (await client.post(f"/api/v1/keys/{k2['id']}/reset", headers=A)).status_code == 403
    assert (
        await client.put(f"/api/v1/keys/{k2['id']}", headers=A, json={"models": []})
    ).status_code == 403


async def test_internal_client_keys(client: httpx.AsyncClient) -> None:
    a = await _account(client)
    await _model(
        client,
        "m1",
        [{"account_id": a["id"], "upstream_model": "deepseek-v4-pro"}],
        visibility="public",
    )
    await _model(
        client,
        "m2",
        [{"account_id": a["id"], "upstream_model": "deepseek-v4-flash"}],
        visibility="private",
    )
    r = await client.put(
        "/api/v1/keys/clients/Agent/agent-1", headers=as_app(), json={"name": "编程助手"}
    )
    body = r.json()
    assert body["status"] == "active" and [m["name"] for m in body["models"]] == ["m1"]
    assert body["models"][0]["interfaces"] == ["chat"] and body["models"][0]["params"] == []
    assert body["key"] is None
    secret = (
        await client.get("/api/v1/keys/clients/Agent/agent-1/credential", headers=as_app())
    ).json()["key"]
    assert secret
    r = await client.get("/api/v1/keys/clients/Agent/agent-1/credential", headers=as_app())
    assert r.json()["key"] == secret
    r = await client.put("/api/v1/keys/clients/Service/session-title", headers=as_app(), json={})
    assert r.json()["status"] == "active" and [m["name"] for m in r.json()["models"]] == ["m1"]
    assert (
        await client.get("/api/v1/keys/clients/Agent/agent-1/credential", headers=as_app("kb"))
    ).status_code == 403
    assert (
        await client.get("/api/v1/models", headers={"X-Caller-App": "atlas"})
    ).status_code == 401
    models = (await client.get("/api/v1/models", headers=as_app())).json()
    assert {m["name"] for m in models} == {"m1", "m2"} and models[0]["provider"] == "deepseek"
    assert {m["status"] for m in models} == {"available"}
    from atlas_modelgateway.shared.health import AccountIssue

    health = client._transport.app.state.health  # type: ignore[attr-defined]
    await health.mark(UUID(a["id"]), AccountIssue.NO_BALANCE)
    models = (await client.get("/api/v1/models", headers=as_app())).json()
    assert {m["status"] for m in models} == {"unavailable"}
    r = await client.get("/api/v1/keys/clients/Agent/agent-1/credential", headers=as_app())
    assert [m["status"] for m in r.json()["models"]] == ["unavailable"]
    await health.clear(UUID(a["id"]))
    [key] = [
        k
        for k in (
            await client.get("/api/v1/keys", headers=A, params={"key_type": "client"})
        ).json()["data"]
        if k["client_code"] == "agent-1"
    ]
    await client.post(f"/api/v1/keys/{key['id']}/reset", headers=A)
    r = await client.get("/api/v1/keys/clients/Agent/agent-1/credential", headers=as_app())
    assert r.json()["key"] != secret


async def test_apps_learn_which_protocol_a_model_speaks(client: httpx.AsyncClient) -> None:
    addresses = {"anthropic": "https://x.test/a", "openai": "https://x.test/o"}
    both = await _account(client, "两种都有", endpoints=addresses)
    plain = await _account(client, "只有一种", endpoints={"openai": "https://y.test/o"})
    caps = {"tools": True, "inline_notes": True, "inline_tools": True}
    routes = {
        "first-anthropic": [(both, 1)],
        "first-openai": [(plain, 1), (both, 2)],
        "mixed": [(both, 1), (plain, 2)],
    }
    for name, accounts in routes.items():
        listed = [
            {"account_id": a["id"], "upstream_model": "up", "priority": p} for a, p in accounts
        ]
        await _model(client, name, listed, caps=caps)
    models = (await client.get("/api/v1/models", headers=as_app())).json()
    seen = {
        m["name"]: (
            m["protocol"],
            m["capabilities"]["inline_notes"],
            m["capabilities"]["inline_tools"],
        )
        for m in models
    }
    assert seen == {
        "first-anthropic": ("anthropic", True, True),
        "first-openai": ("openai", False, False),
        "mixed": ("anthropic", False, False),
    }


async def test_only_the_owning_app_reaches_client_keys(client: httpx.AsyncClient) -> None:
    a = await _account(client)
    await _model(client, "m1", [{"account_id": a["id"]}], visibility="public")
    url = "/api/v1/keys/clients/Agent/agent-1"
    assert (await client.put(url, headers=as_app(), json={"name": "助手"})).status_code == 200
    for who in (as_app("gateway"), {**A, "X-Caller-App": "gateway"}, A):
        assert (await client.get(f"{url}/credential", headers=who)).status_code == 403
        assert (await client.put(url, headers=who, json={})).status_code == 403
        assert (await client.patch(url, headers=who, json={"name": "x"})).status_code == 403
        assert (await client.delete(url, headers=who)).status_code == 403
    r = await client.get("/api/v1/models", headers={**A, "X-Caller-App": "gateway"})
    assert "routes" in r.json()[0]
    r = await client.get("/api/v1/models", headers=as_app("gateway"))
    assert r.status_code == 401
    r = await client.patch(url, headers=as_app(), json={"name": "新名字"})
    assert (r.json()["name"], r.json()["key"]) == ("新名字", None)
    assert (await client.delete(url, headers=as_app())).json() == {"deleted": True}
    assert (await client.delete(url, headers=as_app())).json() == {"deleted": False}
    assert (await client.get(f"{url}/credential", headers=as_app())).status_code == 404
    r = await client.put("/api/v1/keys/clients/Nope/x", headers=as_app(), json={})
    assert (r.status_code, r.json()["code"]) == (404, "CLIENT_TYPE_UNKNOWN")


async def test_old_internal_paths_still_work_during_upgrade(client: httpx.AsyncClient) -> None:
    a = await _account(client)
    await _model(client, "m1", [{"account_id": a["id"]}], visibility="public")
    slot = {"client_type": "Agent", "client_code": "old"}
    old = "/internal/client-keys"
    made = (await client.post(old, headers=as_app(), json={**slot, "name": "旧"})).json()
    new = await client.get("/api/v1/keys/clients/Agent/old/credential", headers=as_app())
    assert made["key"] and new.json() == made
    assert (await client.get(old, headers=as_app(), params=slot)).json() == made
    r = await client.patch(old, headers=as_app(), json={**slot, "name": "改"})
    assert (r.json()["name"], r.json()["key"]) == ("改", made["key"])
    assert (await client.get(old, headers=as_app("kb"), params=slot)).status_code == 403
    models = (await client.get("/internal/models", headers=as_app())).json()["models"]
    assert models == (await client.get("/api/v1/models", headers=as_app())).json()
    assert (await client.delete(old, headers=as_app(), params=slot)).json() == {"deleted": True}


async def test_tenants_are_isolated(client: httpx.AsyncClient) -> None:
    a = await _account(client)
    await _model(client, "m1", [{"account_id": a["id"]}])
    other = as_user(ADMIN, OTHER_TENANT)
    assert (await client.get("/api/v1/accounts", headers=other)).json() == []
    assert (await client.get("/api/v1/models", headers=other)).json() == []
    r = await client.post(
        "/api/v1/accounts",
        headers=other,
        json={
            "name": "公司账号",
            "provider": "deepseek",
            "endpoints": {"anthropic": "https://x.test/anthropic"},
            "secret": "k",
        },
    )
    assert r.status_code == 201
    r = await client.post(
        "/api/v1/models",
        headers=other,
        json={"name": "m1", "routes": [{"account_id": r.json()["id"]}]},
    )
    assert r.status_code == 201
    r = await client.post(
        "/api/v1/models",
        headers=A,
        json={"name": "m2", "routes": [{"account_id": r.json()["routes"][0]["account_id"]}]},
    )
    assert r.status_code == 400 and "账号不存在" in r.json()["message"]
    assert (await client.get("/api/v1/models", headers={"X-Uid": ADMIN})).status_code == 401


@pytest.fixture
async def gateway(upstream: FakeUpstream) -> AsyncIterator[tuple[httpx.AsyncClient, Any]]:
    from atlas_modelgateway.gateway.app import build_runtime, create_gateway_app
    from atlas_modelgateway.gateway.format import AddressGuard
    from atlas_modelgateway.settings import get_settings

    settings = get_settings()
    runtime = build_runtime(
        settings, transport=upstream.transport(), guard=AddressGuard(enabled=False)
    )
    app = create_gateway_app(settings, runtime=runtime)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw") as c,
    ):
        yield c, runtime
    await runtime.upstream.aclose()


async def test_platform_to_gateway_end_to_end(
    client: httpx.AsyncClient, gateway: Any, upstream: FakeUpstream
) -> None:
    gw, runtime = gateway
    a = await _account(client)
    await _model(
        client,
        "deepseek-v4-pro",
        [{"account_id": a["id"]}],
        visibility="public",
        price={"input": "4", "output": "16"},
    )
    key = (
        await client.post(
            "/api/v1/keys/me",
            headers=as_user(BOB),
            json={"label": "Claude Code", "models": ["deepseek-v4-pro"]},
        )
    ).json()
    upstream.on("a.test", anthropic_json("你好", usage_in=1000, usage_out=500))
    r = await gw.post(
        "/v1/messages",
        headers={"authorization": f"Bearer {key['secret']}"},
        json={
            "model": "deepseek-v4-pro",
            "max_tokens": 100,
            "messages": [{"role": "user", "content": "hi"}],
        },
    )
    assert r.status_code == 200, r.text
    sent = upstream.hits("a.test")[-1]
    assert sent.headers["authorization"] == "Bearer sk-upstream-1234"
    await runtime.records.flush()
    page = (await client.get("/api/v1/calls", headers=as_user(BOB))).json()
    [call] = page["data"]
    assert call["model"] == "deepseek-v4-pro" and Decimal(call["cost"]) == Decimal("0.012")
    summary = (
        await client.get("/api/v1/calls/summary", headers=as_user(BOB), params={"by": "key"})
    ).json()
    assert summary[0]["calls"] == 1 and "Claude Code" in summary[0]["label"]
    [mine] = (await client.get("/api/v1/keys/me", headers=as_user(BOB))).json()
    assert Decimal(mine["spent_this_month"]) == Decimal("0.012") and mine["last_used_at"]
    assert (
        await client.get("/api/v1/calls", headers=as_user(BOB), params={"scope": "all"})
    ).status_code == 403
    await client.post(f"/api/v1/keys/me/{key['id']}/block", headers=as_user(BOB))
    runtime.config.forget()
    r = await gw.post(
        "/v1/messages",
        headers={"x-api-key": key["secret"]},
        json={
            "model": "deepseek-v4-pro",
            "max_tokens": 100,
            "messages": [{"role": "user", "content": "hi"}],
        },
    )
    assert r.status_code == 401


async def test_accounts_created_at_the_same_time_with_one_name_conflict(
    client: httpx.AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def not_seen(self: AccountService, name: str) -> None:
        return None

    monkeypatch.setattr(AccountService, "_ensure_name_free", not_seen)
    acc = await _account(client, "同名")
    body = {**{k: acc[k] for k in ("name", "provider", "endpoints")}, "secret": "demo_key"}
    r = await client.post("/api/v1/accounts", headers=A, json=body)
    assert r.status_code == 409 and "同名" in r.json()["message"], r.text
