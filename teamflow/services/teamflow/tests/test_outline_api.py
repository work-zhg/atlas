from __future__ import annotations

from typing import Any

import httpx
from fakes import TEAM_ADMIN_OPS, TEAM_MEMBER_OPS
from kit import Client, World, ok, setup_project, structure

API = "/api/v1/outlines"
THREAD = {"X-Thread-Id": "t-1"}
WEB = "https://atlas.example/teamflow-ui"


def step(name: str, role: str, reviewers: list[str] | None = None, **more: Any) -> dict[str, Any]:
    return {
        "name": name,
        "role": role,
        "instructions": f"做好{name}",
        "reviewers": reviewers or [role],
        **more,
    }


STEPS = [
    step("整理合同", "业务"),
    step("法务审查", "法务", track="1-1"),
    step("财务审查", "财务", track="1-2"),
    step("汇总意见", "法务", ["法务主管"]),
]
FIELDS = [
    {"name": "合同金额", "type": "number", "unit": "元", "required_at": ["发起"]},
    {"name": "对接人", "type": "member"},
    {"name": "合同原文", "type": "file", "required_at": ["整理合同"]},
]
CONTRACT = {"team": "法务部", "name": "合同审查", "steps": STEPS, "fields": FIELDS}


async def legal() -> World:
    w = World(web_base_url=f"{WEB}/")
    li = w.as_("li")
    members = [
        {"id": str(w.ids["zhou"])},
        {"id": str(w.ids["chen"])},
        {"id": str(w.ids["he"]), "level": "READ"},
    ]
    team = ok(await li.post("/api/v1/teams", {"name": "法务部", "members": members}), 201)
    for name in ("合同审查员", "付款审查员"):
        aid = w.atlas.add_agent(name, w.ids["li"], skills=["contract"])
        ok(await li.post(f"/api/v1/teams/{team['id']}/agents", {"atlas_agent_id": aid}), 201)
    return w


STAFF = [
    {"role": "业务", "members": ["周工"], "agent": "合同审查员"},
    {"role": "法务", "members": ["陈运", "zhou"], "agent": "合同审查员"},
    {"role": "财务", "members": ["chen"], "agent": "付款审查员"},
    {"role": "法务主管", "members": ["李工"]},
]


async def ready(w: World) -> Client:
    li = w.as_("li")
    made = ok(await li.post(f"{API}/templates", CONTRACT))
    ok(await li.post(f"{API}/template/publish", {"template": "合同审查", "rev": made["rev"]}))
    body = {"project": "销售合同", "template": "合同审查", "roles": STAFF, "create_project": True}
    ok(await li.post(f"{API}/project/roles", body))
    return li


def refused(r: httpx.Response, status: int, code: str) -> str:
    assert (r.status_code, r.json()["code"]) == (status, code), r.text
    return str(r.json()["message"])


async def test_from_words_to_a_running_flow() -> None:
    w = await legal()
    li = w.as_("li")
    made = ok(await li.post(f"{API}/templates", CONTRACT, headers=THREAD))
    assert (made["already"], made["rev"], made["version_no"]) == (False, 1, 0)
    assert [p for p in made["problems"] if p["level"] == "error"] == []
    assert made["link"].startswith(f"{WEB}/team/templates/")
    edit = {
        "template": made["link"],
        "rev": 1,
        "steps": [{"name": "汇总意见", "instructions": "写一页结论"}],
    }
    changed = ok(await li.patch(f"{API}/template", edit))
    assert (changed["saved"], changed["rev"]) == (True, 2)
    assert changed["steps"][:3] == made["steps"][:3]
    out = ok(await li.post(f"{API}/template/publish", {"template": "合同审查", "rev": 2}))
    assert (out["published"], out["version_no"], out["projects"]) == (True, 1, [])

    body = {"project": "销售合同", "template": "合同审查", "roles": STAFF}
    assert "create_project" in refused(
        await li.post(f"{API}/project/roles", body), 404, "PROJECT_NOT_FOUND"
    )
    done = ok(await li.post(f"{API}/project/roles", {**body, "create_project": True}))
    assert (done["created"], done["template"]["ready"], done["warnings"]) == (True, True, [])
    assert done["template"]["roles"][1] == {
        "role": "法务",
        "needs_agent": True,
        "members": ["陈运", "周工"],
        "agent": "合同审查员",
    }

    zhou = w.as_("zhou")
    seen = ok(await zhou.get(f"{API}/project", params={"project": "销售合同"}))
    assert seen["can"] == ["start"]
    assert seen["templates"][0]["form"] == [
        {"name": "合同金额", "type": "number", "required": True, "unit": "元"},
        {"name": "对接人", "type": "member", "required": False},
    ]
    go = {
        "project": "销售合同",
        "template": "合同审查",
        "title": "蓝海科技年度采购合同",
        "form": {"合同金额": "860000", "对接人": "陈运"},
    }
    flow = ok(await zhou.post(f"{API}/processes", go, headers=THREAD))
    assert flow["already"] is False
    assert flow["first_steps"] == [{"step": "整理合同", "role": "业务", "members": ["周工"]}]
    assert flow["upload_after_start"] == ["合同原文"]
    form = ok(await zhou.get(f"/api/v1/processes/{flow['link'].rsplit('/', 1)[1]}/form"))
    assert [f["value"] for f in form["fields"]] == [860000, str(w.ids["chen"]), None]


