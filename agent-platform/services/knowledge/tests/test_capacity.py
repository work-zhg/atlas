from __future__ import annotations

import json
from typing import Any

from atlas_appconfig.db import config_table, revision_table
from atlas_knowledge.db.session import get_sessionmaker
from atlas_knowledge.params import DEFAULT_STORAGE_MB
from conftest import OTHER_TENANT, TEST_TENANT, ops_request
from sqlalchemy import delete, select

ALICE = {"X-Uid": "alice"}
BOB_ELSEWHERE = {"X-Uid": "bob", "X-Tenant-Id": OTHER_TENANT}
CUSTOM = {
    "mode": "custom",
    "rules": {"segmentation": {"separator": "\\n\\n", "max_tokens": 200, "chunk_overlap": 0}},
}


async def _ops(client: Any, method: str, path: str, body: object = None) -> Any:
    return await client.request(method, path, **ops_request(method, path, body))


async def _dataset(client: Any, headers: dict[str, str] = ALICE) -> str:
    r = await client.post(
        "/v1/datasets",
        json={"name": "制度库", "embedding_model": "fake-embedding"},
        headers=headers,
    )
    assert r.status_code == 201, r.text
    return r.json()["id"]  # type: ignore[no-any-return]


async def _upload(client: Any, ds: str, size: int, headers: dict[str, str] = ALICE) -> Any:
    return await client.post(
        f"/v1/datasets/{ds}/documents",
        files=[("files", ("a.txt", b"x" * size, "text/plain"))],
        data={"process_rule": json.dumps(CUSTOM)},
        headers=headers,
    )


async def _reset_default() -> None:
    async with get_sessionmaker()() as s:
        ids = select(config_table.c.config_uuid).where(
            config_table.c.key == DEFAULT_STORAGE_MB.name
        )
        await s.execute(delete(revision_table).where(revision_table.c.config_uuid.in_(ids)))
        await s.execute(delete(config_table).where(config_table.c.key == DEFAULT_STORAGE_MB.name))
        await s.commit()


async def test_upload_is_refused_when_the_tenant_quota_is_full(client: Any) -> None:
    ds = await _dataset(client)
    path = f"/ops/v1/quotas/{TEST_TENANT}"
    r = await _ops(client, "PUT", path, {"storage_bytes": 100})
    assert r.status_code == 200, r.text
    assert r.json()["quota"] == {"storage_bytes": 100} and r.json()["is_default"] is False

    assert (await _upload(client, ds, 60)).status_code == 201
    r = await _upload(client, ds, 50)
    assert r.status_code == 409 and "存储配额已满" in r.json()["message"], r.text
    mine = (await client.get("/v1/capacity", headers=ALICE)).json()
    assert mine == {"quota_bytes": 100, "used_bytes": 60, "is_default": False}
    other_ds = await _dataset(client, BOB_ELSEWHERE)
    assert (await _upload(client, other_ds, 500, BOB_ELSEWHERE)).status_code == 201

    usage = (await _ops(client, "GET", f"/ops/v1/usage/{TEST_TENANT}")).json()
    assert usage["usage"] == {"storage_bytes": 60}
    listed = (await _ops(client, "GET", "/ops/v1/quotas")).json()
    assert listed["total"] == 1
    assert [(t["tenant_uuid"], t["usage"]) for t in listed["tenants"]] == [
        (TEST_TENANT, {"storage_bytes": 60})
    ]
    total = (await _ops(client, "GET", "/ops/v1/capacity")).json()
    assert total["usage"]["storage_bytes"] == 560
    r = await _ops(client, "PUT", path, {"use_default": True})
    assert r.json()["is_default"] is True and r.json()["quota"] == {"storage_bytes": None}
    assert (await _upload(client, ds, 50)).status_code == 201


async def test_default_quota_is_a_system_param(client: Any) -> None:
    await client._transport.app.state.capacity.config.register()  # type: ignore[attr-defined]
    try:
        r = await _ops(client, "PUT", "/ops/v1/quotas/default", {"storage_bytes": 3 * 1024 * 1024})
        assert r.status_code == 200 and r.json() == {"storage_bytes": 3 * 1024 * 1024}, r.text
        quotas = (await _ops(client, "GET", "/ops/v1/quotas")).json()
        assert quotas["default"] == {"storage_bytes": 3 * 1024 * 1024}
        configs = (await _ops(client, "GET", "/ops/v1/configs")).json()
        assert any(c["key"] == DEFAULT_STORAGE_MB.name for c in configs)
        mine = (await client.get("/v1/capacity", headers=ALICE)).json()
        assert mine["quota_bytes"] == 3 * 1024 * 1024 and mine["is_default"] is True
    finally:
        await _reset_default()


async def test_ingest_limits_are_system_params(client: Any) -> None:
    from atlas_knowledge.document.limits import MAX_DOCUMENTS, UPLOAD_MAX_MB

    config = client._transport.app.state.capacity.config

    async def put(key: Any, value: int) -> None:
        path = f"/ops/v1/configs/{key.name}"
        await config.register()
        entry = (await _ops(client, "GET", path)).json()
        r = await _ops(client, "PUT", path, {"value": value, "expected_version": entry["version"]})
        assert r.status_code == 200, r.text

    async def reset(*keys: Any) -> None:
        async with get_sessionmaker()() as s:
            names = [k.name for k in keys]
            ids = select(config_table.c.config_uuid).where(config_table.c.key.in_(names))
            await s.execute(delete(revision_table).where(revision_table.c.config_uuid.in_(ids)))
            await s.execute(delete(config_table).where(config_table.c.key.in_(names)))
            await s.commit()

    ds = await _dataset(client)
    assert (await client.get("/v1/meta", headers=ALICE)).json()["upload_max_bytes"] == 50 * 1024**2
    try:
        await put(UPLOAD_MAX_MB, 1)
        await put(MAX_DOCUMENTS, 1)
        assert (await client.get("/v1/meta", headers=ALICE)).json()["upload_max_bytes"] == 1024**2
        r = await _upload(client, ds, 1024**2 + 1)
        assert r.status_code == 400 and "1 MB" in r.text, r.text
        assert (await _upload(client, ds, 10)).status_code == 201
        r = await _upload(client, ds, 10)
        assert r.status_code == 400 and "最多 1 份" in r.text, r.text
    finally:
        await reset(UPLOAD_MAX_MB, MAX_DOCUMENTS)
