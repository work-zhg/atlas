"""流程表单：字段 + 规则（必填、可改）、发起和提交时查、改表单（人、数字员工）、开工指令带表单。"""

from __future__ import annotations

import copy
from typing import Any

from atlas_teamflow.structure import FlowStructure
from atlas_teamflow.structure.form import START, FormEvent, FormSpec, Stage
from kit import World, ok, setup_project
from kit import structure as base_structure


def form() -> dict[str, Any]:
    """需求编号、优先级、产品负责人发起必填；期望上线需求澄清必填；PRD 只能改备注和期望上线。"""
    return {
        "fields": [
            {"key": "req_no", "label": "需求编号", "type": "text", "max_length": 20},
            {
                "key": "priority",
                "label": "优先级",
                "type": "select",
                "options": ["P0 紧急", "P1 高", "P2 中"],
                "default": "P2 中",
            },
            {"key": "owner", "label": "产品负责人", "type": "member"},
            {"key": "due", "label": "期望上线", "type": "date"},
            {
                "key": "estimate",
                "label": "预估工时",
                "type": "number",
                "unit": "人天",
                "precision": 1,
            },
            {"key": "db_change", "label": "涉及数据库变更", "type": "boolean"},
            {"key": "doc", "label": "需求文档", "type": "file"},
            {"key": "note", "label": "备注", "type": "textarea"},
        ],
        "rules": [
            {"type": "required", "stage": "start", "fields": ["req_no", "priority", "owner"]},
            {"type": "required", "stage": "node", "node": "clarify", "fields": ["due", "doc"]},
            {"type": "editable", "stage": "node", "node": "prd", "fields": ["note", "due"]},
        ],
    }


def with_form() -> dict[str, Any]:
    return {**base_structure(), "form": form()}


# ───────────────────────────── 共享内核


def test_form_rules_validate_and_normalize() -> None:
    s = with_form()
    errors, warnings = FlowStructure(FlowStructure.normalized(s).raw).validate()
    assert errors == []
    # PRD 必填……没有；这里只有「PRD 没配准入」的提醒
    assert [w["node"] for w in warnings] == ["prd"]

    bad = copy.deepcopy(s)
    bad["form"]["fields"][1]["label"] = "需求编号"  # 名称重复
    bad["form"]["fields"].append({"key": "x", "label": "X", "type": "money"})
    bad["form"]["rules"] += [
        {"type": "visible", "stage": "start", "fields": ["note"]},  # 不认识的规则类型
        {"type": "required", "stage": "start", "fields": ["doc"]},  # 同阶段同类型两条
    ]
    msgs = [e["message"] for e in FlowStructure(FlowStructure.normalized(bad).raw).validate()[0]]
    assert any("名称「需求编号」重复" in m for m in msgs)
    assert any("类型「money」不认识" in m for m in msgs)
    assert any("类型「visible」不认识" in m for m in msgs)
    assert any("同一阶段同一类型的规则只能有一条" in m for m in msgs)
    assert any("文件字段，不能发起时必填" in m for m in msgs)

    # 删掉节点：规则随之去掉；删掉字段：规则里的引用去掉
    gone = copy.deepcopy(s)
    gone["flow"] = gone["flow"][:1] + gone["flow"][2:]  # 去掉 prd
    gone["form"]["fields"] = [f for f in gone["form"]["fields"] if f["key"] != "due"]
    n = FlowStructure.normalized(gone).raw["form"]
    assert [(r["type"], r.get("node")) for r in n["rules"]] == [
        ("required", None),
        ("required", "clarify"),
    ]
    assert n["rules"][1]["fields"] == ["doc"]


