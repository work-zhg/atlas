from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from typing import Any

import pytest
from atlas_agent.capability import (
    Candidates,
    CapabilitySelector,
    Fixed,
    LoadedSet,
    LoadedSkill,
    PoolLimits,
    SegmentPool,
    SkillCandidate,
    ToolCandidate,
    recently_used,
)
from atlas_agent.capability.keywords import KeywordIndex, terms_of
from atlas_engine.contracts import SkillRef
from atlas_engine.contracts.messages import StoredMessage

ALWAYS_SELECT = PoolLimits(over_skills=0, over_tools=0, over_tokens=0)


def _tool(server: str, name: str, about: str = "", tokens: int = 100) -> ToolCandidate:
    titles = {"crm": "CRM", "jira": "Jira"}
    return ToolCandidate(
        f"mcp:{server}:{name}", server, titles.get(server, server), name, about, tokens
    )


REPORT = SkillCandidate(
    "report-dashboards",
    3,
    "用数据集取数、做图表和看板，例如每月销售额",
    title="报表看板",
    tools=(_tool("report-dashboards", "create"), _tool("report-dashboards", "query")),
    service="report-dashboards",
)
ALERT = SkillCandidate(
    "business-alerts",
    2,
    "指标超过或低于某个数时发通知",
    title="业务告警",
    tools=(_tool("business-alerts", "save_rule"),),
    service="business-alerts",
)
ORDERS = _tool("crm", "query_orders", "查询订单，能按客户和时间筛选")
CUSTOMERS = _tool("crm", "query_customers", "查询客户资料")
ISSUE = _tool("jira", "create_issue", "新建一个缺陷单")
CANDIDATES = Candidates(
    skills=(ALERT, REPORT),
    tools=(CUSTOMERS, ORDERS, ISSUE),
    purposes={"crm": "客户和订单", "jira": "缺陷跟踪"},
    fixed=Fixed(
        skills=("wiki",), tools=("mcp:wiki:read",), tokens=200, about=("wiki：查企业文件",)
    ),
)


class FakeShelf:
    def __init__(self, *, broken: Sequence[str] = (), body: str | None = "# 步骤") -> None:
        self.placed: list[tuple[str, int]] = []
        self._broken = broken
        self._body = body

    async def place(self, skills: Sequence[tuple[str, int]]) -> dict[str, SkillRef]:
        self.placed.extend(skills)
        return {
            slug: SkillRef(slug, f"{slug} 的介绍", f"/data/skills/{slug}/{version}/SKILL.md")
            for slug, version in skills
            if slug not in self._broken
        }

    async def body(self, ref: SkillRef) -> str | None:
        return self._body


class FakeModel:
    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.prompts: list[str] = []

    async def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        answer = self.answers.pop(0) if self.answers else {"picks": [], "sure": False}
        if isinstance(answer, BaseException):
            raise answer
        return answer if isinstance(answer, str) else json.dumps(answer)


def _selector(model: Any, timeout_s: float = 3.0) -> CapabilitySelector:
    return CapabilitySelector(
        model, timeout_s=timeout_s, agent_name="通用助手", agent_about="什么都能问"
    )


async def _pool(
    model: Any = None,
    *,
    candidates: Candidates = CANDIDATES,
    loaded: LoadedSet | None = None,
    limits: PoolLimits = ALWAYS_SELECT,
    shelf: FakeShelf | None = None,
    used: Sequence[str] = (),
) -> SegmentPool:
    pool = SegmentPool(
        candidates,
        loaded or LoadedSet(),
        selector=_selector(model or FakeModel()),
        shelf=shelf or FakeShelf(),
        limits=limits,
        used=used,
    )
    await pool.restore()
    return pool


def test_chinese_is_split_into_pairs_and_common_words_are_dropped() -> None:
    assert terms_of("帮我查询 CRM 订单") == ["我查", "查询", "crm", "订单"]
    assert terms_of("一个") == []


def test_keywords_find_the_right_row_and_admit_when_nothing_fits() -> None:
    index = KeywordIndex([(ORDERS.name, ORDERS.about), (ISSUE.name, ISSUE.about)])
    assert index.top("查询一下最近的订单", 3) == [0]
    assert index.top("把这段话改得正式一点", 3) == []
    assert index.top("", 3) == []
    assert KeywordIndex([]).top("订单", 3) == []


