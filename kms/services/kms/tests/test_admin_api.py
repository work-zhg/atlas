"""管理接口：谁能进、级别（单把密钥 / 全部密钥取高的）、建密钥登记进用户中心、改调用方、审计查询、
定时任务、bootstrap、客户端库联调、迁移和表定义一致。"""

from __future__ import annotations

import asyncio

import httpx
from atlas_kms.audit import AuditEvent
from atlas_kms.db.session import get_sessionmaker
from atlas_kms.keys import Key, KeyVersion
from conftest import OTHER_TENANT, Env
from sqlalchemy import func, select, text, update


async def test_who_can_enter(env: Env) -> None:
    r = await env.http.get("/v1/me")
    assert r.status_code == 401 and r.json()["code"] == "NOT_LOGGED_IN"
    # 别的租户的人：哪怕给自己授了「密钥」也进不来（kms 只开给系统租户）
    outsider = env.uc.add("外人", tenant=OTHER_TENANT, key_all="OWNER", ops={"kms:audit"})
    r = await env.http.get("/v1/me", headers=env.as_(outsider))
    assert r.status_code == 403 and r.json()["code"] == "NOT_KMS_ADMIN"
    # 系统租户里没有任何「密钥」权限的人
    nobody = env.uc.add("路人")
    r = await env.http.get("/v1/me", headers=env.as_(nobody))
    assert r.status_code == 403 and r.json()["code"] == "NOT_KMS_ADMIN"

    me = (await env.http.get("/v1/me", headers=env.as_(env.reader))).json()
    assert me["key_all"] == "READ" and me["can_audit"] is False and me["rotation_days"] == 365
    me = (await env.http.get("/v1/me", headers=env.as_(env.auditor))).json()
    assert me["key_all"] == "NONE" and me["can_audit"] is True


async def test_levels_per_key_and_all(env: Env) -> None:
    model = await env.create_key("model.account", {"model-gateway": ["encrypt"]})
    mcp = await env.create_key("mcp.upstream", {"mcp-gateway": ["encrypt"]})
    # 「模型平台的密钥能改、别的只读」：全部只读 + model.account 读写
    p = env.uc.add("模型管理员", key_all="READ", keys={model["id"]: "WRITE"})
    h = env.as_(p)
    assert (await env.http.post(f"/v1/keys/{model['id']}/rotate", headers=h)).status_code == 200
    r = await env.http.post(f"/v1/keys/{mcp['id']}/rotate", headers=h)
    assert r.status_code == 403 and r.json()["code"] == "KEY_LEVEL_FORBIDDEN"
    # 建密钥要「全部密钥」读写
    r = await env.http.post(
        "/v1/keys", json={"code": "x.y", "callers": {"a": ["encrypt"]}}, headers=h
    )
    assert r.status_code == 403

    # 只授了一把密钥的人只看得到那一把
    q = env.uc.add("只管 mcp", keys={mcp["id"]: "READ"})
    items = (await env.http.get("/v1/keys", headers=env.as_(q))).json()["items"]
    assert [i["code"] for i in items] == ["mcp.upstream"] and items[0]["level"] == "READ"
    assert (await env.http.get(f"/v1/keys/{model['id']}", headers=env.as_(q))).status_code == 403

    # 只读的人看得到列表、详情，改不了
    r = await env.http.get("/v1/keys", headers=env.as_(env.reader))
    assert {i["code"] for i in r.json()["items"]} == {"model.account", "mcp.upstream"}
    r = await env.http.patch(
        f"/v1/keys/{mcp['id']}", json={"purpose": "x"}, headers=env.as_(env.reader)
    )
    assert r.status_code == 403


