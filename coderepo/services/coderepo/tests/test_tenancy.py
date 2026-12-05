"""多租户：实例和账号对应都按租户隔离；运营接口删租户只删这个租户的行。"""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from atlas_opsapi import OperatorStamp, sign
from conftest import OPS_KEY, Env
from fakes import OTHER_TENANT, TENANT, FakeGitLab, seed_company


def ops_request(method: str, path: str, body: object = None) -> dict[str, Any]:
    raw = b"" if body is None else json.dumps(body).encode()
    stamp = OperatorStamp(operator_name="值班", idempotency_key=uuid4())
    headers = sign(OPS_KEY.encode(), method, path, raw, stamp=stamp)
    if body is not None:
        headers["Content-Type"] = "application/json"
    return {"content": raw, "headers": headers}


async def _other_tenant_instance(env: Env) -> tuple[Any, str]:
    gl = FakeGitLab(host="git.other.test")
    seed_company(gl)
    env.hosts.add(gl.host, gl.app())
    boss = env.uc.add(
        "别家管理员", "boss", email="boss@other.com", all_level="OWNER", tenant=OTHER_TENANT
    )
    r = await env.http.post(
        "/v1/instances",
        json={
            "kind": "gitlab",
            "base_url": gl.base_url,
            "secret": "glpat-admin-3f9a",
            "agent_mail_domain": "noreply.other.com",
        },
        headers=env.as_(boss),
    )
    assert r.status_code == 201, r.text
    return boss, r.json()["instance_uuid"]


async def test_instances_stay_in_their_tenant(env: Env) -> None:
    mine = await env.connect_gitlab()
    boss, theirs = await _other_tenant_instance(env)
    listed = (await env.http.get("/v1/instances", headers=env.as_(boss))).json()
    assert [i["instance_uuid"] for i in listed] == [theirs]
    r = await env.http.get(f"/v1/instances/{mine['instance_uuid']}", headers=env.as_(boss))
    assert r.status_code == 404
    # 同一个地址在不同租户里各接一次没问题
    r = await env.http.post(
        "/v1/instances",
        json={
            "kind": "gitlab",
            "base_url": env.gl.base_url,
            "secret": "glpat-admin-3f9a",
            "agent_mail_domain": "noreply.other.com",
        },
        headers=env.as_(boss),
    )
    assert r.status_code == 201, r.text


async def test_tenant_header_must_match_user(env: Env) -> None:
    await env.connect_gitlab()
    h = {**env.as_(env.zhou), "X-Tenant-Id": str(OTHER_TENANT)}
    assert (await env.http.get("/v1/instances", headers=h)).status_code == 401
    assert (
        await env.http.get("/v1/instances", headers={"X-Caller-App": "gateway"})
    ).status_code == 401


async def test_app_access_required_for_admin_api_only(env: Env, ed25519: str) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    await env.link(iid, env.zhou, 101)
    env.uc.people[env.zhou.uid].can_access = False
    env.app.state.coderepo.access.forget(env.zhou.uid, TENANT)
    r = await env.http.get("/v1/instances", headers=env.as_(env.zhou))
    assert r.status_code == 403 and r.json()["code"] == "APP_FORBIDDEN"
    # 内部接口不要求他开通了代码仓库：Agent 平台照样能替他登记自己的公钥
    r = await env.http.post(
        f"/internal/v1/subjects/{env.zhou.uid}/keys",
        json={"instance_id": iid, "public_key": ed25519},
        headers=env.atlas(env.zhou),
    )
    assert r.status_code == 201, r.text


async def test_ops_delete_tenant_purges_only_its_rows(env: Env) -> None:
    mine = await env.connect_gitlab()
    await env.link(mine["instance_uuid"], env.zhou, 101)
    boss, _ = await _other_tenant_instance(env)

    path = f"/ops/v1/tenants/{OTHER_TENANT}"
    r = await env.http.put(path, **ops_request("PUT", path, {}))
    assert r.status_code == 200, r.text
    r = await env.http.request("DELETE", path, **ops_request("DELETE", path))
    assert r.status_code == 200, r.text
    assert r.json() == {"deleted": {"cr_instance": 1}, "remaining": False}
    env.app.state.coderepo.access.forget(boss.uid, OTHER_TENANT)
    assert (await env.http.get("/v1/instances", headers=env.as_(boss))).json() == []
    # 自己租户的不动
    listed = (await env.http.get("/v1/instances", headers=env.as_(env.admin))).json()
    assert [i["instance_uuid"] for i in listed] == [mine["instance_uuid"]]
    # 没签名的一律拒
    r = await env.http.delete(path)
    assert r.status_code == 401