async def test_the_selector_sees_the_directory_first_and_only_known_numbers_count() -> None:
    model = FakeModel({"picks": ["S2", "M3", "M99", "S2"], "sure": False})
    choice = await _selector(model).choose(
        "做一张每月销售额的报表，数据从 CRM 取", CANDIDATES, owned=("wiki：查企业文件",)
    )
    assert [p.label for p in choice.picks] == [
        "report-dashboards（报表看板）",
        "CRM · query_orders",
    ]
    assert choice.via == "model"
    prompt = model.prompts[0]
    assert "S1｜business-alerts（业务告警）｜指标超过或低于某个数时发通知" in prompt
    assert "M1｜CRM（整个服务，2 个工具）｜客户和订单" in prompt
    assert "M4｜Jira · create_issue｜新建一个缺陷单" in prompt
    assert prompt.index("S1｜") < prompt.index("wiki：查企业文件") < prompt.index("<need>")


async def test_picking_nothing_is_an_answer_not_a_failure() -> None:
    choice = await _selector(FakeModel('好的：{"picks": [], "sure": false}')).choose(
        "把这段话改得正式一点", CANDIDATES
    )
    assert choice.picks == () and choice.via == "model"


@pytest.mark.parametrize(
    "answer",
    [RuntimeError("模型不可用"), "我觉得应该选报表", '{"skills": []}', "{坏的 JSON}"],
)
async def test_keywords_take_over_when_the_model_fails(answer: Any) -> None:
    choice = await _selector(FakeModel(answer)).choose("查询订单", CANDIDATES)
    assert choice.via == "keyword"
    assert [t.called for p in choice.picks for t in p.tools] == ["crm__query_orders"]


async def test_keywords_take_over_when_the_model_is_slow() -> None:
    async def slow(prompt: str) -> str:
        await asyncio.sleep(5)
        return ""

    choice = await _selector(slow, timeout_s=0.01).choose("查询订单", CANDIDATES)
    assert choice.via == "keyword" and len(choice.picks) == 1


async def test_very_many_candidates_are_narrowed_before_asking() -> None:
    many = tuple(_tool("big", f"op{i}", f"处理第{i}类事务") for i in range(400))
    model = FakeModel({"picks": [], "sure": False})
    await _selector(model).choose("查询订单", Candidates(tools=(*many, ORDERS)))
    rows = [line for line in model.prompts[0].splitlines() if line.startswith("M")]
    assert len(rows) <= 51 and any("query_orders" in row for row in rows)


async def test_a_handful_goes_in_without_asking_a_model() -> None:
    model = FakeModel()
    shelf = FakeShelf()
    pool = await _pool(model, limits=PoolLimits(), shelf=shelf)
    assert pool.everything and not pool.wants_selection and pool.size == 0
    assert not any(pool.hidden(t.called) for t in CANDIDATES.all_tools)
    assert shelf.placed == [("business-alerts", 2), ("report-dashboards", 3)]
    assert "report-dashboards 的介绍" in pool.prompt() and "还能加载" not in pool.prompt()
    assert model.prompts == []


async def test_first_question_loads_what_was_picked() -> None:
    pool = await _pool(FakeModel({"picks": ["S2", "M3"], "sure": False}))
    assert pool.wants_selection and pool.size == 5
    assert pool.hidden("report-dashboards__create") and pool.hidden("crm__query_orders")
    assert not pool.hidden("read_file")

    found = await pool.select("做一张每月销售额的报表，数据从 CRM 取")
    assert found.event == {
        "via": "model",
        "skills": [{"slug": "report-dashboards", "title": "报表看板", "version": 3, "tools": 2}],
        "mcp": [{"server": "crm", "title": "CRM", "tools": 1}],
        "loaded": {
            "tries": 0,
            "skills": [{"slug": "report-dashboards", "version": 3, "body": False}],
            "tools": ["mcp:crm:query_orders"],
        },
    }
    assert not pool.hidden("report-dashboards__create")
    assert not pool.hidden("crm__query_orders")
    assert pool.hidden("crm__query_customers") and pool.hidden("business-alerts__save_rule")
    assert not pool.wants_selection and pool.opened() == []
    prompt = pool.prompt()
    assert prompt.index("- crm__query_orders（CRM）：查询订单") < prompt.index(
        "report-dashboards 的介绍"
    )
    assert "/data/skills/report-dashboards/3/SKILL.md" in prompt