async def test_create_key_registers_in_user_center(env: Env) -> None:
    r = await env.http.post(
        "/v1/keys",
        json={"code": "Bad Code", "callers": {"a": ["encrypt"]}},
        headers=env.as_(env.writer),
    )
    assert r.status_code == 422 and r.json()["code"] == "INVALID_KEY_CODE"
    r = await env.http.post(
        "/v1/keys", json={"code": "a.b", "callers": {}}, headers=env.as_(env.writer)
    )
    assert r.status_code == 422 and r.json()["code"] == "NO_CALLERS"
    r = await env.http.post(
        "/v1/keys",
        json={"code": "a.b", "callers": {"gateway": ["decrypt"]}},
        headers=env.as_(env.writer),
    )
    assert r.status_code == 422 and r.json()["code"] == "RESERVED_CALLER"

    key = await env.create_key(
        "teamflow.webhook", {"teamflow": ["encrypt", "decrypt"]}, by=env.writer
    )
    assert key["versions"][0]["state"] == "primary" and key["created_by"] == "刘洋"
    assert key["callers"] == {"teamflow": ["encrypt", "decrypt"]}
    # 在用户中心登记成数据对象，建的人是 Owner：之后能按单把密钥授权
    assert env.uc.registered[key["id"]] == ("teamflow.webhook", str(env.writer.uid))
    me = (await env.http.get("/v1/me", headers=env.as_(env.writer))).json()
    assert me["key_levels"] == {key["id"]: "OWNER"}

    r = await env.http.post(
        "/v1/keys",
        json={"code": "teamflow.webhook", "callers": {"a": ["encrypt"]}},
        headers=env.as_(env.writer),
    )
    assert r.status_code == 409 and r.json()["code"] == "KEY_EXISTS"

    # 用户中心登记失败：整个不建
    env.uc.fail_register = True
    r = await env.http.post(
        "/v1/keys", json={"code": "c.d", "callers": {"a": ["encrypt"]}}, headers=env.as_(env.writer)
    )
    assert r.status_code == 400 and r.json()["code"] == "UC_REGISTER_FAILED"
    codes = [
        i["code"]
        for i in (await env.http.get("/v1/keys", headers=env.as_(env.owner))).json()["items"]
    ]
    assert codes == ["teamflow.webhook"]


async def test_callers_put_diffs_and_audits(env: Env) -> None:
    key = await env.create_key(
        "model.account", {"model-gateway": ["encrypt", "decrypt", "rewrap"], "llm": ["decrypt"]}
    )
    kid = key["id"]
    ct = (await env.encrypt("model-gateway", "model.account", "k")).json()["ciphertext"]
    # bench 来调被拒：详情的「不在调用方里」横幅
    await env.decrypt("bench", ct)
    await env.decrypt("bench", ct)
    detail = (await env.http.get(f"/v1/keys/{kid}", headers=env.as_(env.reader))).json()
    assert (
        detail["denied_callers"][0]["caller"] == "bench"
        and detail["denied_callers"][0]["count"] == 2
    )

    r = await env.http.put(
        f"/v1/keys/{kid}/callers",
        json={"callers": {"model-gateway": ["encrypt", "rewrap"], "bench": ["decrypt"]}},
        headers=env.as_(env.writer),
    )
    assert r.status_code == 200
    assert r.json()["callers"] == {"bench": ["decrypt"], "model-gateway": ["encrypt", "rewrap"]}
    assert (await env.decrypt("llm", ct)).status_code == 403  # 去掉立刻生效
    assert (await env.decrypt("bench", ct)).status_code == 200

    async with get_sessionmaker()() as s:
        rows = list(
            await s.scalars(
                select(AuditEvent)
                .where(AuditEvent.action.in_(["grant", "revoke"]))
                .order_by(AuditEvent.id)
            )
        )
    got = sorted((e.action, e.params["caller"], tuple(e.params["ops"]), e.actor_name) for e in rows)
    assert got == [
        ("grant", "bench", ("decrypt",), "刘洋"),
        ("revoke", "llm", ("decrypt",), "刘洋"),
        ("revoke", "model-gateway", ("decrypt",), "刘洋"),
    ]
    r = await env.http.put(
        f"/v1/keys/{kid}/callers",
        json={"callers": {"gateway": ["decrypt"]}},
        headers=env.as_(env.writer),
    )
    assert r.status_code == 422


async def test_audit_query_and_usage(env: Env) -> None:
    key = await env.create_key(
        "model.account", {"model-gateway": ["encrypt", "decrypt"], "llm": ["decrypt"]}
    )
    ct = (await env.encrypt("model-gateway", "model.account", "k")).json()["ciphertext"]
    for _ in range(3):
        await env.decrypt("llm", ct, **{"X-Request-Id": "abc123" + "0" * 26})
    await env.decrypt("bench", ct)

    r = await env.http.get("/v1/audit", headers=env.as_(env.reader))
    assert r.status_code == 403 and r.json()["code"] == "PERMISSION_DENIED"

    h = env.as_(env.auditor)
    all_ = (await env.http.get("/v1/audit", headers=h)).json()
    assert all_["total"] == 6  # 建密钥 + 加密 + 3 次解密 + 1 次被拒
    bad = (await env.http.get("/v1/audit", params={"outcome": "bad"}, headers=h)).json()
    assert [(i["caller"], i["reason"]) for i in bad["items"]] == [("bench", "not_granted")]
    admin = (await env.http.get("/v1/audit", params={"category": "admin"}, headers=h)).json()
    assert admin["items"][0]["action"] == "key_create"
    assert admin["items"][0]["params"]["callers"]["llm"] == ["decrypt"]
    by_req = (await env.http.get("/v1/audit", params={"q": "abc123"}, headers=h)).json()
    assert by_req["total"] == 3
    assert (await env.http.get("/v1/audit/callers", headers=h)).json() == [
        "bench",
        "llm",
        "model-gateway",
    ]

    listing = (await env.http.get("/v1/keys", headers=env.as_(env.reader))).json()
    assert listing["items"][0]["last24h"] == {
        "encrypt": 1,
        "decrypt": 3,
        "rewrap": 0,
        "data_key": 0,
        "denied": 1,
        "failed": 0,
    }
    assert listing["callers"] == ["llm", "model-gateway"]
    usage = (await env.http.get(f"/v1/keys/{key['id']}/usage", headers=env.as_(env.reader))).json()
    assert len(usage["days"]) == 14 and usage["days"][-1]["decrypt"] == 3
    detail = (await env.http.get(f"/v1/keys/{key['id']}", headers=env.as_(env.reader))).json()
    stats = {c["caller"]: c for c in detail["caller_stats"]}
    assert stats["llm"]["last24h"]["decrypt"] == 3 and stats["llm"]["last_call"]
    assert detail["versions"][0]["last_read"]


