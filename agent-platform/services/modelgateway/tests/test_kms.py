from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID

import httpx
import pytest
from atlas_kmsclient import KmsClient
from atlas_modelgateway.__main__ import kms_migrate
from atlas_modelgateway.crypto import SecretCipher
from atlas_modelgateway.db.models import GwAccount, GwApiKey
from atlas_modelgateway.db.session import get_sessionmaker
from atlas_modelgateway.gateway.app import GatewayRuntime, build_runtime, create_gateway_app
from atlas_modelgateway.jobs import KmsRewrap
from atlas_modelgateway.kms import ACCOUNT_KEY, CLIENT_KEY, ModelSecrets
from atlas_modelgateway.settings import get_settings
from atlas_modelgateway.shared.upstream import AddressGuard
from atlas_tenancy import TenantScope
from conftest import LOCAL_KMS, SECRET_KEY
from gw_testkit import TENANT_A, FakeUpstream, RouteSpec, anthropic_json, seed
from modelgw_testkit import ADMIN, TENANT, as_app, as_user
from sqlalchemy import select, update

A = as_user(ADMIN)


@pytest.fixture
async def gateway(
    upstream: FakeUpstream,
) -> AsyncIterator[tuple[httpx.AsyncClient, GatewayRuntime]]:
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


def _msg() -> dict[str, Any]:
    return {"model": "m1", "max_tokens": 100, "messages": [{"role": "user", "content": "hi"}]}


def _decrypts() -> int:
    return sum(1 for op, code in LOCAL_KMS.calls if op == "decrypt" and code == ACCOUNT_KEY)


def _version(ciphertext: str) -> int:
    return int(ciphertext.split(":")[3])


async def _rows(tenant: UUID) -> tuple[list[GwAccount], list[GwApiKey]]:
    with TenantScope.enter(tenant):
        async with get_sessionmaker()() as session:
            accounts = list(await session.scalars(select(GwAccount)))
            keys = list(await session.scalars(select(GwApiKey)))
            return accounts, keys


async def test_secrets_are_sealed_by_kms(client: httpx.AsyncClient) -> None:
    r = await client.post(
        "/api/v1/accounts",
        headers=A,
        json={
            "name": "公司账号",
            "provider": "deepseek",
            "endpoints": {"anthropic": "https://a.test/anthropic"},
            "secret": "sk-upstream-1234",
        },
    )
    assert r.status_code == 201, r.text
    acc = r.json()
    r = await client.post(
        "/api/v1/models",
        headers=A,
        json={
            "name": "m1",
            "routes": [{"account_id": acc["id"], "upstream_model": "deepseek-v4-pro"}],
            "visibility": "public",
        },
    )
    assert r.status_code == 201, r.text
    r = await client.put("/api/v1/keys/clients/Agent/agent-1", headers=as_app(), json={})
    assert r.status_code == 200 and r.json()["key"] is None
    created = (
        await client.get("/api/v1/keys/clients/Agent/agent-1/credential", headers=as_app())
    ).json()
    assert created["status"] == "active"

    [account], [key] = await _rows(UUID(TENANT))
    assert account.secret_kms and account.secret_kms.startswith(f"kms:v1:{ACCOUNT_KEY}:")
    assert account.secret_cipher is None and "sk-upstream" not in account.secret_kms
    assert account.secret_tail == "1234"
    assert key.secret_kms and key.secret_kms.startswith(f"kms:v1:{CLIENT_KEY}:")
    assert key.secret is None
    again = await client.get("/api/v1/keys/clients/Agent/agent-1/credential", headers=as_app())
    assert again.json()["key"] == created["key"]


async def test_gateway_decrypts_at_call_time_and_caches(
    gateway: tuple[httpx.AsyncClient, GatewayRuntime], upstream: FakeUpstream
) -> None:
    gw, _ = gateway
    s = await seed(TENANT_A, routes=[RouteSpec("a.test")])
    upstream.on("a.test", anthropic_json("一"), anthropic_json("二"))
    before = _decrypts()
    for _ in range(2):
        r = await gw.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg())
        assert r.status_code == 200, r.text
    assert upstream.hits("a.test")[-1].headers["x-api-key"] == "upstream-secret-a.test"
    assert _decrypts() - before == 1