def test_form_spec_required_editable_and_resolve() -> None:
    spec = FormSpec(form())
    values, bad = spec.resolve(
        {
            "优先级": "P1 高",
            "产品负责人": "zhou",
            "涉及数据库变更": "是",
            "预估工时": "4.5",
            "颜色": 1,
        },
        people={"zhou": "u-zhou"},
    )
    assert values == {"priority": "P1 高", "owner": "u-zhou", "db_change": True, "estimate": 4.5}
    assert [v.message for v in bad] == ["表单里没有「颜色」这个字段"]
    _, bad = spec.resolve({"产品负责人": "nobody", "优先级": "P9"}, people={})
    assert "只能选这个团队的成员" in bad[0].message

    names = {"clarify": "需求澄清", "prd": "PRD"}
    clarify, prd = Stage.at("clarify"), Stage.at("prd")
    # 提交需求澄清：期望上线、需求文档要有值
    ev = FormEvent("submit", clarify, {}, {"due": "2027-01-15"}, {clarify: "active"}, names)
    assert [v.field for v in spec.check(ev)] == ["需求文档"]
    # 需求澄清交过：期望上线能改不能清空
    before = {"due": "2027-01-15", "doc": "a.md"}
    ev = FormEvent("edit", None, before, {**before, "due": None}, {clarify: "submitted"}, names)
    assert "已经提交过" in spec.check(ev)[0].message
    ev = FormEvent(
        "edit", None, before, {**before, "due": "2027-02-01"}, {clarify: "submitted"}, names
    )
    assert spec.check(ev) == []
    # 在 PRD 里改：只能改备注、期望上线；流程概览上改（没有阶段）不受可改限制
    ev = FormEvent("edit", prd, {}, {"estimate": 3}, {prd: "active"}, names)
    assert "「PRD」这一步不能改「预估工时」" in spec.check(ev)[0].message
    assert spec.check(FormEvent("edit", None, {}, {"estimate": 3}, {}, names)) == []
    # 取值校验：小数位、日期
    ev = FormEvent("edit", None, {}, {"estimate": 4.55, "due": "明天"}, {}, names)
    assert sorted(v.field for v in spec.check(ev)) == ["期望上线", "预估工时"]
    # 发起：发起必填
    ev = FormEvent("start", START, {}, {"priority": "P2 中"}, {START: "active"}, {})
    assert [v.field for v in spec.check(ev)] == ["需求编号", "产品负责人"]


# ───────────────────────────── 运行


async def _env_with_form(w: World) -> dict[str, Any]:
    env = await setup_project(w)
    await _publish_form(w, env)
    return env


async def _publish_form(w: World, env: dict[str, Any]) -> None:
    """给 setup_project 的模板加上表单，发布一版。"""
    li, tid = w.as_("li"), env["template"]["id"]
    draft = ok(await li.get(f"/api/v1/templates/{tid}"))["draft"]
    ok(
        await li.put(
            f"/api/v1/templates/{tid}/draft", {"structure": with_form(), "rev": draft["rev"]}
        )
    )
    ok(await li.post(f"/api/v1/templates/{tid}/publish", {"note": "加表单"}), 201)


async def _start(w: World, env: dict[str, Any], form_in: dict[str, Any]) -> Any:
    return await w.as_("zhou").post(
        f"/api/v1/projects/{env['project']['id']}/processes",
        {"template_id": env["template"]["id"], "title": "支付回调幂等", "form": form_in},
    )


async def test_start_checks_form_and_stores_values() -> None:
    w = World()
    env = await _env_with_form(w)
    r = await _start(w, env, {"需求编号": "REQ-1"})
    assert r.status_code == 422
    assert r.json()["code"] == "FORM_INVALID"
    assert [v["field"] for v in r.json()["details"]["violations"]] == ["产品负责人"]
    # 文件字段发起时填不了：那时流程空间是空的
    r = await _start(w, env, {"需求编号": "REQ-1", "产品负责人": "zhou", "需求文档": "a.md"})
    assert r.status_code == 422
    proc = ok(await _start(w, env, {"需求编号": "REQ-1", "产品负责人": "zhou"}), 201)

    got = ok(await w.as_("he").get(f"/api/v1/processes/{proc['id']}/form"))
    by = {f["key"]: f for f in got["fields"]}
    # 默认值进来了；成员存用户 id，接口写法是账号，给人看的是名字
    assert by["priority"]["value"] == "P2 中"
    assert by["owner"]["value"] == str(w.ids["zhou"])
    assert (by["owner"]["input"], by["owner"]["text"]) == ("zhou", "周工")
    assert got["locked"] == {"req_no": "发起", "priority": "发起", "owner": "发起"}


