"""模型市场（c4-model/modelgateway/code-market.html）：运营人员上架、企业添加、调用、按企业限流、
开通时默认添加（初始化项 default_models）、下架 / 停用 / 撤回、模型名全平台唯一。"""

from __future__ import annotations

import json
import time
from collections.abc import AsyncIterator
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from atlas_modelgateway.db.models import GwMarketAdoption
from atlas_modelgateway.db.session import get_sessionmaker
from atlas_modelgateway.gateway.app import build_runtime, create_gateway_app
from atlas_modelgateway.gateway.config import MarketQuota, ModelEntry
from atlas_modelgateway.gateway.format import AddressGuard
from atlas_modelgateway.gateway.market_limit import MarketLimiter
from atlas_modelgateway.settings import get_settings
from atlas_modelgateway.shared.kernel import GatewayError, ModelCaps, Price
from atlas_opsapi import sign
from atlas_tenancy import SystemReason, TenantScope
from conftest import _OpenGuard
from gw_testkit import FakeUpstream, anthropic_json, error, seed
from modelgw_testkit import ADMIN, ALICE, OTHER_TENANT, TENANT, as_app, as_user
from pydantic import SecretStr
from sqlalchemy import select

OPS_KEY = "ops-key-for-market-tests"


@pytest.fixture
async def platform(
    monkeypatch: pytest.MonkeyPatch,
    perms: Any,
    upstream: FakeUpstream,
    fake_uc: httpx.MockTransport,
) -> AsyncIterator[httpx.AsyncClient]:
    from atlas_modelgateway.api.app import create_app

    monkeypatch.setattr(get_settings(), "ops_api_key", SecretStr(OPS_KEY))
    application = create_app(
        perms=perms, probe_transport=upstream.transport(), uc_transport=fake_uc
    )
    application.state.guard = _OpenGuard()
    async with (
        application.router.lifespan_context(application),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=application), base_url="http://platform"
        ) as c,
    ):
        yield c


async def ops(c: httpx.AsyncClient, method: str, path: str, body: Any = None) -> httpx.Response:
    raw = b"" if body is None else json.dumps(body).encode()
    headers = sign(OPS_KEY.encode(), method, path, raw)
    if raw:
        headers["Content-Type"] = "application/json"
    return await c.request(method, path, content=raw, headers=headers)


def _model(name: str = "qwen4-35b-a3b", **extra: Any) -> dict[str, Any]:
    return {
        "name": name,
        "display_name": "Qwen4 35B-A3B",
        "caps": {
            "interfaces": ["chat"],
            "vision": True,
            "tools": True,
            "thinking": "optional",
            "context_window": 65536,
        },
        "provider": "anthropic",
        "endpoints": {"anthropic": "https://qwen.test/anthropic"},
        "upstream_model": "qwen-up",
        "secret": "sk-market-upstream-1234",
        "limit": {"rpm": 20, "concurrency": 2},
        **extra,
    }


async def _list(c: httpx.AsyncClient, uid: str = ADMIN, tenant: str = TENANT) -> list[dict]:
    r = await c.get("/api/v1/models", headers=as_user(uid, tenant))
    assert r.status_code == 200, r.text
    return r.json()  # type: ignore[no-any-return]


