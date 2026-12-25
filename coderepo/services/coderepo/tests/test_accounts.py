from __future__ import annotations

from conftest import Env


async def test_email_candidates_confirm_and_reject(env: Env) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    h = env.as_(env.admin)
    r = await env.http.get(f"/v1/instances/{iid}/candidates", headers=h)
    assert r.status_code == 200, r.text
    pairs = {(c["remote"]["username"], c["subject"]["name"]) for c in r.json()}
    assert pairs == {
        ("zhou.jx", "周景行"),
        ("ligong", "李工"),
        ("wangfang", "王芳"),
        ("zhaoq", "赵强"),
        ("sunlei", "孙磊"),
    }
    r = await env.http.post(
        f"/v1/instances/{iid}/candidates/confirm",
        json={
            "pairs": [
                {"remote_user_id": "101", "subject_uid": env.zhou.uid},
                {"remote_user_id": "104", "subject_uid": env.zhao.uid},
            ]
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert {a["username"] for a in r.json()} == {"zhou.jx", "zhaoq"}
    r = await env.http.post(
        f"/v1/instances/{iid}/candidates/reject",
        json={"remote_user_id": "103", "subject_uid": env.wang.uid},
        headers=h,
    )
    assert r.status_code == 204
    left = {
        c["remote"]["username"]
        for c in (await env.http.get(f"/v1/instances/{iid}/candidates", headers=h)).json()
    }
    assert left == {"ligong", "sunlei"}
    await env.link(iid, env.wang, 103)
    rows = {
        r["subject"]["name"]: r["account"]
        for r in (await env.http.get(f"/v1/instances/{iid}/members", headers=h)).json()["items"]
    }
    assert rows["王芳"]["username"] == "wangfang" and rows["王芳"]["state"] == "linked"
    assert rows["陈晨"] is None


async def test_unmatched_accounts_and_link_from_there(env: Env) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    h = env.as_(env.admin)
    await env.link(iid, env.zhou, 101)
    names = {
        u["username"]
        for u in (await env.http.get(f"/v1/instances/{iid}/unmatched", headers=h)).json()["items"]
    }
    assert "zhou.jx" not in names
    assert {"root", "old-contractor", "ci-legacy", "liuyang"} <= names
    r = await env.http.post(
        f"/v1/instances/{iid}/unmatched/104/link", json={"subject_uid": env.zhao.uid}, headers=h
    )
    assert r.status_code == 200, r.text
    r = await env.http.post(
        f"/v1/instances/{iid}/unmatched/104/link", json={"subject_uid": env.sun.uid}, headers=h
    )
    assert r.status_code == 409 and r.json()["code"] == "REMOTE_ACCOUNT_TAKEN"
    r = await env.http.post(
        f"/v1/instances/{iid}/unmatched/107/link", json={"subject_uid": env.zhao.uid}, headers=h
    )
    assert r.status_code == 409 and r.json()["code"] == "ACCOUNT_EXISTS"
    r = await env.http.post(f"/v1/instances/{iid}/unmatched/201/block", headers=h)
    assert r.status_code == 204
    assert env.gl.users[201]["state"] == "blocked"


async def test_create_account_naming_and_conflicts(env: Env) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    h = env.as_(env.admin)
    env.gl.user(300, "chen.c", "someone-else@company.com")
    r = await env.http.post(
        f"/v1/instances/{iid}/members/{env.chen.uid}/account", json={}, headers=h
    )
    assert r.status_code == 201, r.text
    assert r.json()["username"] == "chen.c2", "自动生成的用户名被占用时加数字后缀"
    assert r.json()["created_by_platform"] is True
    r = await env.http.post(
        f"/v1/instances/{iid}/members/{env.chen.uid}/account", json={}, headers=h
    )
    assert r.status_code == 409 and r.json()["code"] == "ACCOUNT_EXISTS"
    r = await env.http.post(
        f"/v1/instances/{iid}/members/{env.zhou.uid}/account", json={}, headers=h
    )
    assert r.status_code == 409 and r.json()["code"] == "EMAIL_TAKEN"
    env.uc.add("新人", "newbie", email="newbie@company.com", uid="u-new")
    env.app.state.coderepo.directory.forget()
    r = await env.http.post(
        f"/v1/instances/{iid}/members/u-new/account", json={"username": "root"}, headers=h
    )
    assert r.status_code == 409 and r.json()["code"] == "USERNAME_TAKEN"


async def test_member_detail_shows_remote_and_keys(env: Env, ed25519: str) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    h = env.as_(env.admin)
    await env.link(iid, env.zhou, 101)
    r = await env.http.post(
        f"/v1/instances/{iid}/members/{env.zhou.uid}/keys",
        json={"public_key": ed25519 + " zhou@MacBook-Pro"},
        headers=h,
    )
    assert r.status_code == 201, r.text
    assert r.json()["title"] == "zhou@MacBook-Pro"
    detail = (await env.http.get(f"/v1/instances/{iid}/members/{env.zhou.uid}", headers=h)).json()
    assert detail["account"]["username"] == "zhou.jx"
    assert detail["remote"]["email"] == "zhou.jx@company.com"
    assert [k["title"] for k in detail["keys"]] == ["zhou@MacBook-Pro"]
    assert detail["keys"][0]["type"] == "ED25519"
    assert detail["keys"][0]["fingerprint"].startswith("SHA256:")
    detail = (await env.http.get(f"/v1/instances/{iid}/members/{env.chen.uid}", headers=h)).json()
    assert detail["account"] is None and detail["keys"] is None


async def test_unlink_keeps_remote_account_block_writes_to_instance(env: Env) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    h = env.as_(env.admin)
    await env.link(iid, env.sun, 107)
    r = await env.http.delete(f"/v1/instances/{iid}/members/{env.sun.uid}/account", headers=h)
    assert r.status_code == 204
    assert env.gl.users[107]["state"] == "active", "解除只删本系统的对应"
    await env.link(iid, env.sun, 107)
    r = await env.http.post(f"/v1/instances/{iid}/members/{env.sun.uid}/account/block", headers=h)
    assert r.status_code == 204
    assert env.gl.users[107]["state"] == "blocked"


async def test_offboard_blocks_on_instances_with_write(env: Env) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    await env.link(iid, env.zhao, 104)
    viewer = env.uc.add("审计员", "auditor", email="a@company.com", instances={iid: "READ"})
    r = await env.http.post(f"/v1/members/{env.zhao.uid}/offboard", headers=env.as_(viewer))
    assert r.json() == [
        {
            "instance_uuid": iid,
            "instance_name": "公司 GitLab",
            "username": "zhaoq",
            "outcome": "skipped",
            "reason": "没有这个实例的读写权限",
        }
    ]
    assert env.gl.users[104]["state"] == "active"
    r = await env.http.post(f"/v1/members/{env.zhao.uid}/offboard", headers=env.as_(env.admin))
    assert [x["outcome"] for x in r.json()] == ["done"]
    assert env.gl.users[104]["state"] == "blocked"


async def test_members_page_needs_read(env: Env) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    r = await env.http.get(f"/v1/instances/{iid}/members", headers=env.as_(env.zhou))
    assert r.status_code == 403
    r = await env.http.get(f"/v1/instances/{iid}/candidates", headers=env.as_(env.zhou))
    assert r.status_code == 403


async def test_departed_linked_member_still_listed(env: Env) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    await env.link(iid, env.sun, 107)
    env.uc.people[env.sun.uid].status = "disabled"
    env.app.state.coderepo.directory.forget()
    rows = {
        r["subject"]["name"]: r
        for r in (
            await env.http.get(f"/v1/instances/{iid}/members", headers=env.as_(env.admin))
        ).json()["items"]
    }
    assert rows["孙磊"]["subject"]["active"] is False
    assert rows["孙磊"]["account"]["username"] == "sunlei"


async def test_members_are_paged_and_departed_people_come_in_one_call(env: Env) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    h = env.as_(env.admin)
    url = f"/v1/instances/{iid}/members"
    await env.link(iid, env.sun, 107)
    await env.link(iid, env.wang, 103)
    for p in (env.sun, env.wang):
        env.uc.people[p.uid].status = "disabled"
    env.app.state.coderepo.directory.forget()
    env.uc.calls.clear()
    whole = (await env.http.get(url, params={"size": 100}, headers=h)).json()
    assert whole["total"] == len(whole["items"])
    gone = {r["subject"]["name"] for r in whole["items"] if not r["subject"]["active"]}
    assert gone == {"孙磊", "王芳"}
    assert [c for c in env.uc.calls if c[1].startswith("/open/v1/users/")].count(
        ("POST", "/open/v1/users/batch")
    ) == 1
    assert not [c for c in env.uc.calls if c == ("GET", f"/open/v1/users/{env.sun.uid}")]
    paged: list[str] = []
    for page in range(1, whole["total"] + 1):
        r = (await env.http.get(url, params={"page": page, "size": 2}, headers=h)).json()
        assert r["total"] == whole["total"] and len(r["items"]) <= 2
        paged += [x["subject"]["uid"] for x in r["items"]]
    assert paged == [x["subject"]["uid"] for x in whole["items"]]
    gap = (await env.http.get(url, params={"without_account": True, "size": 100}, headers=h)).json()
    assert gap["total"] == whole["without_account"] == whole["total"] - 2
    assert all(r["account"] is None for r in gap["items"])
    found = (await env.http.get(url, params={"q": "孙磊"}, headers=h)).json()
    assert found["total"] == 1 and found["without_account"] == whole["without_account"]


async def test_confirm_batch_is_all_or_nothing(env: Env) -> None:
    inst = await env.connect_gitlab()
    iid = inst["instance_uuid"]
    h = env.as_(env.admin)
    url = f"/v1/instances/{iid}/candidates/confirm"
    good = {"remote_user_id": "101", "subject_uid": env.zhou.uid}
    for bad, code in (
        ({"remote_user_id": "104", "subject_uid": env.zhou.uid}, "ACCOUNT_EXISTS"),
        ({"remote_user_id": "101", "subject_uid": env.zhao.uid}, "REMOTE_ACCOUNT_TAKEN"),
        ({"remote_user_id": "99999", "subject_uid": env.zhao.uid}, "REMOTE_USER_NOT_FOUND"),
        ({"remote_user_id": "104", "subject_uid": "u-nobody"}, "SUBJECT_NOT_FOUND"),
    ):
        r = await env.http.post(url, json={"pairs": [good, bad]}, headers=h)
        assert r.status_code >= 400 and r.json()["code"] == code, r.text
        rows = (await env.http.get(f"/v1/instances/{iid}/members", headers=h)).json()["items"]
        assert all(x["account"] is None for x in rows)
    await env.http.post(f"/v1/instances/{iid}/candidates/reject", json=good, headers=h)
    r = await env.http.post(url, json={"pairs": [good]}, headers=h)
    assert r.status_code == 200 and r.json()[0]["username"] == "zhou.jx", r.text