async def test_doing_it_again_in_the_same_conversation_changes_nothing() -> None:
    w = await legal()
    li = await ready(w)
    again = {**CONTRACT, "name": "采购审查"}
    first = ok(await li.post(f"{API}/templates", again, headers=THREAD))
    second = ok(await li.post(f"{API}/templates", again, headers=THREAD))
    assert (first["already"], second["already"]) == (False, True)
    assert first["link"] == second["link"]
    refused(await li.post(f"{API}/templates", again), 409, "NAME_CONFLICT")
    refused(
        await li.post(f"{API}/templates", again, headers={"X-Thread-Id": "t-2"}),
        409,
        "NAME_CONFLICT",
    )

    go = {
        "project": "销售合同",
        "template": "合同审查",
        "title": "蓝海科技",
        "form": {"合同金额": 1},
    }
    flows = [
        ok(await li.post(f"{API}/processes", body, headers=headers))
        for body, headers in (
            (go, THREAD),
            (go, THREAD),
            ({**go, "title": "蓝海科技二"}, THREAD),
            (go, {"X-Thread-Id": "t-2"}),
            (go, {}),
            (go, {}),
        )
    ]
    assert [f["already"] for f in flows] == [False, True, False, False, False, False]
    assert flows[0]["code"] == flows[1]["code"]
    assert len({f["code"] for f in flows}) == 5


async def test_a_draft_changed_on_the_page_is_not_overwritten() -> None:
    w = await legal()
    li = w.as_("li")
    made = ok(await li.post(f"{API}/templates", CONTRACT))
    tid = made["link"].rsplit("/", 1)[1]
    raw = ok(await li.get(f"/api/v1/templates/{tid}"))["draft"]
    raw["structure"]["nodes"]["n1"]["instructions"] = "页面上改的"
    ok(await li.put(f"/api/v1/templates/{tid}/draft", {"structure": raw["structure"], "rev": 1}))
    edit = {"template": "合同审查", "rev": 1, "steps": [{"name": "汇总意见", "role": "业务"}]}
    late = ok(await li.patch(f"{API}/template", edit))
    assert (late["saved"], late["reason"], late["rev"]) == (False, "draft_changed", 2)
    assert late["steps"][0]["instructions"] == "页面上改的"
    late = ok(await li.post(f"{API}/template/publish", {"template": "合同审查", "rev": 1}))
    assert (late["published"], late["reason"]) == (False, "draft_changed")
    saved = ok(await li.patch(f"{API}/template", {**edit, "rev": 2}))
    assert (saved["saved"], saved["rev"]) == (True, 3)
    assert saved["steps"][0]["instructions"] == "页面上改的"
    same = ok(await li.patch(f"{API}/template", {**edit, "rev": 3}))
    assert (same["saved"], same["rev"]) == (True, 3)


async def test_unfinished_drafts_are_saved_with_their_problems_but_not_published() -> None:
    w = await legal()
    li = w.as_("li")
    body = {"team": "法务部", "name": "草稿", "steps": [{"name": "写初稿", "role": "作者"}]}
    made = ok(await li.post(f"{API}/templates", body))
    [problem] = [p for p in made["problems"] if p["level"] == "error"]
    assert (problem["step"], made["steps"][0]["reviewers"]) == ("写初稿", ["作者"])
    out = ok(await li.post(f"{API}/template/publish", {"template": "草稿", "rev": 1}))
    assert (out["published"], out["reason"], out["version_no"]) == (False, "has_errors", 0)