async def test_one_sure_skill_brings_its_text_along() -> None:
    pool = await _pool(FakeModel({"picks": ["S2"], "sure": True}))
    found = await pool.select("做一张报表")
    assert found.event["loaded"]["skills"][0]["body"] is True
    assert pool.opened() == [{"slug": "report-dashboards", "version": 3}]
    assert "# 步骤" in pool.prompt()

    later = await _pool(loaded=LoadedSet.parse(found.event["loaded"]))
    assert "# 步骤" in later.prompt() and later.opened() == []


async def test_a_long_text_stays_out() -> None:
    pool = await _pool(
        FakeModel({"picks": ["S2"], "sure": True}), shelf=FakeShelf(body="长" * 20_000)
    )
    found = await pool.select("做一张报表")
    assert found.event["loaded"]["skills"][0]["body"] is False and pool.opened() == []


async def test_small_talk_is_tried_three_times_then_left_alone() -> None:
    loaded = LoadedSet()
    for tries in (1, 2, 3):
        pool = await _pool(FakeModel(), loaded=loaded)
        assert pool.wants_selection
        found = await pool.select("你好")
        assert found.event["skills"] == [] and found.event["loaded"]["tries"] == tries
        loaded = LoadedSet.parse(found.event["loaded"])
    assert not (await _pool(loaded=loaded)).wants_selection


async def test_loaded_ones_come_back_in_the_same_version() -> None:
    shelf = FakeShelf()
    loaded = LoadedSet(skills=(LoadedSkill("business-alerts", 2),), tools=("mcp:crm:query_orders",))
    pool = await _pool(loaded=loaded, shelf=shelf)
    assert shelf.placed == [("business-alerts", 2)]
    assert not pool.hidden("business-alerts__save_rule") and not pool.hidden("crm__query_orders")
    assert "用不了" not in pool.prompt()


async def test_withdrawn_ones_are_named_so_the_model_stops_using_them() -> None:
    loaded = LoadedSet(
        skills=(LoadedSkill("old-skill", 1), LoadedSkill("wiki", 1)), tools=("mcp:erp:pay",)
    )
    pool = await _pool(loaded=loaded)
    assert "不要再调用：old-skill、erp__pay" in pool.prompt()
    assert pool.wants_selection


async def test_search_mid_chat_loads_and_explains() -> None:
    model = FakeModel({"picks": ["S1"], "sure": True})
    pool = await _pool(model, loaded=LoadedSet(tools=("mcp:crm:query_orders",)))
    before = pool.prompt()
    found = await pool.search("销售额低于 10 万时通知我")
    assert "技能 business-alerts" in found.text and "business-alerts__save_rule" in found.text
    assert "/data/skills/business-alerts/2/SKILL.md" in found.text
    assert found.event["loaded"]["tools"] == ["mcp:crm:query_orders"]
    assert not pool.hidden("business-alerts__save_rule")
    assert pool.prompt() == before
    assert "crm__query_orders" in model.prompts[0].split("不要再选：")[1]

    again = await pool.search("  销售额低于 10 万时通知我 ")
    assert again is found and len(model.prompts) == 1


async def test_search_by_name_skips_the_model() -> None:
    model = FakeModel()
    pool = await _pool(model)
    found = await pool.search("select: crm__query_orders，report-dashboards, nope")
    assert found.event["via"] == "name" and model.prompts == []
    assert not pool.hidden("crm__query_orders") and not pool.hidden("report-dashboards__query")
    again = await pool.search("select:crm__query_orders")
    assert "已经加载过，直接用：crm__query_orders" in again.text
    whole = await pool.search("select:crm")
    assert whole.event["mcp"] == [{"server": "crm", "title": "CRM", "tools": 1}]


