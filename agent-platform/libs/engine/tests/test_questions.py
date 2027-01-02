from __future__ import annotations

from typing import Any

import pytest
from atlas_engine.contracts.events import EventType
from atlas_engine.kernel.loop import End
from atlas_engine.kernel.tools.questions import (
    ALL_SKIPPED_RESULT,
    NO_GATE_RESULT,
    SUMMARY_INSTRUCTION,
    resolve_answers,
)
from atlas_engine.kernel.tools.takeover import (
    DECLINED,
    EXPIRED,
    HANDED_BACK,
    LOGIN_NOT_SAVED,
    NO_GATE,
    TakeoverResult,
)
from harness import FakeSandbox, Rig, Say, Script, asks, call

QUESTIONS: list[dict[str, Any]] = [
    {
        "question": "你要做哪类工作流？",
        "header": "业务场景",
        "options": [
            {"label": "审批流", "description": "多级审批，最常见", "recommended": True},
            {"label": "工单流转", "description": "受理、派单、处理、回访"},
            {"label": "数据处理管道", "description": "采集、清洗、入库"},
        ],
    },
    {
        "question": "需要哪些流程能力？",
        "header": "关键能力",
        "multi_select": True,
        "options": [{"label": name, "description": ""} for name in ("条件分支", "并行", "催办")],
    },
]
LOGIN = {
    "reason": "要登录才能查订单，请在画面里登录，登录完点交还。",
    "url": "https://shop.example/",
}


def asking(questions: Any = QUESTIONS, **about: Any) -> Rig:
    steps = asks(call("q", "ask_user_question", questions=questions))
    return Rig(Script(steps, Say("好的。")), **about)


async def answered(**outcome: Any) -> tuple[Rig, str]:
    rig = await asking(mode="manual").run()
    rig.decide("q", **outcome)
    await rig.run()
    assert rig.end is End.FINISHED and rig.outcomes() == {"q": "done"}
    return rig, rig.results()["q"][1]


@pytest.mark.parametrize("mode", ["plan", "manual", "auto"])
async def test_asking_waits_in_every_mode(mode: Any) -> None:
    rig = await asking(mode=mode).run()
    assert rig.end is End.SUSPENDED
    [asked], [shown] = rig.gate.asked, rig.of(EventType.APPROVAL_REQUIRED)
    assert (asked["kind"], asked["source"]) == ("question", "ask_user")
    assert [item["header"] for item in asked["args"]["questions"]] == ["业务场景", "关键能力"]
    assert shown["tool_call_id"] == "q" and shown["approval_kind"] == "question"
    assert shown["args"]["questions"][0]["options"][0]["recommended"] is True


async def test_questions_that_make_no_sense_go_back_to_the_model() -> None:
    both = [{"label": label, "description": "", "recommended": True} for label in "AB"]
    rig = await asking([{"question": "选哪个？", "header": "x", "options": both}]).run()
    assert rig.end is End.FINISHED and not rig.gate.asked
    assert rig.outcomes() == {"q": "not_run"}


async def test_with_nobody_there_it_goes_on_with_its_own_choice() -> None:
    rig = asking()
    rig.caps["approvals"] = None
    await rig.run()
    assert rig.end is End.FINISHED and rig.results()["q"][1] == NO_GATE_RESULT


async def test_it_can_only_ask_when_allowed_to() -> None:
    rig = asking()
    rig.spec["tool_names"] = ()
    await rig.run()
    assert "ask_user_question" not in {tool.name for tool in rig.model.requests[0].tools}
    assert not rig.gate.asked


async def test_answers_reach_the_model_and_the_card() -> None:
    answers = [
        {"selected": ["工单流转"], "other": None, "by": "user"},
        {"selected": ["条件分支", "并行"], "other": "还要能回退", "by": "user"},
    ]
    rig, said = await answered(status="approved", answers=answers)
    assert said.splitlines() == [
        "用户的回答：",
        "1. 业务场景（你要做哪类工作流？）→ 工单流转",
        "2. 关键能力（需要哪些流程能力？）→ 条件分支、并行、其他：「还要能回退」",
        SUMMARY_INSTRUCTION,
    ]
    [card] = rig.of(EventType.QUESTION_ANSWERED)
    assert card["tool_call_id"] == "q" and card["answers"][0]["selected"] == ["工单流转"]
    assert [item["header"] for item in card["answers"]] == ["业务场景", "关键能力"]


async def test_skipping_or_not_answering_leaves_it_to_the_model() -> None:
    skipped = [{"selected": [], "other": None, "by": "skipped"}] * 2
    assert (await answered(status="approved", answers=skipped))[1] == ALL_SKIPPED_RESULT
    said = (await answered(status="approved"))[1]
    assert "→ 审批流（用户没有逐题作答，按你的推荐）" in said
    assert "→ 用户没有回答，交给你决定" in said


