"""内部接口：Agent 平台为数字员工建账号、登记和删除公钥（c4-model/coderepo/dynamic/
dynamic-agent-account.html）。"""

from __future__ import annotations

from conftest import Env, new_keypair


async def test_only_atlas_can_call_internal(env: Env) -> None:
    await env.connect_gitlab()
    r = await env.http.get("/internal/v1/instances", headers=env.as_(env.zhou))
    assert r.status_code == 403 and r.json()["code"] == "INTERNAL_ONLY"
    r = await env.http.get("/internal/v1/instances", headers=env.atlas(env.zhou))
    assert r.status_code == 200
    [inst] = r.json()
    assert inst["can_create"] and inst["can_manage_keys"] and inst["healthy"]
    assert inst["ssh_endpoint"] == "gitlab.test:22"


async def test_owner_creates_agent_account_and_registers_key(env: Env, ed25519: str) -> None:
    """周景行给他的数字员工「代码审查助手」建 GitLab 账号，再把 Atlas 生成的公钥登记上去。"""
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    h = env.atlas(env.zhou)  # 操作人是所有者；他自己没有任何实例权限

    r = await env.http.post(
        f"/internal/v1/subjects/{env.bot.uid}/accounts",
        json={"instance_id": iid, "username": "atlas-code-review"},
        headers=h,
    )
    assert r.status_code == 201, r.text
    acc = r.json()
    assert acc["username"] == "atlas-code-review" and acc["external"] is True
    created = next(u for u in env.gl.users.values() if u["username"] == "atlas-code-review")
    assert created["external"] is True
    assert created["email"] == "atlas-code-review@noreply.company.com"
    assert created["name"] == "代码审查助手（智能体）"

    r = await env.http.post(
        f"/internal/v1/subjects/{env.bot.uid}/keys",
        json={"instance_id": iid, "public_key": ed25519, "title": "Atlas · 代码审查助手"},
        headers=h,
    )
    assert r.status_code == 201, r.text
    key = r.json()
    assert key["title"] == "Atlas · 代码审查助手"
    assert env.gl.keys[int(key["remote_key_id"])]["user_id"] == created["id"]

    # 重试是幂等的：同指纹直接返回已有的那把
    r = await env.http.post(
        f"/internal/v1/subjects/{env.bot.uid}/keys",
        json={"instance_id": iid, "public_key": ed25519, "title": "Atlas · 代码审查助手"},
        headers=h,
    )
    assert r.json()["remote_key_id"] == key["remote_key_id"]
    assert len([k for k in env.gl.keys.values() if k["user_id"] == created["id"]]) == 1

    # 成员页上看得到这把，标「来自 Atlas」
    detail = (
        await env.http.get(f"/v1/instances/{iid}/members/{env.bot.uid}", headers=env.as_(env.admin))
    ).json()
    assert detail["keys"][0]["from_atlas"] is True
    assert detail["subject"]["owner_name"] == "周景行"

    # Agent 平台删凭据时带着公钥 id 来删；实例上已经没了也算成功
    for _ in range(2):
        r = await env.http.delete(
            f"/internal/v1/subjects/{env.bot.uid}/keys/{key['remote_key_id']}",
            params={"instance_id": iid},
            headers=h,
        )
        assert r.status_code == 204
    assert int(key["remote_key_id"]) not in env.gl.keys

    # 账号列表：Agent 平台每次现问
    r = await env.http.get(f"/internal/v1/subjects/{env.bot.uid}/accounts", headers=h)
    assert [(a["username"], a["state"], a["external"]) for a in r.json()] == [
        ("atlas-code-review", "linked", True)
    ]


async def test_default_agent_username_uses_prefix(env: Env) -> None:
    inst = await env.connect_gitlab()
    r = await env.http.post(
        f"/internal/v1/subjects/{env.bot.uid}/accounts",
        json={"instance_id": inst["instance_uuid"]},
        headers=env.atlas(env.zhou),
    )
    assert r.status_code == 201, r.text
    assert r.json()["username"] == "atlas-d-review"