async def test_nothing_found_is_said_plainly() -> None:
    found = await (await _pool()).search("帮我订一张机票")
    assert "没有找到合适的" in found.text
    assert found.event["skills"] == [] and found.event["mcp"] == []


async def test_calling_before_loading_loads_and_asks_to_call_again() -> None:
    pool = await _pool()
    found = await pool.claim("crm__query_orders")
    assert "没有执行" in found.text and "再调用一次" in found.text
    assert not pool.hidden("crm__query_orders")
    await pool.claim("business-alerts__save_rule")
    assert not pool.hidden("business-alerts__save_rule")


async def test_a_skill_that_cannot_be_copied_is_left_out() -> None:
    pool = await _pool(
        FakeModel({"picks": ["S2", "M3"], "sure": True}),
        shelf=FakeShelf(broken=["report-dashboards"]),
    )
    found = await pool.select("做报表")
    assert found.event["skills"] == [] and found.event["loaded"]["tools"] == [
        "mcp:crm:query_orders"
    ]
    assert pool.hidden("report-dashboards__create")
    assert "现在用不了" in (await pool.claim("report-dashboards__create")).text


async def test_one_selection_stays_within_its_budget() -> None:
    big = tuple(_tool("big", f"op{i}", tokens=3000) for i in range(12))
    pool = await _pool(
        FakeModel({"picks": [f"M{i}" for i in range(1, 13)], "sure": False}),
        candidates=Candidates(tools=big),
    )
    found = await pool.select("全都要")
    assert found.event["mcp"][0]["tools"] == 3

    small = tuple(_tool("big", f"op{i:02}") for i in range(12))
    pool = await _pool(
        FakeModel({"picks": [f"M{i}" for i in range(1, 13)], "sure": False}),
        candidates=Candidates(tools=small),
    )
    assert (await pool.select("全都要")).event["mcp"][0]["tools"] == 10


async def test_least_recently_used_ones_make_room() -> None:
    limits = PoolLimits(over_skills=0, over_tools=0, over_tokens=0, context_tools=4)
    loaded = LoadedSet(
        tools=("mcp:crm:query_orders", "mcp:crm:query_customers", "mcp:jira:create_issue")
    )
    pool = await _pool(
        loaded=loaded, limits=limits, used=("crm__query_customers", "crm__query_orders")
    )
    assert not pool.hidden("jira__create_issue")
    pool.touch("jira__create_issue")
    found = await pool.search("select:business-alerts")
    assert found.event["loaded"]["tools"] == ["mcp:crm:query_orders", "mcp:jira:create_issue"]
    assert pool.hidden("crm__query_customers") and not pool.hidden("business-alerts__save_rule")


def test_recent_use_is_read_from_the_history() -> None:
    def call(name: str, **args: Any) -> StoredMessage:
        block = {"type": "tool_use", "id": "1", "name": name, "input": args}
        return StoredMessage("assistant", "chat", [block])

    history = [
        call("crm__query_orders"),
        call("read_file", file_path="/data/skills/report-dashboards/3/SKILL.md"),
        call("crm__query_orders"),
    ]
    assert recently_used(history) == ("read_file", "report-dashboards", "crm__query_orders")


def test_the_directory_gets_shorter_as_it_grows() -> None:
    text = CANDIDATES.directory()
    assert "- business-alerts（业务告警）：指标超过或低于某个数时发通知" in text
    assert "- jira__create_issue（Jira）：新建一个缺陷单" in text

    skills = tuple(SkillCandidate(f"s{i}", 1, "很长的介绍") for i in range(101))
    tools = tuple(_tool("crm", f"op{i}", "做事") for i in range(101))
    big = Candidates(skills=skills, tools=tools, purposes={"crm": "客户和订单"}).directory()
    assert "- s7\n" in big and "很长的介绍" not in big
    assert "- crm（CRM，101 个工具）：客户和订单" in big and "op7" not in big
    assert Candidates().directory() == ""


def test_loaded_state_survives_a_round_trip() -> None:
    loaded = LoadedSet(2, (LoadedSkill("a", 1, True),), ("mcp:x:y",))
    assert LoadedSet.parse(json.loads(json.dumps(loaded.dump()))) == loaded
    assert LoadedSet.parse(None) == LoadedSet()
