from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator, Sequence
from typing import Any
from uuid import uuid4

import httpx
import mock_pg
import pytest
from atlas_agent.api.app import create_app
from atlas_agent.api.v1.descriptions import _sources
from atlas_agent.capability.candidates import Candidates, SkillCandidate, ToolCandidate
from atlas_agent.capability.selector import Pick
from atlas_agent.db.models import DescriptionQuestion, DescriptionTest
from atlas_agent.db.session import get_sessionmaker
from atlas_agent.descriptions import CompanyModel, DescriptionJob, DescriptionRunner
from atlas_agent.descriptions.exam import is_right
from atlas_agent.descriptions.material import Answer, Material, Overlay
from atlas_agent.descriptions.model import ModelDesk, ModelNotReady
from atlas_agent.descriptions.repository import Group
from atlas_agent.descriptions.writer import BadWriting, DescriptionWriter
from atlas_agent.errors import Forbidden, NotFound
from atlas_agent.services.model_access import ModelResolver
from atlas_agent.settings import get_settings
from atlas_jobs import NoParams
from httpx import ASGITransport

from tests.fake_uc import AS_USER, TEST_TENANT
from tests.fakes import bind_service_model, text_model

BOARD = SkillCandidate("boards", 3, "做看板时使用，例如：看板、图表")
OTHER = ToolCandidate("mcp:hr:leave", "hr", "人事", "leave", "请假")
WEAK = "用于销售数据处理相关的工作"
CLEAR = "查询销售数据。用户问：销量、客单价、退货率时使用"
WORDS = ("销量", "客单价", "退货率", "客户资料", "登记跟进", "删除客户", "看板", "请假")


def _words(text: str) -> set[str]:
    return {w for w in WORDS if w in text}


class FakeModel:
    def __init__(self) -> None:
        self.problem: str | None = None
        self.broken_after: int | None = None
        self.busy = 0
        self.asked: list[str] = []
        self.written: list[str] = []
        self.suggests: list[str] = [CLEAR]
        self.gate: asyncio.Event | None = None

    async def open(self) -> ModelDesk:
        if self.problem is not None:
            raise ModelNotReady(self.problem)  # type: ignore[arg-type]
        return ModelDesk(self.ask, self.write)  # type: ignore[arg-type]

    async def ask(self, prompt: str) -> str:
        need = re.search(r"<need>\n(.*?)\n</need>", prompt, re.S)
        assert need is not None
        if self.gate is not None:
            await self.gate.wait()
        if self.broken_after is not None and len(self.asked) >= self.broken_after:
            raise RuntimeError("模型不可用")
        if self.busy:
            self.busy -= 1
            raise RuntimeError("模型繁忙")
        self.asked.append(need.group(1))
        rows = [line.split("｜") for line in prompt.splitlines() if re.match(r"[SM]\d+｜", line)]
        wanted = _words(need.group(1))
        picks = [key for key, label, about in rows if wanted & _words(about)]
        return json.dumps({"picks": picks, "sure": False})

    async def write(self, prompt: str) -> str:
        self.written.append(prompt)
        if '{"use"' in prompt:
            use = [f"第 {n} 个月的{WORDS[n % 3]}" for n in range(10)]
            never = [f"第 {n} 张看板" for n in range(10)]
            return json.dumps({"use": use, "not": never}, ensure_ascii=False)
        if '{"1"' in prompt:
            names = re.findall(r"\[(\d+)\] 名称：(\w+)", prompt)
            about = {"find": "客户资料", "log": "登记跟进", "drop": "删除客户"}
            asks = {n: [f"{about[name]}（{i}）" for i in range(4)] for n, name in names}
            return json.dumps(asks, ensure_ascii=False)
        text = self.suggests.pop(0) if len(self.suggests) > 1 else self.suggests[0]
        return json.dumps({"description": text}, ensure_ascii=False)


class FakeCompany:
    async def overlay(self) -> Overlay:
        return Overlay(Candidates(skills=(BOARD,), tools=(OTHER,), purposes={"hr": ""}))


class FakeSources:
    def __init__(self) -> None:
        self.skills = {"sales": _skill(WEAK)}
        self.services: dict[str, list[Material]] = {}

    async def skill(self, slug: str) -> Material:
        if slug == "theirs":
            raise Forbidden("只有能修改它的人才能测试描述")
        if slug not in self.skills:
            raise NotFound("没有这个技能")
        return self.skills[slug]

    async def service(self, name: str) -> list[Material]:
        return self.services[name]


def _skill(description: str) -> Material:
    detail = {"manual": "先看指标口径，再取数", "files": ["scripts/query.py"]}
    return Material("skill", "sales", "sales", "sales", "sales", description, detail=detail)