async def test_non_owner_and_self_cannot_create(env: Env) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    # 不是这个数字员工的所有者：Agent 平台写错了 X-Uid 也替不了别人的数字员工建账号
    r = await env.http.post(
        f"/internal/v1/subjects/{env.bot.uid}/accounts",
        json={"instance_id": iid},
        headers=env.atlas(env.sun),
    )
    assert r.status_code == 403 and r.json()["code"] == "SUBJECT_FORBIDDEN"
    # 人给自己建账号：要找代码仓库管理员
    r = await env.http.post(
        f"/internal/v1/subjects/{env.chen.uid}/accounts",
        json={"instance_id": iid},
        headers=env.atlas(env.chen),
    )
    assert r.status_code == 403 and r.json()["code"] == "SELF_CREATE_FORBIDDEN"
    # 实例管理员可以
    r = await env.http.post(
        f"/internal/v1/subjects/{env.chen.uid}/accounts",
        json={"instance_id": iid},
        headers=env.atlas(env.admin),
    )
    assert r.status_code == 201, r.text


async def test_self_registers_own_key(env: Env, ed25519: str) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    await env.link(iid, env.zhou, 101)
    r = await env.http.post(
        f"/internal/v1/subjects/{env.zhou.uid}/keys",
        json={"instance_id": iid, "public_key": ed25519, "title": "Atlas · 周景行"},
        headers=env.atlas(env.zhou),
    )
    assert r.status_code == 201, r.text
    # 别人不能替他登记
    other, _ = new_keypair()
    r = await env.http.post(
        f"/internal/v1/subjects/{env.zhou.uid}/keys",
        json={"instance_id": iid, "public_key": other},
        headers=env.atlas(env.sun),
    )
    assert r.status_code == 403
    # 他自己的账号列表
    r = await env.http.get(
        f"/internal/v1/subjects/{env.zhou.uid}/accounts", headers=env.atlas(env.zhou)
    )
    assert [a["username"] for a in r.json()] == ["zhou.jx"]
    r = await env.http.get(
        f"/internal/v1/subjects/{env.zhou.uid}/accounts", headers=env.atlas(env.sun)
    )
    assert r.status_code == 403


async def test_key_rules(env: Env, ed25519: str) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    await env.link(iid, env.zhou, 101)
    await env.link(iid, env.sun, 107)
    h = env.as_(env.admin)
    _, private = new_keypair()
    r = await env.http.post(
        f"/v1/instances/{iid}/members/{env.zhou.uid}/keys", json={"public_key": private}, headers=h
    )
    assert r.status_code == 422 and r.json()["code"] == "PRIVATE_KEY_REJECTED"
    r = await env.http.post(
        f"/v1/instances/{iid}/members/{env.zhou.uid}/keys",
        json={"public_key": "ssh-ed25519 AAAA-not-base64"},
        headers=h,
    )
    assert r.status_code == 422 and r.json()["code"] == "INVALID_PUBLIC_KEY"
    # 一把公钥只能挂在一个账号上：已在别人那里时报出是谁
    r = await env.http.post(
        f"/v1/instances/{iid}/members/{env.zhou.uid}/keys", json={"public_key": ed25519}, headers=h
    )
    assert r.status_code == 201
    r = await env.http.post(
        f"/v1/instances/{iid}/members/{env.sun.uid}/keys", json={"public_key": ed25519}, headers=h
    )
    assert r.status_code == 409 and r.json()["details"]["holder"] == "zhou.jx"
    # 没账号的人不能登记
    r = await env.http.post(
        f"/v1/instances/{iid}/members/{env.chen.uid}/keys", json={"public_key": ed25519}, headers=h
    )
    assert r.status_code == 409 and r.json()["code"] == "NO_ACCOUNT"