async def test_ops_lists_a_model_and_a_tenant_adopts_it(platform: httpx.AsyncClient) -> None:
    c = platform
    # 只认运营中心
    assert (await c.get("/ops/v1/market/models")).status_code == 401
    providers = (await ops(c, "GET", "/ops/v1/market/providers")).json()
    assert "deepseek" in {p["code"] for p in providers}
    r = await ops(c, "POST", "/ops/v1/market/models", _model())
    assert r.status_code == 201, r.text
    m = r.json()
    assert m["status"] == "listed" and m["upstream"]["secret_masked"] == "…1234"
    assert "secret" not in json.dumps(m["upstream"]).replace("secret_masked", "")

    # 企业看到的：没有上游
    listed = (await c.get("/api/v1/market/models", headers=as_user(ALICE))).json()
    assert [x["name"] for x in listed] == ["qwen4-35b-a3b"]
    assert "upstream" not in listed[0] and listed[0]["adoption"] is None
    # 添加要模型管理员
    body = {"market_model_id": m["id"]}
    r = await c.post("/api/v1/market/adoptions", json=body, headers=as_user(ALICE))
    assert r.status_code == 403
    r = await c.post("/api/v1/market/adoptions", json=body, headers=as_user(ADMIN))
    assert r.status_code == 201, r.text
    adoption = r.json()["adoption"]
    assert adoption["visibility"] == "public" and adoption["source"] == "TENANT"
    assert adoption["limit"] == {"rpm": 20, "concurrency": 2}
    again = await c.post("/api/v1/market/adoptions", json=body, headers=as_user(ADMIN))
    assert again.status_code == 409

    # 和本企业登记的模型放在同一张表里：来源标「模型市场」，没有线路
    models = {x["name"]: x for x in await _list(c)}
    q = models["qwen4-35b-a3b"]
    assert q["source"] == "market" and q["routes"] == [] and q["status"] == "available"
    assert q["market"]["adoption_source"] == "TENANT"
    # 普通员工：全员可选的能看到
    assert "qwen4-35b-a3b" in {x["name"] for x in await _list(c, ALICE)}
    # 别的企业没添加：看不到
    assert "qwen4-35b-a3b" not in {x["name"] for x in await _list(c, ADMIN, OTHER_TENANT)}

    # 应用的新客户端 Key 默认带上全部公有对话模型（包括市场模型）；内部目录带可见范围和来源
    r = await c.put(
        "/api/v1/keys/clients/Agent/agent-1", json={"name": "通用助手"}, headers=as_app()
    )
    assert r.status_code == 200, r.text
    assert [x["name"] for x in r.json()["models"]] == ["qwen4-35b-a3b"]
    catalog = (await c.get("/api/v1/models", headers=as_app())).json()
    [entry] = [x for x in catalog if x["name"] == "qwen4-35b-a3b"]
    assert (entry["visibility"], entry["source"], entry["supports_vision"]) == (
        "public",
        "market",
        True,
    )

    # 改成授权后可选：在用户中心登记数据对象；没授权的员工看不到了
    r = await c.patch(
        f"/api/v1/market/adoptions/{adoption['id']}",
        json={"visibility": "private"},
        headers=as_user(ADMIN),
    )
    assert r.status_code == 200, r.text
    assert "qwen4-35b-a3b" not in {x["name"] for x in await _list(c, ALICE)}
    # 和本企业登记的私有模型一样授权（列表里的 id 是市场模型的）
    r = await c.post(
        f"/api/v1/models/{m['id']}/grants",
        json=[{"subject_type": "user", "subject_id": ALICE}],
        headers=as_user(ADMIN),
    )
    assert r.status_code == 200, r.text
    assert "qwen4-35b-a3b" in {x["name"] for x in await _list(c, ALICE)}

    # 移除：各 Key 里它不再生效
    r = await c.delete(f"/api/v1/market/adoptions/{adoption['id']}", headers=as_user(ADMIN))
    assert r.status_code == 200
    key = (await c.get("/api/v1/keys/clients/Agent/agent-1/credential", headers=as_app())).json()
    assert key["status"] == "no_models"


async def test_model_names_are_unique_across_the_platform(platform: httpx.AsyncClient) -> None:
    c = platform
    await seed(UUID(TENANT), model="m-own")
    r = await ops(c, "POST", "/ops/v1/market/models", _model("m-own"))
    assert r.status_code == 409 and "全平台唯一" in r.json()["message"]
    assert (await ops(c, "POST", "/ops/v1/market/models", _model("m-market"))).status_code == 201
    # 企业不能登记和市场模型同名的模型
    r = await c.post(
        "/api/v1/models",
        json={
            "name": "m-market",
            "display_name": "x",
            "routes": [{"account_id": str(uuid4())}],
        },
        headers=as_user(ADMIN),
    )
    assert r.status_code == 409 and "模型市场" in r.json()["message"]


