from __future__ import annotations

from atlas_tenancy import TenantScope
from fakes import TEAM_ADMIN_OPS
from kit import Client, World, ok, setup_project, structure


async def test_team_create_needs_team_create_operation() -> None:
    w = World()
    r = await w.as_("zhou").post("/api/v1/teams", {"name": "研发一部"})
    assert r.status_code == 403
    team = ok(await w.as_("li").post("/api/v1/teams", {"name": "研发一部"}), 201)
    assert team["my_level"] == "OWNER"
    with TenantScope.enter(w.tenant):
        assert (await w.uc.data_level("Team", team["id"], w.ids["li"])) == "OWNER"
    assert (await w.as_("li").post("/api/v1/teams", {"name": "研发一部"})).status_code == 409


async def test_team_visibility_and_levels() -> None:
    w = World()
    li = w.as_("li")
    team = ok(
        await li.post(
            "/api/v1/teams", {"name": "研发一部", "members": [{"id": str(w.ids["zhou"])}]}
        ),
        201,
    )
    assert [t["name"] for t in ok(await w.as_("zhou").get("/api/v1/teams"))["data"]] == ["研发一部"]
    assert ok(await w.as_("chen").get("/api/v1/teams")) == {"data": [], "total": 0}
    assert (await w.as_("chen").get(f"/api/v1/teams/{team['id']}")).status_code == 404
    r = await w.as_("zhou").patch(f"/api/v1/teams/{team['id']}", {"name": "改名"})
    assert r.status_code == 403
    members = ok(await li.get(f"/api/v1/teams/{team['id']}/members"))
    assert {m["name"]: m["level"] for m in members["members"]} == {"李工": "OWNER", "周工": "WRITE"}


async def test_only_owner_can_bring_a_digital_employee() -> None:
    w = World()
    li = w.as_("li")
    team = ok(await li.post("/api/v1/teams", {"name": "研发一部"}), 201)
    mine = w.atlas.add_agent("开发工程师", w.ids["li"])
    personal = w.atlas.add_agent("我的助理", w.ids["li"], auth_subject="user")
    others = w.atlas.add_agent("别人的", w.ids["zhou"])
    w.atlas.agents[others]["grants"].append(
        {"id": "g", "subject": {"type": "USER", "id": str(w.ids["li"])}, "level": "READ"}
    )
    r = await li.post(f"/api/v1/teams/{team['id']}/agents", {"atlas_agent_id": personal})
    assert r.status_code == 422 and r.json()["code"] == "NOT_DIGITAL_EMPLOYEE"
    r = await li.post(f"/api/v1/teams/{team['id']}/agents", {"atlas_agent_id": others})
    assert r.status_code == 422 and r.json()["code"] == "AGENT_OWNER_REQUIRED"
    a = ok(await li.post(f"/api/v1/teams/{team['id']}/agents", {"atlas_agent_id": mine}), 201)
    assert a["added_by"] == str(w.ids["li"])
    candidates = ok(await li.get(f"/api/v1/teams/{team['id']}/agents/candidates"))
    assert {c["name"]: c["added"] for c in candidates} == {"开发工程师": True, "别人的": False}


