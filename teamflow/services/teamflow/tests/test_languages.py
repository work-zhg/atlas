from __future__ import annotations

from typing import Any

from atlas_base import speaking
from atlas_teamflow.collab.brief import BriefRenderer
from atlas_teamflow.process.port import WorkOrder
from atlas_teamflow.structure.form import FormSpec
from kit import Client, World, ok, setup_project

SPEC = {
    "fields": [
        {"key": "urgent", "label": "加急", "type": "boolean"},
        {"key": "days", "label": "工时", "type": "number"},
        {"key": "due", "label": "上线", "type": "date"},
    ],
    "rules": [],
}


def english(client: Client) -> Client:
    client.http.headers["Accept-Language"] = "en-US"
    return client


async def _start(client: Client, env: dict[str, Any]) -> dict[str, Any]:
    url = f"/api/v1/projects/{env['project']['id']}/processes"
    body = {"template_id": env["template"]["id"], "title": "支付回调幂等"}
    started: dict[str, Any] = ok(await client.post(url, body), 201)
    return started


async def test_each_person_reads_the_notification_in_their_language() -> None:
    w = World()
    env = await setup_project(w)
    zhou = w.as_("zhou")
    pid = (await _start(zhou, env))["id"]
    node = f"/api/v1/processes/{pid}/nodes/clarify"
    ok(await zhou.post(f"{node}/begin"))
    ok(await zhou.put(f"/api/v1/processes/{pid}/space?path=需求澄清/记录.md", content=b"x"), 201)
    ok(await zhou.post(f"{node}/submissions", {"paths": ["需求澄清/记录.md"]}), 201)
    await w.app.state.notifier.run()

    assert "「需求澄清」等你准出评审" in await _latest(zhou)
    assert "“需求澄清” is waiting for your exit review" in await _latest(english(w.as_("zhou")))


async def _latest(client: Client) -> str:
    return str(ok(await client.get("/api/v1/notifications"))["items"][0]["text"])


async def test_the_agent_is_briefed_in_the_language_of_whoever_started_the_flow() -> None:
    w = World()
    env = await setup_project(w)
    pid = (await _start(english(w.as_("zhou")), env))["id"]
    seen = ok(await w.as_("zhou").get(f"/api/v1/processes/{pid}"))
    assert seen["materials_dir"] == "Materials"
    ok(await w.as_("zhou").post(f"/api/v1/processes/{pid}/nodes/clarify/begin"))
    await w.settle()

    [run] = w.atlas.runs.values()
    assert run["locale"] == "en-US"
    text = str(run["content"])
    assert "Use English throughout" in text and "What this flow is for: 支付回调幂等" in text


def test_brief_parts_follow_the_order_language() -> None:
    order = WorkOrder(
        node_name="设计",
        instructions="写方案",
        round=2,
        locale="en-US",
        feedback="补上回滚",
        upstream=[("需求", ["需求/记录.md"])],
        form_missing=["上线", "工时"],
    )
    text = BriefRenderer.render(order)
    assert "This is round 2 of “设计”. Review comments:\n补上回滚" in text
    assert "- 需求/记录.md (需求)" in text
    assert "submitted for review: 上线, 工时." in text
    assert "（" not in text and "：" not in text


def test_yes_and_no_are_understood_in_every_language() -> None:
    spec = FormSpec(SPEC)
    for said, value in (("是", True), ("Yes", True), ("否", False), ("No", False)):
        for locale in ("zh-CN", "en-US"):
            with speaking(locale):
                assert spec.resolve({"加急": said}, people={}) == ({"urgent": value}, [])


async def test_form_problems_read_as_whole_sentences() -> None:
    w = World()
    env = await setup_project(w)
    li, tid = english(w.as_("li")), env["template"]["id"]
    draft = ok(await li.get(f"/api/v1/templates/{tid}"))["draft"]
    form = {**SPEC, "fields": [{**SPEC["fields"][1], "default": "很多"}]}  # type: ignore[index]
    body = {"structure": {**draft["structure"], "form": form}, "rev": draft["rev"]}
    saved = ok(await li.put(f"/api/v1/templates/{tid}/draft", body))
    assert "The default value of “工时” must be a number" in str(saved)