async def test_publishing_says_which_projects_need_people() -> None:
    w = await legal()
    li = await ready(w)
    again = ok(await li.post(f"{API}/template/publish", {"template": "合同审查", "rev": 1}))
    assert (again["published"], again["already"], again["version_no"]) == (True, True, 1)
    edit = {
        "template": "合同审查",
        "rev": 1,
        "steps": [{"name": "法务审查", "new_name": "条款审查"}, step("归档", "行政")],
        "order": [
            {"step": "整理合同"},
            {"step": "条款审查", "track": "1-1"},
            {"step": "财务审查", "track": "1-2"},
            {"step": "汇总意见"},
            {"step": "归档"},
        ],
    }
    draft = ok(await li.patch(f"{API}/template", edit))
    [project] = draft["projects"]
    assert project["missing"] == [{"role": "行政", "needs": "no_member"}]
    out = ok(await li.post(f"{API}/template/publish", {"template": "合同审查", "rev": 2}))
    assert (out["version_no"], out["projects"]) == (2, draft["projects"])
    seen = ok(await li.get(f"{API}/project", params={"project": "销售合同"}))["templates"][0]
    assert [r["members"] for r in seen["roles"]] == [
        ["周工"],
        ["陈运", "周工"],
        ["陈运"],
        [],
        ["李工"],
    ]
    go = {"project": "销售合同", "template": "合同审查", "title": "一份", "form": {"合同金额": 1}}
    assert "行政" in refused(await li.post(f"{API}/processes", go), 409, "TEMPLATE_NOT_READY")
    more = [{"role": "行政", "members": ["zhou"], "agent": "付款审查员"}]
    body = {"project": "销售合同", "template": "合同审查", "roles": more}
    done = ok(await li.post(f"{API}/project/roles", body))
    assert (done["created"], done["template"]["ready"]) == (False, True)


async def test_one_wrong_person_leaves_everything_as_it_was() -> None:
    w = await legal()
    li = await ready(w)
    w.ids["zhou2"] = w.uc.add_user("zhou2", "周工", w.tenant, TEAM_MEMBER_OPS)
    team = ok(await li.get("/api/v1/teams"))["data"][0]
    ok(
        await li.post(
            f"/api/v1/teams/{team['id']}/members", {"subjects": [{"id": str(w.ids["zhou2"])}]}
        ),
        201,
    )
    roles = [
        {"role": "业务", "members": ["陈运"]},
        {"role": "法务", "members": ["周工"]},
        {"role": "财务", "members": ["何总", "老王"], "agent": "没有这个"},
        {"role": "法务主管", "agent": "合同审查员"},
        {"role": "老板", "members": ["li"]},
    ]
    body = {"project": "销售合同", "template": "合同审查", "roles": roles}
    said = refused(await li.post(f"{API}/project/roles", body), 422, "ASSIGNEES_UNCLEAR")
    for word in ("zhou2", "只读", "老王", "没有这个", "只评审", "老板"):
        assert word in said
    seen = ok(await li.get(f"{API}/project", params={"project": "销售合同"}))["templates"][0]
    assert seen["roles"][0]["members"] == ["周工"]
    body["roles"] = [{"role": "业务", "members": ["zhou2"]}]
    done = ok(await li.post(f"{API}/project/roles", body))["template"]
    assert (done["roles"][0]["members"], done["roles"][0]["agent"]) == (["周工"], "合同审查员")
    assert done["roles"][1:] == seen["roles"][1:]


async def test_who_may_do_what() -> None:
    w = await legal()
    li, zhou, he = await ready(w), w.as_("zhou"), w.as_("he")
    said = refused(await zhou.post(f"{API}/templates", CONTRACT), 403, "PERMISSION_DENIED")
    assert "李工" in said
    w.uc.ops[str(w.ids["zhou"])] = set(TEAM_ADMIN_OPS)
    edit = {"template": "合同审查", "rev": 1, "steps": []}
    said = refused(await zhou.patch(f"{API}/template", edit), 403, "TEAM_LEVEL_REQUIRED")
    assert "李工" in said
    go = {"project": "销售合同", "template": "合同审查", "title": "一份", "form": {"合同金额": 1}}
    refused(await he.post(f"{API}/processes", go), 403, "TEAM_LEVEL_REQUIRED")
    ok(await he.get(f"{API}/template", params={"template": "合同审查"}))

    w.ids["wu"] = w.uc.add_user("wu", "吴工", w.tenant, TEAM_ADMIN_OPS)
    wu = w.as_("wu")
    refused(
        await wu.get(f"{API}/template", params={"template": "合同审查"}), 404, "TEMPLATE_NOT_FOUND"
    )
    refused(
        await wu.get(f"{API}/project", params={"project": "销售合同"}), 404, "PROJECT_NOT_FOUND"
    )
    refused(await wu.post(f"{API}/templates", CONTRACT), 404, "TEAM_NOT_FOUND")
    refused(await wu.post(f"{API}/processes", go), 404, "PROJECT_NOT_FOUND")
    assert ok(await wu.get(f"{API}/search", params={"q": "合同"})) == {
        "teams": [],
        "templates": [],
        "projects": [],
        "market": [],
    }
    robot = {"X-Auth-Uid": str(w.ids["zhou"])}
    said = refused(await li.get(f"{API}/search", headers=robot), 403, "PEOPLE_ONLY")
    assert "数字员工" in said