async def test_market_maintained_by_system_tenant_and_copied_by_teams() -> None:
    w = World()
    lin, li = w.as_("lin"), w.as_("li")
    assert (
        await li.post("/api/v1/market", {"name": "软件研发", "category": "rd"})
    ).status_code == 403
    m = ok(await lin.post("/api/v1/market", {"name": "软件研发", "category": "rd"}), 201)
    assert (await lin.post(f"/api/v1/market/{m['id']}/publish", {})).status_code == 422
    ok(
        await lin.put(
            f"/api/v1/market/{m['id']}/draft", {"structure": structure(), "description": "标准研发"}
        )
    )
    ok(await lin.post(f"/api/v1/market/{m['id']}/publish", {"note": "v1"}), 201)
    listing = ok(await li.get("/api/v1/market"))
    assert listing["maintainer"] is False
    assert [x["name"] for x in listing["items"]] == ["软件研发"]
    team = ok(await li.post("/api/v1/teams", {"name": "研发一部"}), 201)
    t = ok(
        await li.post(f"/api/v1/teams/{team['id']}/templates", {"market_template_id": m["id"]}), 201
    )
    assert t["origin"]["version"] == 1
    assert t["draft"]["structure"]["roles"] == {"pm": "产品", "dev": "开发", "qa": "测试"}
    ok(await lin.post(f"/api/v1/market/{m['id']}/listing", {"listed": False}))
    r = await li.post(f"/api/v1/teams/{team['id']}/templates", {"market_template_id": m["id"]})
    assert r.status_code == 409
    detail = ok(await lin.get(f"/api/v1/market/{m['id']}"))
    assert (detail["copies"], detail["tenants"]) == (1, 1)


async def test_platform_company_is_not_all_operators() -> None:
    w = World()
    w.ids["sun"] = w.uc.add_user("sun", "孙工", w.system, TEAM_ADMIN_OPS)
    sun, lin = Client(w.app, w.ids["sun"], w.system), w.as_("lin")
    assert ok(await sun.get("/api/v1/me"))["market"] == "view"
    ok(await sun.post("/api/v1/teams", {"name": "平台研发"}), 201)
    r = await sun.post("/api/v1/market", {"name": "软件研发", "category": "rd"})
    assert (r.status_code, r.json()["code"]) == (403, "MARKET_MAINTAIN_REQUIRED")
    r = await sun.get("/api/v1/jobs")
    assert (r.status_code, r.json()["code"]) == (403, "PERMISSION_DENIED")
    assert ok(await lin.get("/api/v1/me"))["market"] == "maintain"
    ok(await lin.get("/api/v1/jobs"))


async def test_template_draft_conflict_and_publish() -> None:
    w = World()
    li = w.as_("li")
    team = ok(await li.post("/api/v1/teams", {"name": "研发一部"}), 201)
    t = ok(await li.post(f"/api/v1/teams/{team['id']}/templates", {"name": "模板"}), 201)
    rev = t["draft"]["rev"]
    ok(await li.put(f"/api/v1/templates/{t['id']}/draft", {"structure": structure(), "rev": rev}))
    r = await li.put(f"/api/v1/templates/{t['id']}/draft", {"structure": structure(), "rev": rev})
    assert r.status_code == 409
    assert ok(await li.get(f"/api/v1/templates/{t['id']}"))["draft"]["changed"] is True
    late = await li.post(f"/api/v1/templates/{t['id']}/publish", {"note": "首版", "rev": rev})
    assert (late.status_code, late.json()["code"]) == (409, "DRAFT_CONFLICT")
    v = ok(await li.post(f"/api/v1/templates/{t['id']}/publish", {"note": "首版"}), 201)
    assert v["version_no"] == 1
    draft = ok(await li.get(f"/api/v1/templates/{t['id']}"))["draft"]
    assert draft["changed"] is False
    edited = structure()
    edited["roles"]["pm"] = "产品经理"
    ok(
        await li.put(
            f"/api/v1/templates/{t['id']}/draft", {"structure": edited, "rev": draft["rev"]}
        )
    )
    assert ok(await li.get(f"/api/v1/templates/{t['id']}"))["draft"]["changed"] is True