async def test_an_answer_in_their_own_words_is_not_a_refusal() -> None:
    rig, said = await answered(status="rejected", feedback="我要的是流程图编辑器")
    assert said == "用户没有按选项回答，原话：「我要的是流程图编辑器」。按用户的原话理解需求。"
    [card] = rig.of(EventType.QUESTION_ANSWERED)
    assert card["answers"] == [] and card["feedback"] == "我要的是流程图编辑器"


def test_answers_are_filled_in_from_the_questions() -> None:
    given = resolve_answers(QUESTIONS, [{"selected": ["审批流"]}, {"other": "回退"}])
    assert given[1] == {"selected": [], "other": "回退", "by": "user"}
    empty = resolve_answers(QUESTIONS, [{}, {"selected": [], "other": "  "}])
    assert [item["by"] for item in empty] == ["skipped", "skipped"]
    assert resolve_answers(QUESTIONS, None) == [
        {"selected": ["审批流"], "other": None, "by": "recommended"},
        {"selected": [], "other": None, "by": "skipped"},
    ]


@pytest.mark.parametrize(
    "answers",
    [
        pytest.param([{"selected": ["审批流"]}], id="条数和问题对不上"),
        pytest.param([{"selected": ["流程图"]}, {}], id="选项不存在"),
        pytest.param([{"selected": ["审批流", "工单流转"]}, {}], id="单选题选了两个"),
        pytest.param([{"selected": ["审批流"], "other": "也要工单"}, {}], id="单选题又选又填"),
        pytest.param([{}, {"selected": ["并行", "并行"]}], id="选项重复"),
        pytest.param([{}, {"other": "长" * 501}], id="其他太长"),
    ],
)
def test_answers_that_do_not_fit_are_refused(answers: list[dict[str, Any]]) -> None:
    with pytest.raises(ValueError):
        resolve_answers(QUESTIONS, answers)


def handing_over(args: Any = LOGIN, **about: Any) -> Rig:
    steps = asks(call("t", "request_takeover", **args))
    rig = Rig(Script(steps, Say("好")), **{"sandbox": FakeSandbox(), **about})
    rig.spec["browser"] = True
    return rig


async def handed_back(**outcome: Any) -> tuple[Rig, str]:
    rig = await handing_over().run()
    rig.decide("t", **outcome)
    await rig.run()
    assert rig.end is End.FINISHED
    return rig, rig.results()["t"][1]


async def test_asking_someone_to_take_the_browser_over() -> None:
    rig = await handing_over().run()
    assert rig.end is End.SUSPENDED
    [asked], [shown] = rig.gate.asked, rig.of(EventType.APPROVAL_REQUIRED)
    assert (asked["kind"], asked["source"]) == ("takeover", "browser")
    assert asked["args"] == shown["args"] == LOGIN and asked["reason"] == LOGIN["reason"]


async def test_only_web_addresses_can_be_handed_over() -> None:
    rig = await handing_over({"reason": "登录", "url": "file:///etc/hosts"}).run()
    assert rig.end is End.FINISHED and not rig.gate.asked


async def test_handing_over_needs_a_browser_a_sandbox_and_someone_there() -> None:
    nobody = handing_over()
    nobody.caps["approvals"] = None
    assert (await nobody.run()).results()["t"][1] == NO_GATE
    blind, bare = handing_over(), handing_over(sandbox=None)
    blind.spec["browser"] = False
    for rig in (blind, bare):
        await rig.run()
        assert "request_takeover" not in {tool.name for tool in rig.model.requests[0].tools}


async def test_what_the_person_did_is_told_to_the_model() -> None:
    login = {"saved": True, "sites": ["shop.example"]}
    rig, said = await handed_back(status="approved", feedback="登录好了", login=login)
    assert said.startswith(HANDED_BACK) and "「登录好了」" in said and LOGIN_NOT_SAVED not in said
    [settled] = rig.of(EventType.TAKEOVER_SETTLED)
    assert settled["decision"] == "approved" and settled["login"] == login
    not_saved = {"saved": False, "sites": []}
    assert LOGIN_NOT_SAVED in (await handed_back(status="approved", login=not_saved))[1]
    declined = (await handed_back(status="rejected", feedback="不想登录"))[1]
    assert declined == DECLINED.format(why="，原因：「不想登录」")
    assert (await handed_back(status="expired"))[1] == EXPIRED
    broken, failed = TakeoverResult.of({"status": "failed"})
    assert failed and "故障" in broken
