"""项目权限：列项目、成员和来源、谁能管、加人时没账号当场建（c4-model/coderepo/dynamic/
dynamic-members.html、dynamic-grant.html）。"""

from __future__ import annotations

from conftest import Env


async def _setup(env: Env) -> str:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    await env.link(iid, env.zhou, 101)
    await env.link(iid, env.zhao, 104)
    await env.link(iid, env.sun, 107)
    await env.link(iid, env.wang, 103)
    return iid


async def test_admin_sees_members_with_sources_and_unmatched(env: Env) -> None:
    iid = await _setup(env)
    r = await env.http.get(f"/v1/instances/{iid}/projects/1027/members", headers=env.as_(env.admin))
    assert r.status_code == 200, r.text
    page = r.json()
    assert page["project"]["path"] == "platform/atlas"
    assert page["project"]["ancestors"] == [{"path": "platform", "max_role": None}]
    assert page["project"]["shares"] == [{"path": "frontend", "max_role": "reporter"}]
    assert page["can_manage"] is True and page["max_role"] == "owner"
    rows = {m["username"]: m for m in page["members"]}
    # 周景行：继承自 platform 的维护者
    assert rows["zhou.jx"]["role"] == "maintainer"
    assert (rows["zhou.jx"]["source"], rows["zhou.jx"]["source_path"]) == ("inherited", "platform")
    assert rows["zhou.jx"]["subject"]["name"] == "周景行"
    # 赵强：直接授权的开发者
    assert (rows["zhaoq"]["source"], rows["zhaoq"]["direct_role"]) == ("direct", "developer")
    # 孙磊：frontend 的开发者，共享过来封顶报告者
    assert rows["sunlei"]["role"] == "reporter"
    assert (rows["sunlei"]["source"], rows["sunlei"]["source_path"]) == ("shared", "frontend")
    # 王芳：继承来的，带到期
    assert rows["wangfang"]["expires_on"] == "2026-12-31"
    # 对不上平台成员的账号单列：李工没关联、old-contractor 是外包
    assert {m["username"] for m in page["unmatched"]} == {"ligong", "old-contractor"}
    assert [r["key"] for r in page["roles"] if r["grantable"]] == [
        "guest",
        "reporter",
        "developer",
        "maintainer",
        "owner",
    ]


async def test_maintainer_lists_only_projects_he_manages(env: Env) -> None:
    iid = await _setup(env)
    r = await env.http.get(f"/v1/instances/{iid}/projects", headers=env.as_(env.zhou))
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["filtered"] is True
    # 周景行在 platform 上是维护者：两个项目都继承到了
    assert [p["path"] for p in out["items"]] == ["platform/atlas", "platform/infra-charts"]
    # 孙磊只是开发者：一个都管不了
    out = (await env.http.get(f"/v1/instances/{iid}/projects", headers=env.as_(env.sun))).json()
    assert out["items"] == []
    # 没关联账号的人：提示找管理员
    out = (await env.http.get(f"/v1/instances/{iid}/projects", headers=env.as_(env.chen))).json()
    assert out["items"] == [] and "没有关联的账号" in out["notice"]
    # 管理员看到全部，也能看群组
    out = (
        await env.http.get(
            f"/v1/instances/{iid}/projects", params={"kind": "group"}, headers=env.as_(env.admin)
        )
    ).json()
    assert [p["path"] for p in out["items"]] == ["frontend", "platform"]


async def test_maintainer_adds_person_without_account(env: Env) -> None:
    """周景行没有实例权限，但在 platform 上是维护者：
    把还没有 GitLab 账号的陈晨加成开发者、90 天到期。"""
    iid = await _setup(env)
    r = await env.http.post(
        f"/v1/instances/{iid}/projects/1027/members",
        json={"subjects": [env.chen.uid], "role": "developer", "expires_on": "2099-03-02"},
        headers=env.as_(env.zhou),
    )
    assert r.status_code == 200, r.text
    assert r.json() == [
        {"subject_uid": env.chen.uid, "username": "chen.c", "created_account": True}
    ]
    created = next(u for u in env.gl.users.values() if u["username"] == "chen.c")
    assert created["email"] == "chen.c@company.com" and created["external"] is False
    assert env.gl.members[("projects", 1027)][created["id"]] == {
        "access_level": 30,
        "expires_at": "2099-03-02",
    }
    # 对应关系记下来了：成员页能翻译成平台成员
    page = (
        await env.http.get(f"/v1/instances/{iid}/projects/1027/members", headers=env.as_(env.zhou))
    ).json()
    assert {m["subject"]["name"] for m in page["members"]} >= {"陈晨"}
    assert page["my_role"] == "maintainer" and page["max_role"] == "maintainer"