async def test_edit_form_overview_and_step_page_and_submit() -> None:
    w = World()
    env = await _env_with_form(w)
    proc = ok(await _start(w, env, {"需求编号": "REQ-1", "产品负责人": "zhou"}), 201)
    pid, zhou = proc["id"], w.as_("zhou")
    ok(await zhou.post(f"/api/v1/processes/{pid}/nodes/clarify/begin"))
    await w.settle()
    # 开工指令带表单：填了的、这一步还要填的、工具的 process 参数
    thread = next(iter(w.atlas.threads))
    brief = w.atlas.texts(thread)[0]
    assert "- 需求编号：REQ-1" in brief and "- 产品负责人：周工" in brief
    assert "这一步提交评审前还要填：期望上线、需求文档" in brief and pid in brief

    # 只读成员不能改
    r = await w.as_("he").patch(f"/api/v1/processes/{pid}/form", {"changes": {"备注": "x"}})
    assert r.status_code == 403
    # 发起必填的不能清空（流程已发起）；有一条违规整次不改
    r = await zhou.patch(
        f"/api/v1/processes/{pid}/form", {"changes": {"需求编号": None, "备注": "先止血"}}
    )
    assert r.status_code == 422 and "能改不能清空" in r.json()["message"]
    got = ok(await zhou.get(f"/api/v1/processes/{pid}/form"))
    assert next(f for f in got["fields"] if f["key"] == "note")["value"] is None
    assert got["missing"] == {"clarify": ["due", "doc"]}

    # 提交评审：按需求澄清的必填规则查
    await _upload(w, pid, "需求澄清/需求.md")
    r = await zhou.post(
        f"/api/v1/processes/{pid}/nodes/clarify/submissions", {"paths": ["需求澄清/需求.md"]}
    )
    assert r.status_code == 422 and r.json()["code"] == "FORM_INVALID"
    # 流程空间里没有的文件选不了
    r = await zhou.patch(f"/api/v1/processes/{pid}/form", {"changes": {"需求文档": "没有.md"}})
    assert r.status_code == 422
    got = ok(
        await zhou.patch(
            f"/api/v1/processes/{pid}/form",
            {
                "changes": {
                    "期望上线": "2027-01-15",
                    "需求文档": "需求澄清/需求.md",
                    "优先级": "P1 高",
                }
            },
        )
    )
    assert got["missing"] == {}
    ev = [e for e in ok(await zhou.get(f"/api/v1/processes/{pid}/events?type=form.updated"))][-1]
    assert {c["label"]: (c["before"], c["after"]) for c in ev["data"]["changes"]} == {
        "期望上线": ("（空）", "2027-01-15"),
        "需求文档": ("（空）", "需求澄清/需求.md"),
        "优先级": ("P2 中", "P1 高"),
    }
    ok(
        await zhou.post(
            f"/api/v1/processes/{pid}/nodes/clarify/submissions", {"paths": ["需求澄清/需求.md"]}
        ),
        201,
    )
    # 需求澄清交过：期望上线能改、不能清空
    r = await zhou.patch(f"/api/v1/processes/{pid}/form", {"changes": {"期望上线": None}})
    assert r.status_code == 422
    ok(await zhou.patch(f"/api/v1/processes/{pid}/form", {"changes": {"期望上线": "2027-02-01"}}))

    # 准出通过 → PRD 开工；在 PRD 的步骤页里改：只能改备注、期望上线
    ok(await zhou.post(f"/api/v1/processes/{pid}/nodes/clarify/votes", {"decision": "approve"}))
    r = await zhou.patch(
        f"/api/v1/processes/{pid}/form", {"changes": {"预估工时": 3}, "node": "prd"}
    )
    assert r.status_code == 422 and "「PRD」这一步不能改「预估工时」" in r.json()["message"]
    got = ok(
        await zhou.patch(
            f"/api/v1/processes/{pid}/form", {"changes": {"备注": "先止血"}, "node": "prd"}
        )
    )
    assert got["stage"] == {
        "stage": "node",
        "node": "prd",
        "required": [],
        "editable": ["due", "note"],
    }
    # 流程概览上改不属于某个阶段：可改规则不管
    ok(await zhou.patch(f"/api/v1/processes/{pid}/form", {"changes": {"预估工时": 3}}))