async def test_project_readiness_and_launchable() -> None:
    w = World()
    env = await setup_project(w)
    li = w.as_("li")
    pid, tid = env["project"]["id"], env["template"]["id"]
    [card] = ok(await li.get(f"/api/v1/teams/{env['team']['id']}/templates"))
    assert card["summary"] == {
        "steps": ["需求澄清", "PRD", "编码", "测试用例"],
        "has_form": False,
        "projects": ["支付中台"],
    }
    detail = ok(await li.get(f"/api/v1/projects/{pid}"))
    assert detail["bindings"][0]["ready"] is True
    assert [t["id"] for t in ok(await li.get(f"/api/v1/projects/{pid}/launchable"))] == [tid]
    ok(
        await li.put(
            f"/api/v1/projects/{pid}/templates/{tid}/roles/qa", {"members": [str(w.ids["chen"])]}
        )
    )
    detail = ok(await li.get(f"/api/v1/projects/{pid}"))
    assert detail["bindings"][0]["missing"] == [{"role": "qa", "what": "no_agent"}]
    assert ok(await li.get(f"/api/v1/projects/{pid}/launchable")) == []
    r = await li.put(
        f"/api/v1/projects/{pid}/templates/{tid}/roles/qa", {"members": [str(w.ids["he"])]}
    )
    assert r.status_code == 422


async def test_assigning_roles_grants_use_of_digital_employees() -> None:
    w = World()
    env = await setup_project(w)
    dev_agent = env["agents"]["dev"]["atlas_agent_id"]
    assert {str(w.ids[x]) for x in ("li", "zhou", "chen")} <= w.atlas.users_with_use(dev_agent)
    assert str(w.ids["he"]) not in w.atlas.users_with_use(dev_agent)


async def test_changing_one_side_of_a_role_keeps_the_other() -> None:
    w = World()
    env = await setup_project(w)
    li = w.as_("li")
    pid, tid = env["project"]["id"], env["template"]["id"]
    role = f"/api/v1/projects/{pid}/templates/{tid}/roles/qa"
    dev = env["agents"]["dev"]["id"]

    async def assigned() -> dict[str, object]:
        detail = ok(await li.get(f"/api/v1/projects/{pid}"))
        return detail["bindings"][0]["assignments"]["qa"]

    before = await assigned()
    ok(await li.patch(role, {"members": [str(w.ids["zhou"])]}))
    assert await assigned() == {"members": [str(w.ids["zhou"])], "agent": before["agent"]}
    ok(await li.patch(role, {"agent": dev}))
    assert await assigned() == {"members": [str(w.ids["zhou"])], "agent": dev}
    ok(await li.patch(role, {"agent": None}))
    assert await assigned() == {"members": [str(w.ids["zhou"])], "agent": None}


async def test_a_renamed_digital_employee_is_renamed_in_every_team() -> None:
    w = World()
    env = await setup_project(w)
    dev, qa = env["agents"]["dev"], env["agents"]["qa"]
    w.atlas.agents[dev["atlas_agent_id"]].update(name="改过名的助手")
    w.atlas.agents[qa["atlas_agent_id"]].update(status="archived")
    w.atlas.calls.clear()

    assert await w.app.state.agent_sync.run() == (1, 0)
    assert [name for name, _ in w.atlas.calls] == ["agents_by_id"]
    rows = ok(await w.as_("he").get(f"/api/v1/teams/{env['team']['id']}/agents"))
    seen = {a["id"]: (a["name"], a["available"]) for a in rows}
    assert seen[dev["id"]] == ("改过名的助手", True)
    assert seen[qa["id"]] == ("测试工程师", False)


async def test_departments_can_join_a_team() -> None:
    w = World()
    env = await setup_project(w)
    li, team = w.as_("li"), env["team"]["id"]
    w.uc.dept_list = [{"id": "d-1", "parent_id": None, "name": "研发部", "leader_id": None}]
    assert ok(await li.get("/api/v1/depts")) == [{"id": "d-1", "parent_id": None, "name": "研发部"}]
    body = {"subjects": [{"type": "DEPT", "id": "d-1", "include_sub": True}], "level": "READ"}
    ok(await li.post(f"/api/v1/teams/{team}/members", body), 201)
    grants = ok(await li.get(f"/api/v1/teams/{team}/members"))["grants"]
    assert [g["subject"]["type"] for g in grants if g["subject"]["id"] == "d-1"] == ["DEPT"]
