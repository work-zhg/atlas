"""上游凭据、智能体 Key 原文交 KMS（c4-model/kms/design-kms.html 接入 3、4）：保存时加密、
调上游时才解、认 Key 只按摘要、迁移命令搬旧列、轮换后换新。KMS 是 conftest 里的 LOCAL_KMS。"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
import pytest
from atlas_kmsclient import KmsClient
from atlas_mcpgateway.__main__ import kms_migrate
from atlas_mcpgateway.db.models import ApiKey, McpService
from atlas_mcpgateway.db.session import get_sessionmaker
from atlas_mcpgateway.keys.secret import KeySecret
from atlas_mcpgateway.kms import CLIENT_KEY, UPSTREAM_KEY
from atlas_mcpgateway.maintainer import rewrap_secrets
from atlas_tenancy import TenantScope
from conftest import LOCAL_KMS
from fake_upstreams import REST_KEY, FakeRest
from gateway_testkit import (
    ADMIN,
    ATLAS,
    TEST_TENANT,
    agent_key,
    as_user,
    grant,
    key_id_of,
    mcp_client,
)
from mcp.shared.exceptions import MCPError
from sqlalchemy import select, update


async def _service(client: httpx.AsyncClient, base: str) -> None:
    r = await client.post(
        "/api/v1/services",
        json={
            "kind": "rest",
            "name": "crm",
            "connection": {
                "base_url": f"{base}/rest/api",
                "spec_url": f"{base}/rest/openapi.json",
            },
            "credential": {
                "type": "apikey",
                "where": "header",
                "key": "X-Api-Key",
                "secret": REST_KEY,
            },
            "selected": ["GET /customers/{id}"],
        },
        headers=as_user(ADMIN),
    )
    assert r.status_code == 201, r.text


async def _agent(client: httpx.AsyncClient) -> dict[str, Any]:
    """智能体 Key，授了 crm 的全部工具。"""
    key = await agent_key(client, "agent-1")
    r = await grant(client, "crm", await key_id_of(client, str(key["key_uid"])), "all")
    assert r.status_code == 200, r.text
    return key


async def _fetch(client: httpx.AsyncClient) -> str:
    """Atlas 来取智能体 Key 的原文。"""
    r = await client.get(
        "/internal/client-keys",
        params={"client_type": "Agent", "client_code": "agent-1"},
        headers=ATLAS,
    )
    assert r.status_code == 200, r.text
    return str(r.json()["key"])


async def _call(app: Any, key: str) -> Any:
    async with mcp_client(app, "crm", key) as c:
        return await c.call_tool_mcp("get_customer", {"id": "C1"})


async def _rows() -> tuple[McpService, ApiKey]:
    with TenantScope.enter(UUID(TEST_TENANT)):
        async with get_sessionmaker()() as session:
            svc = await session.scalar(select(McpService))
            key = await session.scalar(select(ApiKey))
            assert svc is not None and key is not None
            return svc, key


async def _plain(ciphertext: str | None) -> str:
    assert ciphertext
    return (await KmsClient(LOCAL_KMS).decrypt(ciphertext)).get_secret_value()


def _version(ciphertext: str | None) -> int:
    """kms:v1:<编码>:<版本>:<正文>"""
    assert ciphertext
    return int(ciphertext.split(":")[3])


async def test_secrets_are_sealed_and_used_at_call_time(
    app: Any, client: httpx.AsyncClient, fake_rest: FakeRest, upstream_base: str
) -> None:
    await _service(client, upstream_base)
    created = await _agent(client)

    svc, key = await _rows()
    # 库里只有 KMS 密文、摘要和末 4 位
    assert svc.credential_secret_kms and svc.credential_secret_kms.startswith(
        f"kms:v1:{UPSTREAM_KEY}:"
    )
    assert svc.credential_secret is None and svc.credential_tail == REST_KEY[-4:]
    assert await _plain(svc.credential_secret_kms) == REST_KEY
    assert key.secret is None and key.secret_digest == KeySecret(created["key"]).digest
    assert key.secret_kms and key.secret_kms.startswith(f"kms:v1:{CLIENT_KEY}:")
    # Atlas 再来取，经 KMS 解出同一把
    assert await _fetch(client) == created["key"]

    # 认 Key 按摘要；上游凭据由网关解开后注入
    result = await _call(app, created["key"])
    assert result.is_error is False
    assert fake_rest.seen[-1][3]["x-api-key"] == REST_KEY
    page = (await client.get("/api/v1/services/crm", headers=as_user(ADMIN))).json()
    assert page["credential"]["hint"] == f"••••{REST_KEY[-4:]}"


async def test_upstream_secret_denied_is_upstream_unavailable(
    app: Any, client: httpx.AsyncClient, fake_rest: FakeRest, upstream_base: str
) -> None:
    # 这个测试单独用一个版本：停用它不影响别的测试
    version = LOCAL_KMS.rotate(UPSTREAM_KEY)
    await _service(client, upstream_base)
    created = await _agent(client)
    seen = len(fake_rest.seen)
    LOCAL_KMS.disable(UPSTREAM_KEY, version)
    try:
        with pytest.raises(MCPError) as denied:
            await _call(app, created["key"])
    finally:
        LOCAL_KMS.enable(UPSTREAM_KEY, version)
    assert denied.value.error.data["reason"] == "upstream_unavailable"
    assert len(fake_rest.seen) == seen  # 没去调上游


async def test_kms_migrate_moves_legacy_columns(
    app: Any, client: httpx.AsyncClient, fake_rest: FakeRest, upstream_base: str
) -> None:
    await _service(client, upstream_base)
    created = await _agent(client)
    # 回到迁移前：上游凭据、智能体 Key 原文都是旧列里的明文（摘要已由迁移 g0006 算好）
    with TenantScope.enter(UUID(TEST_TENANT)):
        async with get_sessionmaker()() as session:
            await session.execute(
                update(McpService).values(credential_secret=REST_KEY, credential_secret_kms=None)
            )
            await session.execute(update(ApiKey).values(secret=created["key"], secret_kms=None))
            await session.commit()

    # 新代码在新列为空时读旧列：先发版、后跑命令，调用不断
    assert await _fetch(client) == created["key"]
    assert (await _call(app, created["key"])).is_error is False
    assert fake_rest.seen[-1][3]["x-api-key"] == REST_KEY

    kms = KmsClient(LOCAL_KMS)
    assert await kms_migrate(kms) == {
        "服务的上游凭据": (1, 0),
        "智能体 Key 原文": (1, 0),
        "平台服务的上游凭据": (0, 0),
    }
    # 可以重复跑：新列有了就不再动
    assert await kms_migrate(kms) == {
        "服务的上游凭据": (0, 0),
        "智能体 Key 原文": (0, 0),
        "平台服务的上游凭据": (0, 0),
    }
    svc, key = await _rows()
    assert svc.credential_secret == REST_KEY  # 旧列先留着，下个版本删
    assert await _plain(svc.credential_secret_kms) == REST_KEY
    assert await _plain(key.secret_kms) == created["key"]

    calls = sum(1 for op, code in LOCAL_KMS.calls if op == "decrypt" and code == UPSTREAM_KEY)
    assert (await _call(app, created["key"])).is_error is False
    assert fake_rest.seen[-1][3]["x-api-key"] == REST_KEY
    # 这次调上游走的是 KMS
    assert sum(1 for op, c in LOCAL_KMS.calls if op == "decrypt" and c == UPSTREAM_KEY) > calls


async def test_rewrap_moves_to_primary_version(
    client: httpx.AsyncClient, upstream_base: str
) -> None:
    await _service(client, upstream_base)
    created = await _agent(client)
    upstream_v = LOCAL_KMS.rotate(UPSTREAM_KEY)
    key_v = LOCAL_KMS.rotate(CLIENT_KEY)

    assert await rewrap_secrets(KmsClient(LOCAL_KMS)) == 2

    svc, key = await _rows()
    assert _version(svc.credential_secret_kms) == upstream_v
    assert _version(key.secret_kms) == key_v
    assert await _plain(key.secret_kms) == created["key"]
    assert await rewrap_secrets(KmsClient(LOCAL_KMS)) == 0