async def _upload(w: World, pid: str, path: str) -> None:
    ok(await w.as_("zhou").put(f"/api/v1/processes/{pid}/space?path={path}", content=b"x"), 201)


async def test_agent_edits_form_through_mcp_gateway() -> None:
    w = World()
    env = await _env_with_form(w)
    proc = ok(await _start(w, env, {"需求编号": "REQ-1", "产品负责人": "zhou"}), 201)
    pid, zhou = proc["id"], w.as_("zhou")
    ok(await zhou.post(f"/api/v1/processes/{pid}/nodes/clarify/begin"))
    await w.settle()
    thread = next(iter(w.atlas.threads))
    analyst = w.atlas.agents[w.atlas.threads[thread]["agent"]]["digital_employee_uid"]
    dev = w.atlas.agents[
        next(iter(a for a in w.atlas.agents if a != w.atlas.threads[thread]["agent"]))
    ]

    def gateway(auth_uid: str, thread_id: str = thread) -> dict[str, str]:
        """MCP 网关转来的请求头：按谁判 = 数字员工，使用者 = 周工，带会话号。"""
        return {"X-Auth-Uid": auth_uid, "X-Thread-Id": thread_id}

    # 数字员工调人的接口：没有操作码，判不过
    r = await zhou.http.get(f"/api/v1/processes/{pid}", headers=gateway(analyst))
    assert r.status_code == 403
    # 读表单：按会话号找到需求澄清
    got = ok(await zhou.http.get(f"/api/v1/processes/{pid}/form", headers=gateway(analyst)))
    assert got["stage"]["node"] == "clarify"
    # 别的数字员工拿这个会话号改：不是这个节点锁定的数字员工
    r = await zhou.http.patch(
        f"/api/v1/processes/{pid}/form",
        json={"changes": {"期望上线": "2027-01-15"}},
        headers=gateway(dev["digital_employee_uid"]),
    )
    assert r.status_code == 403
    # 不是这条流程的会话
    r = await zhou.http.patch(
        f"/api/v1/processes/{pid}/form",
        json={"changes": {"期望上线": "2027-01-15"}},
        headers=gateway(analyst, "no-such-thread"),
    )
    assert r.status_code == 403
    got = ok(
        await zhou.http.patch(
            f"/api/v1/processes/{pid}/form",
            json={"changes": {"期望上线": "2027-01-15"}},
            headers=gateway(analyst),
        )
    )
    assert got["missing"] == {"clarify": ["doc"]}
    ev = ok(await zhou.get(f"/api/v1/processes/{pid}/events?type=form.updated"))[-1]
    assert (ev["actor"], ev["node_id"], ev["data"]["by_agent"]) == (analyst, "clarify", True)


async def test_team_agents_flag_those_on_form_templates() -> None:
    """团队页只对「在带表单的模板里担任角色」的数字员工提示能不能填流程信息（走查 #8）。"""
    w = World()
    env = await setup_project(w)
    li, team = w.as_("li"), env["team"]["id"]

    def flags(rows: list[dict[str, Any]]) -> set[str]:
        return {a["id"] for a in rows if a["on_form_templates"]}

    # 模板还没有表单：谁都不提示
    assert flags(ok(await li.get(f"/api/v1/teams/{team}/agents"))) == set()
    await _publish_form(w, env)
    # 加了表单：三个角色上的数字员工都要能填
    assert flags(ok(await li.get(f"/api/v1/teams/{team}/agents"))) == {
        a["id"] for a in env["agents"].values()
    }
