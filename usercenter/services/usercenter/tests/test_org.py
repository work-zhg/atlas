from __future__ import annotations

from uc_testkit import Client, admin_client, make_dept, make_user, root_id


async def _manager(c: Client, uid: str) -> str | None:
    m = (await c.get(f"/api/v1/users/{uid}")).json()["manager"]
    return m["name"] if m else None


async def test_tree_rules() -> None:
    c = await admin_client()
    root = await root_id(c)
    rd = await make_dept(c, root, "研发中心")
    r = await c.post("/api/v1/depts", {"parent_id": root, "name": "研发中心"})
    assert r.json()["code"] == "DEPT_NAME_EXISTS"
    r = await c.post("/api/v1/depts", {"parent_id": root, "name": "a/b"})
    assert r.json()["code"] == "VALIDATION_FAILED"
    trade = await make_dept(c, rd, "交易中台")
    r = await c.post(f"/api/v1/depts/{rd}/move", {"parent_id": trade})
    assert r.json()["code"] == "MOVE_INTO_SUBTREE"
    r = await c.delete(f"/api/v1/depts/{root}")
    assert r.json()["code"] == "ROOT_IMMUTABLE"
    r = await c.delete(f"/api/v1/depts/{rd}")
    assert r.json()["code"] == "DEPT_NOT_EMPTY"
    assert (await c.delete(f"/api/v1/depts/{trade}")).status_code == 200
    await c.close()


async def test_depth_limit() -> None:
    c = await admin_client()
    parent = await root_id(c)
    for i in range(9):
        parent = await make_dept(c, parent, f"L{i + 2}")
    r = await c.post("/api/v1/depts", {"parent_id": parent, "name": "L11"})
    assert r.json()["code"] == "DEPTH_EXCEEDED"
    await c.close()


async def test_leader_constraints_and_manager_chain() -> None:
    c = await admin_client()
    root = await root_id(c)
    rd = await make_dept(c, root, "研发中心")
    trade = await make_dept(c, rd, "交易中台")
    product = await make_dept(c, root, "产品部")
    ceo, _ = await make_user(c, "lin.yuan", root, "林远")
    li, _ = await make_user(c, "li.gong", trade, "李工")
    he, _ = await make_user(c, "he.chao", trade, "何超")
    zhang, _ = await make_user(c, "zhang.ming", product, "张明")

    r = await c.patch(f"/api/v1/depts/{trade}", {"leader_id": zhang})
    assert r.json()["code"] == "LEADER_NOT_IN_DEPT"
    assert (await c.patch(f"/api/v1/depts/{root}", {"leader_id": ceo})).status_code == 200
    assert (await c.patch(f"/api/v1/depts/{rd}", {"leader_id": li})).status_code == 200
    assert (await c.patch(f"/api/v1/depts/{trade}", {"leader_id": li})).status_code == 200

    assert await _manager(c, he) == "李工"
    assert await _manager(c, li) == "林远"
    assert await _manager(c, ceo) is None

    assert (await c.patch(f"/api/v1/depts/{trade}", {"leader_id": he})).status_code == 200
    assert await _manager(c, he) == "李工"

    r = await c.patch(f"/api/v1/users/{li}", {"dept_id": product})
    assert r.json()["leaders_cleared"] == ["研发中心"]
    assert await _manager(c, he) == "林远"

    assert (await c.patch(f"/api/v1/depts/{product}", {"leader_id": zhang})).status_code == 200
    assert await _manager(c, li) == "张明"
    await c.post(f"/api/v1/users/{zhang}/disable", {})
    assert await _manager(c, li) == "林远"
    assert (await c.patch(f"/api/v1/depts/{product}", {"leader_id": None})).status_code == 200
    r = await c.patch(f"/api/v1/depts/{product}", {"leader_id": zhang})
    assert r.json()["code"] == "LEADER_DISABLED"
    await c.close()


async def test_move_dept_clears_ancestor_leader_and_dry_run() -> None:
    c = await admin_client()
    root = await root_id(c)
    rd = await make_dept(c, root, "研发中心")
    infra = await make_dept(c, rd, "技术中心")
    chen, _ = await make_user(c, "chen.yun", infra, "陈运")
    await c.patch(f"/api/v1/depts/{rd}", {"leader_id": chen})
    r = await c.post(f"/api/v1/depts/{infra}/move", {"parent_id": root}, params={"dry_run": "true"})
    assert r.json()["leaders_to_clear"] == ["研发中心"]
    assert (await c.get(f"/api/v1/depts/{rd}")).json()["leader"]["name"] == "陈运"
    r = await c.post(f"/api/v1/depts/{infra}/move", {"parent_id": root})
    assert r.json()["path_after"] == "星海科技 / 技术中心"
    assert (await c.get(f"/api/v1/depts/{rd}")).json()["leader"] is None
    assert (await c.get(f"/api/v1/depts/{infra}")).json()["depth"] == 2
    await c.close()


async def test_members_and_move_in() -> None:
    c = await admin_client()
    root = await root_id(c)
    rd = await make_dept(c, root, "研发中心")
    qa = await make_dept(c, rd, "质量部")
    wang, _ = await make_user(c, "wang.ce", root)
    assert (
        await c.post(f"/api/v1/depts/{qa}/members/move-in", {"user_ids": [wang]})
    ).status_code == 200
    m = (await c.get(f"/api/v1/depts/{rd}/members", params={"include_sub": "true"})).json()
    assert [u["account"] for u in m["items"]] == ["wang.ce"]
    m = (await c.get(f"/api/v1/depts/{rd}/members", params={"include_sub": "false"})).json()
    assert m["total"] == 0
    tree = {d["name"]: d for d in (await c.get("/api/v1/depts/tree")).json()}
    assert tree["研发中心"]["total_count"] == 1 and tree["研发中心"]["direct_count"] == 0
    await c.close()
