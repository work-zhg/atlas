from __future__ import annotations

from typing import Any
from uuid import uuid4

import pytest
from atlas_itest.kit import at_once
from conftest import (
    ADMIN,
    BUILDER,
    MEMBER,
    MEMBER_2,
    NOTICES,
    OTHER_ADMIN,
    TASKS,
    ZONE,
    Agent,
    Lab,
    clock,
)

SAY = "回复「收到」"
EVERY_RUN = {"channels": [], "on_failed": True, "every_run": True}
MISSING = (404, "NOT_FOUND")


def form(lab: Lab, agent: Agent, what: str, **more: Any) -> dict[str, Any]:
    at = {"kind": "calendar", "at": [clock(720)], "weekdays": [1, 2, 3, 4, 5, 6, 7]}
    said = {"name": lab.named(what), "agent_id": agent.id, "instructions": SAY}
    return {**said, "time": at, "timezone": ZONE, **more}


@pytest.mark.case("SCH-A01")
def test_sch_a01(lab: Lab, companies: Any) -> None:
    agent = lab.agent("只归本人", readers=(MEMBER, MEMBER_2))
    lab.without_tasks(MEMBER)
    task = lab.task(MEMBER, agent, "甲成员一的", SAY, notice=EVERY_RUN)
    lab.api(MEMBER).post(f"{TASKS}/{task}/run")
    lab.fired(task)
    (note,) = lab.notices(task)
    one = f"{TASKS}/{task}"
    changed = form(lab, agent, "改名")
    assert lab.sign_in is not None
    others = {
        MEMBER_2: lab.api(MEMBER_2),
        ADMIN: lab.api(ADMIN),
        OTHER_ADMIN: lab.sign_in(companies["yi"], OTHER_ADMIN),
    }
    for who, api in others.items():
        calls = [
            ("GET", one, None),
            ("GET", f"{one}/fires", None),
            ("GET", f"{one}/notifications", None),
            ("PUT", one, changed),
            *(("POST", f"{one}/{do}", {}) for do in ("pause", "enable", "run", "copy")),
            ("DELETE", one, None),
        ]
        for method, path, body in calls:
            assert api.refusal(method, path, body) == MISSING, f"{who} {method} {path}"
        tried = api.refusal("POST", f"{TASKS}/try", {**changed, "task_id": task})
        assert tried == MISSING, f"{who} 试运行"
        assert task not in {t["id"] for t in api.get(TASKS, size=100)["data"]}
        api.post(f"{NOTICES}/read", {"ids": [str(note["notification_uuid"])]})
        listed = api.get(NOTICES, size=100)["data"]
        assert str(note["notification_uuid"]) not in {n["id"] for n in listed}
    (kept,) = lab.rows("SELECT * FROM scheduled_task WHERE task_uuid = %(t)s", t=task)
    assert (kept["name"], kept["enabled"]) == (lab.named("甲成员一的"), True)
    assert len(lab.fires(task)) == 1
    assert [n["read_at"] for n in lab.notices(task)] == [None]


@pytest.mark.case("SCH-A02")
def test_sch_a02(lab: Lab) -> None:
    api = lab.api(MEMBER_2)
    hidden = lab.agent("不给甲成员二", readers=(MEMBER,))
    shared = lab.agent("给所有人", readers=(MEMBER_2,))
    cli = {"cli_type": "claude", "placement": "device", "default_project_dir": "/tmp/atlas"}
    on_device = lab.agent("在电脑上", readers=(MEMBER_2,), kind="cli", cli=cli)
    fires = "SELECT count(*) AS n FROM scheduled_task_fire WHERE user_uuid = %(u)s"
    before = lab.rows(fires, u=lab[MEMBER_2].id)
    assert api.refusal("POST", TASKS, form(lab, hidden, "越权")) == MISSING
    assert api.refusal("POST", f"{TASKS}/try", form(lab, hidden, "越权")) == MISSING
    stranger = form(lab, on_device, "别人的电脑", device_id=str(uuid4()))
    assert api.refusal("POST", TASKS, stranger) == (400, "INVALID_PLACEMENT")
    for wrong in (
        {"timezone": "Asia/Nowhere"},
        {"notice": {"channels": ["../x"], "on_failed": True, "every_run": False}},
    ):
        got, _ = api.refusal("POST", TASKS, form(lab, shared, "填错", **wrong))
        assert got == 422, wrong
    names = [lab.named(n) for n in ("越权", "别人的电脑", "填错")]
    assert lab.rows("SELECT 1 FROM scheduled_task WHERE name = ANY(%(n)s)", n=names) == []
    assert lab.rows(fires, u=lab[MEMBER_2].id) == before


@pytest.mark.case("SCH-A03")
def test_sch_a03(lab: Lab) -> None:
    agent = lab.agent("同一份草稿", readers=(MEMBER, MEMBER_2))
    lab.without_tasks(MEMBER)
    api = lab.api(MEMBER)
    for turn in range(5):
        draft = str(uuid4())
        body = form(lab, agent, f"草稿{turn}", id=draft)
        got = at_once(lambda body=body: api.refusal("POST", TASKS, body))
        assert set(got) <= {(201, ""), (409, "CONFLICT")}
        assert (201, "") in got
        again = api.post(TASKS, {**body, "name": lab.named("换了名称")})
        assert (again["id"], again["name"]) == (draft, body["name"])
        assert lab.api(MEMBER_2).refusal("POST", TASKS, body) == (409, "CONFLICT")
        kept = lab.rows("SELECT user_uuid FROM scheduled_task WHERE task_uuid=%(t)s", t=draft)
        assert [str(k["user_uuid"]) for k in kept] == [lab[MEMBER].id]
    lab.without_tasks(MEMBER)


@pytest.mark.case("SCH-A04")
def test_sch_a04(lab: Lab) -> None:
    agent = lab.agent("同时运行")
    lab.without_tasks(MEMBER)
    api = lab.api(MEMBER)
    for turn in range(3):
        task = lab.task(MEMBER, agent, f"同时{turn}", SAY)
        got = at_once(lambda task=task: api.refusal("POST", f"{TASKS}/{task}/run"))
        assert sorted(got) == [(200, ""), (409, "TASK_STILL_RUNNING")]
        assert lab.fired(task)["status"] == "done"
        assert [f["status"] for f in api.get(f"{TASKS}/{task}/fires")["data"]] == ["done"]
        threads = "SELECT 1 FROM thread WHERE scheduled_task_uuid = %(t)s"
        assert len(lab.rows(threads, t=task)) == 1
        assert len(lab.fires(task)) == 1


@pytest.mark.case("SCH-A05")
def test_sch_a05(lab: Lab) -> None:
    gone = lab.person("要离职", {"atlas": "ATLAS_MEMBER"})
    agent = lab.agent("离职以后", readers=(gone,), owner=BUILDER)
    task = lab.task(gone, agent, "离职前建的", SAY, in_min=3)
    lab.admin.post(f"/uc/api/v1/users/{lab[gone].id}/disable", {"reason": "离职"})
    fire = lab.fired(task, limit_s=300)
    assert (fire["status"], fire["reason"]) == ("skipped", "no_access")
    assert (fire["thread_uuid"], fire["run_uuid"]) == (None, None)
    threads = "SELECT 1 FROM thread WHERE owner_uuid = %(u)s"
    assert lab.rows(threads, u=lab[gone].id) == []
