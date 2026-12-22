"""实例：接入、设置、换令牌、断开、连接状态（c4-model/coderepo/dynamic/dynamic-onboard.html）。"""

from __future__ import annotations

from atlas_coderepo.db.models import Instance
from atlas_coderepo.db.session import get_sessionmaker
from atlas_tenancy import TenantScope
from conftest import Env
from fakes import TENANT
from sqlalchemy import select


async def test_test_connection_reports_problems_before_connect(env: Env) -> None:
    env.gl.user(2, "dev", "dev@company.com")
    env.gl.token("glpat-dev", 2, scopes=("api",))
    env.gl.token("glpat-nosudo", 1, scopes=("api",))
    h = env.as_(env.admin)

    r = await env.http.post(
        "/v1/instances/test",
        json={"kind": "gitlab", "base_url": env.gl.base_url, "secret": "glpat-admin-3f9a"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    info = r.json()
    assert info["version"] == "GitLab 17.6.0"
    assert info["holder"] == "root" and info["is_admin"]
    assert info["ssh_endpoint"] == "gitlab.test:22"
    assert info["problems"] == []
    assert {c["key"]: c["supported"] for c in info["capabilities"]}["create_user"] is True

    r = await env.http.post(
        "/v1/instances/test",
        json={"kind": "gitlab", "base_url": env.gl.base_url, "secret": "glpat-nosudo"},
        headers=h,
    )
    assert any("sudo" in p for p in r.json()["problems"])

    r = await env.http.post(
        "/v1/instances",
        json={
            "kind": "gitlab",
            "base_url": env.gl.base_url,
            "secret": "glpat-dev",
            "agent_mail_domain": "noreply.company.com",
        },
        headers=h,
    )
    assert r.status_code == 422
    assert r.json()["code"] == "INSTANCE_NOT_USABLE"
    assert any("不是管理员" in p for p in r.json()["details"]["problems"])


async def test_connect_stores_ciphertext_and_registers_owner(env: Env) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    assert inst["level"] == "OWNER"
    assert inst["credential_hint"] == "root ••••3f9a"
    assert inst["ssh_endpoint"] == "gitlab.test:22"
    # 用户中心里登记成「代码仓库实例」的一条数据，接入的人是 Owner
    assert env.uc.registered[iid] == ("公司 GitLab", env.admin.uid)
    async with get_sessionmaker()() as s:
        with TenantScope.enter(TENANT):
            row = await s.scalar(select(Instance))
    assert row is not None
    assert row.credential_kms.startswith("kms:v1:coderepo.instance-credential:")
    assert "glpat" not in row.credential_kms
    # 同一个地址只接一次
    r = await env.http.post(
        "/v1/instances",
        json={
            "kind": "gitlab",
            "base_url": env.gl.base_url + "/",
            "secret": "glpat-admin-3f9a",
            "agent_mail_domain": "x.com",
        },
        headers=env.as_(env.admin),
    )
    assert r.status_code == 409


async def test_connect_needs_all_instances_write(env: Env) -> None:
    r = await env.http.post(
        "/v1/instances/test",
        json={"kind": "gitlab", "base_url": env.gl.base_url, "secret": "x"},
        headers=env.as_(env.zhou),
    )
    assert r.status_code == 403
    assert r.json()["details"]["scope"] == "all"


async def test_gitlab_com_and_bad_urls_rejected(env: Env) -> None:
    h = env.as_(env.admin)
    r = await env.http.post(
        "/v1/instances/test",
        json={"kind": "gitlab", "base_url": "https://gitlab.com", "secret": "x"},
        headers=h,
    )
    assert r.json()["code"] == "GITLAB_COM_UNSUPPORTED"
    r = await env.http.post(
        "/v1/instances/test",
        json={"kind": "github", "base_url": "https://github.com", "secret": "x"},
        headers=h,
    )
    assert r.json()["code"] == "BAD_GITHUB_URL"


async def test_everyone_sees_instances_but_only_owner_changes_settings(env: Env) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    listed = (await env.http.get("/v1/instances", headers=env.as_(env.zhou))).json()
    assert [i["name"] for i in listed] == ["公司 GitLab"]
    assert listed[0]["level"] == "NONE"
    assert listed[0]["credential_hint"] is None, "没有实例权限的人看不到凭据信息"

    r = await env.http.patch(
        f"/v1/instances/{iid}", json={"name": "GitLab"}, headers=env.as_(env.zhou)
    )
    assert r.status_code == 403

    r = await env.http.patch(
        f"/v1/instances/{iid}",
        json={"name": "GitLab（总部）", "agent_prefix": "bot-"},
        headers=env.as_(env.admin),
    )
    assert r.status_code == 200, r.text
    assert r.json()["agent_prefix"] == "bot-"
    assert env.uc.registered[iid][0] == "GitLab（总部）"


async def test_unauthorized_token_marks_instance_and_blocks_writes(env: Env) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    env.gl.tokens.clear()  # 令牌在 GitLab 上被吊销了

    r = await env.http.get(f"/v1/instances/{iid}/projects", headers=env.as_(env.admin))
    assert r.status_code == 503
    assert r.json()["code"] == "INSTANCE_UNAUTHORIZED"
    got = (await env.http.get(f"/v1/instances/{iid}", headers=env.as_(env.admin))).json()
    assert got["health"] == "unauthorized"
    assert got["health_text"] == "令牌失效"

    # 写操作直接拒，不去试
    r = await env.http.post(
        f"/v1/instances/{iid}/members/{env.chen.uid}/account", json={}, headers=env.as_(env.admin)
    )
    assert r.status_code == 409
    assert r.json()["code"] == "INSTANCE_NOT_WRITABLE"

    # 换了令牌就恢复
    env.gl.token("glpat-new-0001", 1)
    r = await env.http.put(
        f"/v1/instances/{iid}/credential",
        json={"secret": "glpat-new-0001"},
        headers=env.as_(env.admin),
    )
    assert r.status_code == 200, r.text
    got = (await env.http.get(f"/v1/instances/{iid}", headers=env.as_(env.admin))).json()
    assert got["health"] == "ok"
    assert got["credential_hint"] == "root ••••0001"


async def test_unreachable_then_recovers_on_next_success(env: Env) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    env.hosts.down.add(env.gl.host)
    r = await env.http.get(f"/v1/instances/{iid}/projects", headers=env.as_(env.admin))
    assert r.json()["code"] == "INSTANCE_UNREACHABLE"
    got = (await env.http.get(f"/v1/instances/{iid}", headers=env.as_(env.admin))).json()
    assert got["health"] == "unreachable"
    env.hosts.down.clear()
    r = await env.http.get(f"/v1/instances/{iid}/projects", headers=env.as_(env.admin))
    assert r.status_code == 200
    got = (await env.http.get(f"/v1/instances/{iid}", headers=env.as_(env.admin))).json()
    assert got["health"] == "ok"


async def test_disconnect_drops_accounts_and_uc_object(env: Env) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    await env.link(iid, env.zhou, 101)
    r = await env.http.delete(f"/v1/instances/{iid}", headers=env.as_(env.admin))
    assert r.status_code == 204
    assert iid in env.uc.dropped
    assert (await env.http.get("/v1/instances", headers=env.as_(env.admin))).json() == []
    # 实例上的账号一样不动
    assert env.gl.users[101]["state"] == "active"
    # 重新接入后对应关系要重新确认
    inst = await env.connect_gitlab()
    rows = (
        await env.http.get(
            f"/v1/instances/{inst['instance_uuid']}/members", headers=env.as_(env.admin)
        )
    ).json()["items"]
    assert rows and all(r["account"] is None for r in rows)