async def test_rotation_job_once_across_replicas(env: Env) -> None:
    from atlas_kms.jobs import KeyRotationJob

    key = await env.create_key("model.account", {"model-gateway": ["encrypt"]})
    job = KeyRotationJob(env.app.state.kms)
    assert await job.run() == 0
    async with get_sessionmaker()() as s:
        await s.execute(
            update(KeyVersion).values(
                created_at=KeyVersion.created_at - text("interval '366 days'")
            )
        )
        await s.commit()
    # 两个副本同时跑：只有一个轮换成
    done = await asyncio.gather(job.run(), KeyRotationJob(env.app.state.kms).run())
    assert sorted(done) == [0, 1]
    async with get_sessionmaker()() as s:
        k = await s.scalar(select(Key))
        assert k is not None and k.primary_version == 2
        ev = await s.scalar(select(AuditEvent).where(AuditEvent.action == "key_rotate"))
        assert ev is not None and ev.params == {"by": "定时任务", "from": 1, "to": 2}
    r = await env.encrypt("model-gateway", "model.account", "x")
    assert r.json()["version"] == 2
    detail = (await env.http.get(f"/v1/keys/{key['id']}", headers=env.as_(env.reader))).json()
    assert detail["next_rotation"] > detail["primary_created_at"]


async def test_audit_purge(env: Env) -> None:
    from atlas_kms.jobs import AuditPurgeJob

    await env.create_key("model.account", {"model-gateway": ["encrypt"]})
    for _ in range(3):
        await env.encrypt("model-gateway", "model.account", "x")
    async with get_sessionmaker()() as s:
        old = select(AuditEvent.id).where(AuditEvent.action == "encrypt").limit(2).scalar_subquery()
        await s.execute(
            update(AuditEvent)
            .where(AuditEvent.id.in_(old))
            .values(created_at=AuditEvent.created_at - text("interval '181 days'"))
        )
        await s.commit()
    assert await AuditPurgeJob(env.app.state.kms).run() == 2
    async with get_sessionmaker()() as s:
        assert await s.scalar(select(func.count()).select_from(AuditEvent)) == 2


async def test_bootstrap_idempotent(env: Env) -> None:
    from atlas_kms.bootstrap import bootstrap, parse_manifest

    manifest = parse_manifest(
        """[
          {"code": "model.account", "purpose": "供应商账号的 API Key",
           "callers": {"model-gateway": ["encrypt", "decrypt", "rewrap"], "llm": ["decrypt"]}},
          {"code": "uc.webhook", "callers": {"usercenter": ["encrypt", "decrypt"]}}
        ]"""
    )
    kms = env.app.state.kms
    first = await bootstrap(kms, manifest)
    assert first.created == ["model.account", "uc.webhook"]
    again = await bootstrap(kms, manifest)
    assert again.created == [] and again.unchanged == ["model.account", "uc.webhook"]
    more = parse_manifest('[{"code": "uc.webhook", "callers": {"usercenter": ["rewrap"]}}]')
    assert (await bootstrap(kms, more)).granted == {"uc.webhook": {"usercenter": ["rewrap"]}}
    r = await env.encrypt("model-gateway", "model.account", "x")
    assert r.status_code == 200
    items = (await env.http.get("/v1/keys", headers=env.as_(env.owner))).json()["items"]
    assert {i["code"]: i["callers"] for i in items}["uc.webhook"] == {
        "usercenter": ["encrypt", "decrypt", "rewrap"]
    }
    assert env.uc.registered == {}  # 运维命令建的不登记用户中心