async def test_gateway_kms_denied_fails_route_not_account(
    gateway: tuple[httpx.AsyncClient, GatewayRuntime], upstream: FakeUpstream
) -> None:
    gw, runtime = gateway
    version = LOCAL_KMS.rotate(ACCOUNT_KEY)
    s = await seed(TENANT_A, routes=[RouteSpec("a.test")])
    upstream.on("a.test", anthropic_json("hi"))
    LOCAL_KMS.disable(ACCOUNT_KEY, version)
    try:
        r = await gw.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg())
    finally:
        LOCAL_KMS.enable(ACCOUNT_KEY, version)
    assert r.status_code == 502, r.text
    assert r.json()["error"]["category"] == "upstream_error"
    assert not upstream.hits("a.test")
    _, issues = await runtime.health.lookup([], [s.accounts["a.test"]])
    assert issues == {}


async def test_kms_migrate_moves_legacy_columns(
    gateway: tuple[httpx.AsyncClient, GatewayRuntime], upstream: FakeUpstream
) -> None:
    gw, runtime = gateway
    s = await seed(TENANT_A, routes=[RouteSpec("a.test")])
    legacy = SecretCipher([SECRET_KEY])
    with TenantScope.enter(TENANT_A):
        async with get_sessionmaker()() as session:
            await session.execute(
                update(GwAccount).values(
                    secret_kms=None, secret_cipher=legacy.encrypt("upstream-secret-a.test")
                )
            )
            await session.execute(
                update(GwApiKey).values(secret_kms=None, secret=legacy.encrypt(s.secret))
            )
            await session.commit()
    upstream.on("a.test", anthropic_json("迁移前"), anthropic_json("迁移后"))

    runtime.config.forget()
    r = await gw.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg())
    assert r.status_code == 200, r.text
    assert upstream.hits("a.test")[-1].headers["x-api-key"] == "upstream-secret-a.test"

    secrets = ModelSecrets(KmsClient(LOCAL_KMS), legacy)
    assert await kms_migrate(secrets) == {"账号密钥": (1, 0), "客户端 Key 原文": (1, 0)}
    assert await kms_migrate(secrets) == {"账号密钥": (0, 0), "客户端 Key 原文": (0, 0)}

    [account], [key] = await _rows(TENANT_A)
    assert account.secret_kms and account.secret_cipher
    kms = KmsClient(LOCAL_KMS)
    assert (await kms.decrypt(account.secret_kms)).get_secret_value() == "upstream-secret-a.test"
    assert key.secret_kms and (await kms.decrypt(key.secret_kms)).get_secret_value() == s.secret

    runtime.config.forget()
    before = _decrypts()
    r = await gw.post("/v1/messages", headers={"x-api-key": s.secret}, json=_msg())
    assert r.status_code == 200, r.text
    assert upstream.hits("a.test")[-1].headers["x-api-key"] == "upstream-secret-a.test"
    assert _decrypts() - before == 1


async def test_kms_rewrap_moves_to_primary_version() -> None:
    s = await seed(TENANT_A, routes=[RouteSpec("a.test")])
    account_v = LOCAL_KMS.rotate(ACCOUNT_KEY)
    key_v = LOCAL_KMS.rotate(CLIENT_KEY)

    await KmsRewrap(get_sessionmaker(), ModelSecrets(KmsClient(LOCAL_KMS))).execute(None, None)

    [account], [key] = await _rows(TENANT_A)
    assert account.secret_kms and _version(account.secret_kms) == account_v
    assert key.secret_kms and _version(key.secret_kms) == key_v
    kms = KmsClient(LOCAL_KMS)
    assert (await kms.decrypt(key.secret_kms)).get_secret_value() == s.secret