def _tool(name: str, base: str, scene: str = "") -> Material:
    return Material("tool", f"crm/{name}", "crm", name, "CRM", scene, base, {"params": ["id"]})


def _crm(find: str = "") -> list[Material]:
    tools = [_tool("find", "查一条记录", find), _tool("log", "登记跟进"), _tool("drop", "删除客户")]
    about = Material("service", "crm", "crm", "CRM", "CRM", "客户关系", detail={"tools": ["find"]})
    return [*tools, about]


class World:
    def __init__(self) -> None:
        self.model, self.sources = FakeModel(), FakeSources()
        self.app = create_app()
        self.runner = self.restarted()
        self.app.dependency_overrides[_sources] = lambda: self.sources
        self.http = httpx.AsyncClient(
            transport=ASGITransport(app=self.app),
            base_url="http://test",
            headers={**AS_USER, "X-Tenant-Id": TEST_TENANT},
        )

    def restarted(self) -> DescriptionRunner:
        self.runner = DescriptionRunner(get_sessionmaker(), FakeCompany(), self.model)  # type: ignore[arg-type]
        self.app.state.descriptions = self.runner
        return self.runner

    async def call(self, method: str, path: str, body: Any = None, *, ok: int = 200) -> Any:
        r = await self.http.request(method, f"/v1/descriptions/{path}", json=body)
        assert r.status_code == ok, r.text
        return r.json()

    async def tested(self, path: str) -> Any:
        await self.call("POST", path)
        await self.runner.settle()
        return await self.call("GET", path)


@pytest.fixture
async def world(monkeypatch: pytest.MonkeyPatch) -> AsyncIterator[World]:
    monkeypatch.setattr("atlas_agent.descriptions.exam.AGAIN_AFTER_S", (0, 0, 0))
    w = World()
    yield w
    await w.runner.aclose()
    await w.http.aclose()


async def test_a_weak_skill_gets_a_better_description(world: World) -> None:
    first = await world.call("POST", "skills/sales")
    assert (first["state"], first["progress"]["step"]) == ("queued", "questions")
    await world.runner.settle()
    done = await world.call("GET", "skills/sales")
    assert (done["state"], done["suggestion_state"], done["progress"]) == ("done", "ready", None)
    assert done["score"] == {"total": 20, "wrong": 10, "good": False}
    assert done["suggestion"]["text"] == CLEAR
    assert done["suggestion"]["score"] == {"total": 20, "wrong": 0, "good": True}
    assert [q["should_use"] for q in done["questions"]] == [True] * 10 + [False] * 10
    asked, last = done["questions"][0], done["questions"][-1]
    assert asked["current"] == {"used": False, "right": False, "picked": []}
    assert asked["suggested"] == {"used": True, "right": True, "picked": ["sales"]}
    assert last["current"] == {"used": False, "right": True, "picked": ["boards"]}
    assert len(world.model.asked) == 40

    rewrite = world.model.written[-1]
    shown = [q["text"] for q in done["questions"][:10] if q["text"] in rewrite]
    assert len(shown) == 5, "答错的题只给它看一半"
    assert "先看指标口径" in rewrite and "scripts/query.py" in rewrite


async def test_what_was_tested_is_not_tested_again(world: World) -> None:
    await world.tested("skills/sales")
    asked, written = len(world.model.asked), len(world.model.written)
    assert (await world.tested("skills/sales"))["state"] == "done"
    world.sources.skills["sales"] = _skill(CLEAR)
    adopted = await world.call("POST", "skills/sales")
    assert (adopted["state"], adopted["score"]["wrong"]) == ("done", 0)
    assert adopted["suggestion_state"] == "none"
    assert (len(world.model.asked), len(world.model.written)) == (asked, written)

    world.sources.skills["sales"] = _skill("查销量")
    world.model.suggests = ["查销量和客单价"]
    edited = await world.tested("skills/sales")
    assert edited["score"]["wrong"] == 6, "同一批题，只有问销量的选对"
    assert sum('{"use"' in p for p in world.model.written) == 1


async def test_it_says_so_when_nothing_better_was_written(world: World) -> None:
    world.model.suggests = ["还是处理销售数据", "换一种说法处理销售数据"]
    done = await world.tested("skills/sales")
    assert (done["suggestion_state"], done["suggestion"]) == ("no_better", None)
    again = world.model.written[-1]
    assert "上一次写的是：\n还是处理销售数据" in again
    assert len(world.model.asked) == 60