async def test_default_models_setup_item(platform: httpx.AsyncClient) -> None:
    c = platform
    t1, t2 = str(uuid4()), str(uuid4())
    basics = {"admin_uuid": ADMIN, "apps": ["atlas"]}
    # 市场里没有标「开通时默认添加」的：跳过（不算失败）
    r = await ops(c, "PUT", f"/ops/v1/tenants/{t1}", {"setup": {}, "basics": basics})
    assert r.status_code == 200, r.text
    assert r.json()["setup"] == [
        {
            "item": "default_models",
            "status": "SKIPPED",
            "note": "模型市场里没有开通时默认添加的模型",
        }
    ]
    listed = (await ops(c, "GET", "/ops/v1/tenant-setup")).json()
    assert [(i["code"], i["default_on"]) for i in listed] == [("default_models", True)]

    await ops(c, "POST", "/ops/v1/market/models", _model(default_adopt=True))
    await ops(c, "POST", "/ops/v1/market/models", _model("other", display_name="另一个"))
    r = await ops(c, "PUT", f"/ops/v1/tenants/{t2}", {"setup": {"default_models": True}})
    assert r.json()["setup"] == [
        {"item": "default_models", "status": "DONE", "note": "Qwen4 35B-A3B"}
    ]
    with TenantScope.enter(UUID(t2)):
        async with get_sessionmaker()() as s:
            rows = list(await s.scalars(select(GwMarketAdoption)))
    assert [(r.source, r.visibility) for r in rows] == [("OPEN_DEFAULT", "public")]
    # 重做：做过
    r = await ops(c, "PUT", f"/ops/v1/tenants/{t2}", {"setup": {"default_models": True}})
    assert r.json()["setup"][0]["status"] == "ALREADY"
    # 关闭租户：添加记录（引用）一起删，市场模型不动
    for _ in range(5):
        out = (await ops(c, "DELETE", f"/ops/v1/tenants/{t2}")).json()
        if not out["remaining"]:
            break
    with TenantScope.system(SystemReason.OPS):
        async with get_sessionmaker()() as s:
            left = list(
                await s.scalars(
                    select(GwMarketAdoption).where(GwMarketAdoption.tenant_uuid == UUID(t2))
                )
            )
    assert left == []
    assert len((await ops(c, "GET", "/ops/v1/market/models")).json()) == 2


async def test_calls_go_to_the_market_upstream_and_follow_its_status(
    platform: httpx.AsyncClient, upstream: FakeUpstream
) -> None:
    c = platform
    m = (await ops(c, "POST", "/ops/v1/market/models", _model(default_adopt=True))).json()
    await ops(c, "PUT", f"/ops/v1/tenants/{TENANT}", {"setup": {"default_models": True}})
    await c.put("/api/v1/keys/clients/Agent/a1", json={"name": "通用助手"}, headers=as_app())
    key = (await c.get("/api/v1/keys/clients/Agent/a1/credential", headers=as_app())).json()
    secret = key["key"]

    settings = get_settings()
    runtime = build_runtime(
        settings, transport=upstream.transport(), guard=AddressGuard(enabled=False)
    )
    app = create_gateway_app(settings, runtime=runtime)
    body = {
        "model": "qwen4-35b-a3b",
        "max_tokens": 10,
        "messages": [{"role": "user", "content": "hi"}],
    }
    upstream.on("qwen.test", anthropic_json("好"))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://gw") as gw,
    ):
        r = await gw.post("/v1/messages", headers={"x-api-key": secret}, json=body)
        assert r.status_code == 200, r.text
        sent = upstream.hits("qwen.test")[0]
        # 走市场模型的上游：上游模型名、平台的密钥
        assert sent.body["model"] == "qwen-up"
        assert sent.headers["x-api-key"] == "sk-market-upstream-1234"

        # 停用：所有企业马上不能用
        await ops(c, "POST", f"/ops/v1/market/models/{m['id']}/disable")
        runtime.config.forget()
        r = await gw.post("/v1/messages", headers={"x-api-key": secret}, json=body)
        assert r.status_code == 403 and "已停用" in r.text
        # 恢复、下架：已添加的照常用；别的企业不能再添加
        await ops(c, "POST", f"/ops/v1/market/models/{m['id']}/enable")
        await ops(c, "POST", f"/ops/v1/market/models/{m['id']}/delist", {"reason": "换代"})
        runtime.config.forget()
        r = await gw.post("/v1/messages", headers={"x-api-key": secret}, json=body)
        assert r.status_code == 200, r.text
        r = await c.post(
            "/api/v1/market/adoptions",
            json={"market_model_id": m["id"]},
            headers=as_user(ADMIN, OTHER_TENANT),
        )
        assert r.status_code == 409 and "已下架" in r.json()["message"]
        # 还有企业添加着：不能删除
        assert (await ops(c, "DELETE", f"/ops/v1/market/models/{m['id']}")).status_code == 409

        # 运营人员调这个企业的上限、撤回
        [adopted] = (await ops(c, "GET", f"/ops/v1/market/tenants/{TENANT}/adoptions")).json()
        r = await ops(
            c,
            "PATCH",
            f"/ops/v1/market/tenants/{TENANT}/adoptions/{adopted['adoption']['id']}",
            {"rpm": 100, "concurrency": 5},
        )
        assert r.json()["adoption"]["limit"] == {"rpm": 100, "concurrency": 5}
        assert r.json()["adoption"]["limit_overridden"] is True
        r = await ops(
            c, "DELETE", f"/ops/v1/market/tenants/{TENANT}/adoptions/{adopted['adoption']['id']}"
        )
        assert r.status_code == 200
        runtime.config.forget()
        r = await gw.post("/v1/messages", headers={"x-api-key": secret}, json=body)
        assert r.status_code == 403
    await runtime.upstream.aclose()
    assert (await ops(c, "DELETE", f"/ops/v1/market/models/{m['id']}")).status_code == 200