async def test_maintainer_cannot_grant_above_himself_or_touch_owner(env: Env) -> None:
    iid = await _setup(env)
    h = env.as_(env.zhou)
    r = await env.http.post(
        f"/v1/instances/{iid}/projects/1027/members",
        json={"subjects": [env.chen.uid], "role": "owner"},
        headers=h,
    )
    assert r.status_code == 403 and r.json()["code"] == "ROLE_TOO_HIGH"
    # 继承来的不能在这里改
    r = await env.http.patch(
        f"/v1/instances/{iid}/projects/1027/members/103", json={"role": "developer"}, headers=h
    )
    assert r.status_code == 409 and r.json()["code"] == "NOT_DIRECT_MEMBER"
    # 直接授权的能改、能移除
    r = await env.http.patch(
        f"/v1/instances/{iid}/projects/1027/members/104", json={"role": "reporter"}, headers=h
    )
    assert r.status_code == 204, r.text
    assert env.gl.members[("projects", 1027)][104]["access_level"] == 20
    r = await env.http.delete(f"/v1/instances/{iid}/projects/1027/members/201", headers=h)
    assert r.status_code == 204
    assert 201 not in env.gl.members[("projects", 1027)]
    # 比自己高的不能动（李工在 platform 群组上是所有者）
    r = await env.http.patch(
        f"/v1/instances/{iid}/groups/10/members/102", json={"role": "developer"}, headers=h
    )
    assert r.status_code == 403 and r.json()["code"] == "TARGET_ROLE_TOO_HIGH"


async def test_developer_can_view_but_not_manage(env: Env) -> None:
    iid = await _setup(env)
    page = (
        await env.http.get(f"/v1/instances/{iid}/projects/1027/members", headers=env.as_(env.zhao))
    ).json()
    assert page["can_manage"] is False and page["my_role"] == "developer"
    r = await env.http.post(
        f"/v1/instances/{iid}/projects/1027/members",
        json={"subjects": [env.chen.uid], "role": "guest"},
        headers=env.as_(env.zhao),
    )
    assert r.status_code == 403 and r.json()["code"] == "PROJECT_MANAGE_FORBIDDEN"
    # 不是项目成员、也没有实例权限：看不到
    r = await env.http.get(f"/v1/instances/{iid}/projects/1027/members", headers=env.as_(env.chen))
    assert r.status_code == 403


async def test_add_member_existing_account_and_expiry_rules(env: Env) -> None:
    iid = await _setup(env)
    r = await env.http.post(
        f"/v1/instances/{iid}/projects/1028/members",
        json={"subjects": [env.sun.uid], "role": "reporter", "expires_on": "2001-01-01"},
        headers=env.as_(env.admin),
    )
    assert r.status_code == 422 and r.json()["code"] == "EXPIRY_IN_PAST"
    r = await env.http.post(
        f"/v1/instances/{iid}/projects/1028/members",
        json={"subjects": [env.sun.uid], "role": "reporter"},
        headers=env.as_(env.admin),
    )
    assert r.json() == [
        {"subject_uid": env.sun.uid, "username": "sunlei", "created_account": False}
    ]
    assert env.gl.members[("projects", 1028)][107]["access_level"] == 20
    # 已经是直接成员：再加一次就是改角色
    r = await env.http.post(
        f"/v1/instances/{iid}/projects/1028/members",
        json={"subjects": [env.sun.uid], "role": "developer"},
        headers=env.as_(env.admin),
    )
    assert r.status_code == 200
    assert env.gl.members[("projects", 1028)][107]["access_level"] == 30


async def test_departed_member_cannot_be_added(env: Env) -> None:
    # 成员目录按租户缓存 5 分钟：在目录第一次加载之前停用
    env.uc.people[env.chen.uid].status = "disabled"
    iid = await _setup(env)
    r = await env.http.post(
        f"/v1/instances/{iid}/projects/1027/members",
        json={"subjects": [env.chen.uid], "role": "developer"},
        headers=env.as_(env.admin),
    )
    assert r.status_code == 422 and r.json()["code"] == "SUBJECT_INACTIVE"