async def test_tools_of_a_service_share_their_questions(world: World) -> None:
    world.sources.services["crm"] = _crm()
    world.model.suggests = ["用户要看客户资料时使用"]
    done = await world.tested("services/crm")
    assert {t["name"]: t["score"]["wrong"] for t in done["tools"]} == {
        "find": 4,
        "log": 0,
        "drop": 0,
    }
    assert done["tools"][0]["questions"] is None
    find = await world.call("GET", done["tools"][0]["id"])
    assert find["suggestion"]["text"] == "用户要看客户资料时使用"
    assert find["suggestion"]["score"]["wrong"] == 0
    borrowed = [q["text"] for q in find["questions"] if not q["should_use"]]
    assert len(borrowed) == 4 and {t[:4] for t in borrowed} == {"登记跟进", "删除客户"}
    own = [f"{w}（{i}）" for w in ("客户资料", "登记跟进", "删除客户") for i in range(4)]
    first = world.model.asked[:12]
    assert sorted(first) == sorted(own), "一道题只问一次，几个工具一起记分"
    assert done["service"]["name"] == "CRM"
    assert sum('{"1"' in p for p in world.model.written) == 1


async def test_a_changed_tool_reuses_the_questions_of_the_others(world: World) -> None:
    world.sources.services["crm"] = _crm()
    await world.tested("services/crm")
    world.model.asked.clear()
    world.sources.services["crm"] = _crm("客户资料")[:2]
    done = await world.tested("services/crm")
    assert {t["name"]: (t["state"], t["score"]["wrong"]) for t in done["tools"]} == {
        "find": ("done", 0),
        "log": ("done", 0),
    }
    assert len(world.model.asked) == 8, "只问和改过的那个工具有关的"


def test_picking_the_whole_service_does_not_steal_from_a_sibling() -> None:
    tools = tuple(one.tool() for one in _crm()[:3])
    whole, alone = Pick("CRM", "", tools=tools, whole=True), Pick("find", "", tools=tools[:1])
    log, about = _crm()[1], _crm()[3]

    def right(material: Material, picks: Sequence[Pick], origin: str) -> bool:
        question = DescriptionQuestion(text="找客户", should_use=False, origin=origin)
        return is_right(question, material.grade(picks))

    assert right(log, [whole], "sibling") and not right(log, [whole], "user")
    assert not right(_crm()[0], [alone, whole], "sibling")
    assert about.grade([whole]).used and about.grade([alone]).used
    assert about.grade([]) == Answer(False)


async def test_no_model_is_said_and_tried_again_on_the_next_visit(world: World) -> None:
    world.model.problem = "not_configured"
    told = await world.tested("skills/sales")
    assert (told["state"], told["problem"]["code"]) == ("unavailable", "not_configured")
    assert "技能和工具筛选" in told["problem"]["message"]
    world.model.problem = None
    assert (await world.tested("skills/sales"))["state"] == "done"


async def test_a_broken_model_keeps_what_was_answered(world: World) -> None:
    world.model.broken_after = 14
    stopped = await world.tested("skills/sales")
    assert (stopped["state"], stopped["problem"]["code"]) == ("unavailable", "unavailable")
    assert sum(q["current"] is not None for q in stopped["questions"]) == 14
    world.model.broken_after = None
    world.model.asked.clear()
    assert (await world.tested("skills/sales"))["suggestion_state"] == "ready"
    assert len(world.model.asked) == 6 + 20


async def test_a_busy_model_is_asked_again_until_it_answers(world: World) -> None:
    world.model.busy = 30
    done = await world.tested("skills/sales")
    assert (done["state"], done["suggestion_state"]) == ("done", "ready")