async def test_market_model_issue_is_cleared_by_update_probe_and_patrol(
    platform: httpx.AsyncClient, upstream: FakeUpstream
) -> None:
    """市场模型的上游被网关标了异常（如换了 Key、旧的 401）后：运营改上游、测试连接成功、巡检测通，
    都会解除。原先只有企业账号会解除，市场模型的标记一直留着 → 企业侧 no_route、平台侧探测正常。"""
    from atlas_jobs import NoParams
    from atlas_modelgateway.jobs import AccountCheck
    from atlas_modelgateway.shared.health import AccountIssue

    c = platform
    state = c._transport.app.state  # type: ignore[attr-defined]
    health = state.health
    m = (await ops(c, "POST", "/ops/v1/market/models", _model())).json()
    mid = UUID(m["id"])
    upstream.on("qwen.test", anthropic_json("好"))

    async def abnormal() -> bool:
        _, issues = await health.lookup([], [mid])
        return mid in issues

    # 运营换了密钥：只传这一项，别的不变
    await health.mark(mid, AccountIssue.AUTH_FAILED, "HTTP 401")
    r = await ops(c, "PATCH", f"/ops/v1/market/models/{m['id']}", {"secret": "sk-new-5678"})
    assert r.status_code == 200, r.text
    after = r.json()
    assert after["upstream"]["secret_masked"] == "…5678"
    for field in ("name", "display_name", "caps", "price", "limit", "default_adopt"):
        assert after[field] == m[field]
    assert after["upstream"]["endpoints"] == m["upstream"]["endpoints"]
    assert not await abnormal()

    # 测试连接成功
    await health.mark(mid, AccountIssue.AUTH_FAILED, "HTTP 401")
    r = await ops(c, "POST", f"/ops/v1/market/models/{m['id']}/probe")
    assert r.json()["ok"] is True, r.text
    assert not await abnormal()

    # 巡检：上游还是坏的就留着，好了就解除
    await health.mark(mid, AccountIssue.AUTH_FAILED, "HTTP 401")
    job = AccountCheck(
        get_sessionmaker(),
        secrets=state.secrets,
        catalog=state.catalog,
        guard=state.guard,
        health=health,
        client=state.probe_client,
    )
    upstream.script["qwen.test"] = [error(401, {"error": {"message": "bad key"}})]
    await job.execute(None, NoParams())  # type: ignore[arg-type]
    assert await abnormal()
    upstream.script["qwen.test"] = [anthropic_json("好")]
    await job.execute(None, NoParams())  # type: ignore[arg-type]
    assert not await abnormal()


# ───────────────────────────── 按企业限流（真 Redis）


@pytest.fixture
async def redis() -> AsyncIterator[Any]:
    import redis.asyncio as aioredis

    client = aioredis.Redis.from_url("redis://localhost:6380/14")
    try:
        await client.ping()
    except Exception:
        pytest.skip("本机 Redis（6380）没开")
    yield client
    await client.flushdb()
    await client.aclose()


def _entry(rpm: int | None, conc: int | None) -> ModelEntry:
    return ModelEntry(
        uuid=uuid4(),
        tenant_uuid=UUID(TENANT),
        name=f"m-{uuid4().hex[:6]}",
        display_name="m",
        enabled=True,
        caps=ModelCaps(),
        price=Price(),
        origin="market",
        market_quota=MarketQuota(rpm, conc),
    )