async def test_search_lists_my_teams_and_matches() -> None:
    w = await legal()
    li = await ready(w)
    ok(await li.post("/api/v1/teams", {"name": "研发一部"}), 201)
    lin = w.as_("lin")
    m = ok(await lin.post("/api/v1/market", {"name": "合同评审（标准）", "category": "legal"}), 201)
    ok(await lin.put(f"/api/v1/market/{m['id']}/draft", {"structure": structure()}))
    ok(await lin.post(f"/api/v1/market/{m['id']}/publish", {"note": "v1"}), 201)
    found = ok(await li.get(f"{API}/search", params={"q": "付款 合同"}))
    assert {(x["name"], tuple(x["can"]), *x["admins"]) for x in found["teams"]} == {
        ("法务部", ("configure", "start"), "李工"),
        ("研发一部", ("configure", "start"), "李工"),
    }
    [template] = found["templates"]
    assert (template["team"], template["version_no"], template["projects"]) == (
        "法务部",
        1,
        ["销售合同"],
    )
    assert template["steps"] == ["整理合同", "法务审查", "财务审查", "汇总意见"]
    assert found["projects"][0]["templates"] == ["合同审查"]
    assert [x["name"] for x in found["market"]] == ["合同评审（标准）"]
    assert ok(await li.get(f"{API}/search"))["templates"] == []

    copy = {"team": "法务部", "from_market": "合同评审（标准）"}
    first = ok(await li.post(f"{API}/templates", copy, headers=THREAD))
    assert (first["name"], len(first["steps"])) == ("合同评审（标准）", 4)
    assert ok(await li.post(f"{API}/templates", copy, headers=THREAD))["already"] is True
    named = ok(await li.post(f"{API}/templates", {**copy, "name": "销售评审"}, headers=THREAD))
    assert (named["name"], named["already"]) == ("销售评审", False)
    refused(await li.post(f"{API}/templates", {**copy, "steps": STEPS}), 422, "OUTLINE_UNCLEAR")


async def test_same_project_name_in_two_teams_asks_which() -> None:
    w = World()
    env = await setup_project(w)
    li = w.as_("li")
    other = ok(await li.post("/api/v1/teams", {"name": "研发二部"}), 201)
    ok(await li.post(f"/api/v1/teams/{other['id']}/projects", {"name": "支付中台"}), 201)
    ask = {"project": "支付中台"}
    said = refused(await li.get(f"{API}/project", params=ask), 422, "OUTLINE_UNCLEAR")
    assert "研发一部" in said and "研发二部" in said
    seen = ok(await li.get(f"{API}/project", params={**ask, "team": "研发一部"}))
    assert (seen["templates"][0]["ready"], seen["link"]) == (True, None)
    by_id = ok(await li.get(f"{API}/project", params={"project": env["project"]["id"]}))
    assert by_id == seen


async def test_a_retry_that_overtakes_the_first_try_starts_nothing_more() -> None:
    w = await legal()
    await ready(w)
    zhou = w.as_("zhou")
    go = {"project": "销售合同", "template": "合同审查", "title": "一份", "form": {"合同金额": 1}}
    slow_open, retried = w.atlas.open_workspace, []

    async def open_workspace(space_uuid: Any, title: str) -> Any:
        opened = await slow_open(space_uuid, title)
        if not retried:
            retried.append(str(space_uuid))
            retried.append(ok(await zhou.post(f"{API}/processes", go, headers=THREAD)))
        return opened

    w.atlas.open_workspace = open_workspace  # type: ignore[method-assign]
    late = ok(await zhou.post(f"{API}/processes", go, headers=THREAD))
    unused, first = retried
    assert (first["already"], late["already"], late["code"]) == (False, True, first["code"])
    assert w.atlas.workspaces[unused]["released"] is True
    assert [x["released"] for x in w.atlas.workspaces.values()].count(False) == 1


async def test_start_form_is_checked_and_nothing_is_created() -> None:
    w = await legal()
    li = await ready(w)
    go = {"project": "销售合同", "template": "合同审查", "title": "一份"}
    assert "合同金额" in refused(await li.post(f"{API}/processes", go), 422, "FORM_INVALID")
    project = ok(await li.get("/api/v1/teams"))["data"][0]["id"]
    [row] = ok(await li.get(f"/api/v1/teams/{project}/projects"))
    assert ok(await li.get(f"/api/v1/projects/{row['id']}/processes"))["total"] == 0