async def test_writing_waits_for_a_busy_model(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("atlas_agent.descriptions.model.AGAIN_AFTER_S", (0, 0, 0))
    await bind_service_model("capability_select", "claude-haiku-4-5")
    busy = [True, True, True, False]

    def build(*_a: Any, **_kw: Any) -> Any:
        if busy.pop(0):
            raise RuntimeError("模型繁忙")
        return text_model("写好了")

    desk = await CompanyModel(get_settings(), build).open()
    assert await desk.write("写一段") == "写好了"


async def test_another_instance_goes_on_after_a_restart(world: World) -> None:
    world.model.gate = asyncio.Event()
    await world.call("POST", "skills/sales")
    while not any('{"use"' in p for p in world.model.written):
        await asyncio.sleep(0)
    await asyncio.sleep(0.05)
    await world.runner.aclose()
    [row] = mock_pg.rows("description_test")
    assert (row["state"], row["claimed_at"]) == ("queued", None)
    world.model.gate = None
    runner = world.restarted()
    await DescriptionJob(runner).execute(None, NoParams())  # type: ignore[arg-type]
    await runner.settle()
    done = await world.call("GET", "skills/sales")
    assert done["suggestion_state"] == "ready"
    assert sum('{"use"' in p for p in world.model.written) == 1


async def test_what_another_instance_is_doing_is_left_alone(world: World) -> None:
    from atlas_base import utcnow
    from sqlalchemy import update

    world.model.problem = "unavailable"
    await world.tested("skills/sales")
    async with get_sessionmaker()() as session:
        await session.execute(update(DescriptionTest).values(state="running", claimed_at=utcnow()))
        await session.commit()
    world.model.problem = None
    await world.runner.run(Group("skill", "sales"))
    assert world.model.asked == []


async def test_the_author_corrects_the_questions(world: World) -> None:
    done = await world.tested("skills/sales")
    path, wrong = done["id"], done["questions"][-1]
    dismissed = await world.call("DELETE", f"{path}/suggestion")
    assert (dismissed["suggestion_state"], dismissed["suggestion"]) == ("dismissed", None)
    world.model.asked.clear()
    changes = [{"id": wrong["id"], "should_use": True}, {"text": " 华东区的 退货率 "}]
    await world.call("PUT", f"{path}/questions", {"questions": changes})
    world.model.suggests = [f"{CLEAR}，也用于看板"]
    await world.call("POST", f"{path}/suggestion")
    await world.runner.settle()
    after = await world.call("GET", path)
    assert after["score"] == {"total": 21, "wrong": 12, "good": False}
    assert after["questions"][-1]["text"] == "华东区的 退货率"
    assert world.model.asked[0] == "华东区的 退货率" and len(world.model.asked) == 1 + 21
    assert after["suggestion"]["score"]["wrong"] == 9

    world.sources.skills["sales"] = _skill("下一版：销量、客单价、退货率、看板")
    later = await world.tested("skills/sales")
    assert len(later["questions"]) == 21 and later["questions"][19]["should_use"] is True


async def test_lists_say_which_ones_to_improve(world: World) -> None:
    world.sources.services["crm"] = _crm()
    world.model.suggests = ["用户要看客户资料时使用", CLEAR]
    assert await world.call("GET", "weak") == {"skills": [], "services": {}}
    await world.tested("services/crm")
    await world.tested("skills/sales")
    assert await world.call("GET", "weak") == {"skills": ["sales"], "services": {"crm": 2}}
    world.sources.skills["sales"] = _skill(CLEAR)
    await world.call("POST", "skills/sales")
    assert (await world.call("GET", "weak"))["skills"] == []


async def test_bad_questions_are_refused(world: World) -> None:
    done = await world.tested("skills/sales")
    path = f"{done['id']}/questions"
    await world.call("PUT", path, {"questions": [{"text": "  "}]}, ok=422)
    gone = {"questions": [{"id": str(uuid4()), "should_use": True}]}
    await world.call("PUT", path, gone, ok=404)
    many = {"questions": [{"text": f"问题 {n}"} for n in range(21)]}
    assert "40" in (await world.call("PUT", path, many, ok=400))["message"]


async def test_only_those_who_can_edit_it_see_the_result(world: World) -> None:
    await world.call("POST", "skills/theirs", ok=403)
    await world.call("GET", "skills/nothing", ok=404)
    await world.call("GET", str(uuid4()), ok=404)
    done = await world.tested("skills/sales")
    del world.sources.skills["sales"]
    await world.call("POST", f"{done['id']}/suggestion", ok=404)


async def test_the_writer_asks_once_more_and_never_goes_over_the_limit() -> None:
    answers = ["我不会", json.dumps({"description": "查销量。" + "长" * 400})]

    async def write(_prompt: str) -> str:
        return answers.pop(0)

    assert await DescriptionWriter(write).rewrite(_skill(WEAK), [], []) == "查销量。"

    async def useless(_prompt: str) -> str:
        return '{"use": ["只有一题"], "not": []}'

    with pytest.raises(BadWriting):
        await DescriptionWriter(useless).questions(_skill(WEAK), [])


async def test_the_model_is_the_one_used_in_conversations(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = get_settings()
    model = CompanyModel(
        settings, lambda _spec, _entry, endpoint, **_kw: text_model(f"回答 {endpoint.api_key}")
    )
    with pytest.raises(ModelNotReady) as missing:
        await model.open()
    assert missing.value.problem == "not_configured"
    await bind_service_model("capability_select", "claude-haiku-4-5")
    desk = await model.open()
    assert await desk.ask("选一个") == await desk.write("写一段") == "回答 sk-test"

    async def nothing(*_a: Any) -> None:
        return None

    monkeypatch.setattr(ModelResolver, "for_purpose", nothing)
    with pytest.raises(ModelNotReady) as unusable:
        await model.open()
    assert unusable.value.problem == "unavailable"