async def test_client_library_against_real_api(env: Env) -> None:
    """客户端库 atlas_kmsclient 连真的加解密接口：加密、解密、seal / open、换新任务。"""
    from atlas_kmsclient import KmsClient, KmsError, KmsErrorKind, RewrapJob

    await env.create_key(
        "mcp.upstream", {"mcp-gateway": ["encrypt", "decrypt", "rewrap", "data_key"]}
    )
    transport = httpx.ASGITransport(app=env.app)
    kms = KmsClient.http(
        "http://kms",
        "mcp-gateway",
        transport=transport,
        headers=lambda: {"X-Tenant-Id": str(OTHER_TENANT)},
    )
    ct = await kms.encrypt("mcp.upstream", "上游 token")
    assert (await kms.decrypt(ct)).get_secret_value() == "上游 token"
    blob = await kms.seal("mcp.upstream", b"x" * 100_000)
    assert await kms.open(blob) == b"x" * 100_000

    key_id = (await env.http.get("/v1/keys", headers=env.as_(env.owner))).json()["items"][0]["id"]
    await env.http.post(f"/v1/keys/{key_id}/rotate", headers=env.as_(env.owner))
    rows = {1: ct}

    def save(i: int, new: str) -> None:
        rows[i] = new

    assert await RewrapJob(kms).run(list(rows.items()), save) == 1
    assert ":mcp.upstream:2:" in rows[1]

    other = KmsClient.http("http://kms", "llm", transport=transport)
    try:
        await other.decrypt(ct)
        raise AssertionError("应该被拒")
    except KmsError as e:
        assert e.kind is KmsErrorKind.DENIED and e.code == "NOT_GRANTED"
    async with get_sessionmaker()() as s:
        tenants = set(
            await s.scalars(
                select(AuditEvent.tenant_uuid).where(AuditEvent.caller_code == "mcp-gateway")
            )
        )
    assert tenants == {OTHER_TENANT}  # 透传的身份头进了审计


async def test_migration_matches_models() -> None:
    """迁移建出来的表和表定义一致（autogenerate 比不出差异）。

    只比本服务的表：同一个库里还有嵌入的应用配置（系统参数）的表，归 atlas_appconfig 自己的迁移。
    """
    from alembic.autogenerate import compare_metadata
    from alembic.migration import MigrationContext
    from atlas_kms.db.models import Base
    from atlas_kms.db.session import get_engine

    own = set(Base.metadata.tables)

    def _include(name, type_, _parent):  # type: ignore[no-untyped-def]
        return type_ != "table" or name in own

    def _diff(conn):  # type: ignore[no-untyped-def]
        ctx = MigrationContext.configure(
            conn, opts={"compare_type": True, "include_name": _include}
        )
        return compare_metadata(ctx, Base.metadata)

    async with get_engine().connect() as conn:
        diff = await conn.run_sync(_diff)
    assert diff == []


async def test_system_params_owner_only(env: Env) -> None:
    """系统参数（轮换周期……）：「全部密钥」只读能看，Owner 能改；改了下一轮检查就按新的。"""
    from atlas_appconfig import LiveParams
    from atlas_kms.params import kms_config
    from atlas_kms.settings import get_settings

    config = kms_config()
    await config.register()
    r = await env.http.get("/v1/configs", headers=env.as_(env.reader))
    assert r.status_code == 200, r.text
    entry = {c["key"]: c for c in r.json()}["key.rotation_days"]
    assert entry["default"] == 365
    body = {"value": 90, "expected_version": entry["version"]}
    url = "/v1/configs/key.rotation_days"
    r = await env.http.put(url, json=body, headers=env.as_(env.writer))
    assert r.status_code == 403 and r.json()["code"] == "KEY_LEVEL_FORBIDDEN"
    r = await env.http.put(url, json=body, headers=env.as_(env.owner))
    assert r.status_code == 200, r.text

    live = LiveParams(get_settings(), config, poll_s=0)
    await live.start()
    try:
        assert env.app.state.kms.policy.period.days == 90
        me = (await env.http.get("/v1/me", headers=env.as_(env.reader))).json()
        assert me["rotation_days"] == 90
    finally:
        version = (await env.http.get(url, headers=env.as_(env.owner))).json()["version"]
        r = await env.http.put(
            url, json={"value": None, "expected_version": version}, headers=env.as_(env.owner)
        )
        assert r.status_code == 200, r.text
        await live.refresh()
        await live.stop()
    assert get_settings().rotation_days == 365