async def test_market_limiter_counts_per_tenant(redis: Any) -> None:
    limiter = MarketLimiter(redis)
    tenant, other = UUID(TENANT), UUID(OTHER_TENANT)
    entry = _entry(rpm=None, conc=1)
    lease = await limiter.acquire(tenant, entry)
    assert lease is not None
    with pytest.raises(GatewayError, match="同时最多 1 个"):
        await limiter.acquire(tenant, entry)
    # 别的企业各算各的
    other_lease = await limiter.acquire(other, entry)
    await limiter.release(lease)
    await limiter.release(other_lease)
    assert await limiter.acquire(tenant, entry) is not None

    per_minute = _entry(rpm=2, conc=None)
    if 60 - int(time.time()) % 60 < 2:  # 别跨分钟
        time.sleep(2)
    assert await limiter.acquire(tenant, per_minute) is None
    assert await limiter.acquire(tenant, per_minute) is None
    with pytest.raises(GatewayError, match="每分钟最多 2 次") as exc:
        await limiter.acquire(tenant, per_minute)
    assert exc.value.retry_after_s
    # 不是市场模型、没有上限：不判
    own = ModelEntry(**{**_entry(1, 1).__dict__, "origin": "own"})
    assert await limiter.acquire(tenant, own) is None
    assert await MarketLimiter(None).acquire(tenant, per_minute) is None


async def test_market_from_own_keeps_the_name_and_the_keys(platform: httpx.AsyncClient) -> None:
    """default 企业自己登记的 qwen → 同名市场模型 + 这个企业「转来」添加：Key 勾选的不用改。"""
    import argparse
    import asyncio

    from atlas_modelgateway.__main__ import market_from_own_command
    from gw_testkit import RouteSpec

    c = platform
    s = await seed(UUID(TENANT), model="qwen-own", routes=[RouteSpec("own.test")])
    args = argparse.Namespace(
        tenant=TENANT,
        model="qwen-own",
        display_name="Qwen（平台）",
        default_adopt=True,
        rpm=30,
        concurrency=3,
    )
    # 命令行自己起事件循环：放到线程里跑，用它自己的库连接（引擎绑定事件循环）
    from atlas_modelgateway.db.session import get_engine

    await get_engine().dispose()
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
    assert await asyncio.to_thread(market_from_own_command, args) == 0
    get_engine.cache_clear()
    get_sessionmaker.cache_clear()
    [m] = (await ops(c, "GET", "/ops/v1/market/models")).json()
    assert (m["name"], m["default_adopt"], m["limit"]) == (
        "qwen-own",
        True,
        {"rpm": 30, "concurrency": 3},
    )
    assert m["upstream"]["endpoints"] == {"anthropic": "https://own.test/anthropic"}
    models = {x["name"]: x for x in await _list(c)}
    assert models["qwen-own"]["source"] == "market"
    assert models["qwen-own"]["market"]["adoption_source"] == "MIGRATED"
    # Key 里还是它、照常生效
    keys = (await c.get("/api/v1/keys", headers=as_user(ADMIN))).json()["data"]
    [k] = [k for k in keys if k["id"] == str(s.key_uuid)]
    assert [(x["name"], x["state"]) for x in k["models"]] == [("qwen-own", "ok")]


# ── 参数写法（平台级，运营维护） ────────────────────────────────────────


async def test_param_styles_are_maintained_by_ops(platform: httpx.AsyncClient) -> None:
    c = platform
    catalog = (await ops(c, "GET", "/ops/v1/param-catalog")).json()
    builtin = {s["code"]: s for s in catalog["styles"]}
    assert builtin["standard"]["builtin"] and builtin["qwen"]["base"] == "standard"
    # 新建：在标准写法的基础上只改 OpenAI 格式的思考
    style = {
        "code": "kimi",
        "name": "Kimi",
        "base": "standard",
        "templates": {"openai": {"thinking": {"off": {"thinking": {"type": "disabled"}}}}},
    }
    r = await ops(c, "POST", "/ops/v1/param-styles", style)
    assert r.status_code == 201, r.text
    # 模板不对：不认识的参数、不认识的取值
    bad = {**style, "code": "bad", "templates": {"openai": {"thinking": {"never": {}}}}}
    r = await ops(c, "POST", "/ops/v1/param-styles", bad)
    assert r.status_code == 400 and "never" in r.json()["message"]
    r = await ops(c, "PUT", "/ops/v1/param-styles/kimi", {**style, "base": "missing"})
    assert r.status_code == 400 and "missing" in r.json()["message"]
    # 市场模型用着它就不能删；内置的不能删
    r = await ops(c, "POST", "/ops/v1/market/models", _model("m-kimi", param_style="kimi"))
    assert r.status_code == 201 and r.json()["upstream"]["param_style"] == "kimi"
    assert (await ops(c, "DELETE", "/ops/v1/param-styles/kimi")).status_code == 409
    assert (await ops(c, "DELETE", "/ops/v1/param-styles/standard")).status_code == 409
    r = await ops(c, "POST", "/ops/v1/market/models", _model("m-x", param_style="nope"))
    assert r.status_code == 400 and "nope" in r.json()["message"]
