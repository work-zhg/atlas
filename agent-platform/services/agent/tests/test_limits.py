from __future__ import annotations

import asyncio
from typing import Any
from uuid import UUID

import pytest
from atlas_engine.contracts import (
    MODEL_QUOTA,
    SYSTEM_BUSY,
    EngineError,
    LimitExceeded,
    ModelEmptyResponse,
    ModelOutputTruncated,
    ModelRateLimited,
    ModelRefused,
    ModelUnavailable,
    classify,
)
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import AgentSpec, LimitSpec, ModelSpec, SubAgentSpec
from atlas_engine.kernel.middleware.limits import (
    CIRCUIT_THRESHOLD,
    RunBudgetMiddleware,
    ToolGovernorMiddleware,
)
from langchain_core.messages import AIMessageChunk, ToolMessage

from tests.graphs import run_agent as run

from .fakes import Spawner, TurnModel, raising_model, text_model, tool_call_chunk

RUN_ID = UUID("99999999-9999-9999-9999-999999999999")


def _spec(**limits: Any) -> AgentSpec:
    return AgentSpec(
        slug="bounded",
        name="受限",
        system_prompt="p",
        model=ModelSpec(model="claude-sonnet-5"),
        tool_names=("write_todos",),
        limits=LimitSpec(timeout_s=30, **limits),
    )


def _looping_model() -> TurnModel:
    return TurnModel(
        scripts=[[tool_call_chunk("write_todos", '{"todos":[]}', f"c{i}")] for i in range(50)]
    )


async def test_step_limit_stops_a_runaway_agent() -> None:
    events = [
        e
        async for e in run(
            _spec(max_steps=3),
            run_id=RUN_ID,
            model=_looping_model(),
            input_content="开始",
        )
    ]
    failed = next(e for e in events if e.type is EventType.RUN_FAILED)
    assert failed.data["error_kind"] == LimitExceeded.kind
    assert failed.data["max_steps"] == 3


async def test_step_limit_not_hit_on_normal_run() -> None:
    events = [
        e
        async for e in run(
            _spec(max_steps=40),
            run_id=RUN_ID,
            model=text_model("直接回答"),
            input_content="你好",
        )
    ]
    assert events[-1].type is EventType.RUN_FINISHED


async def test_step_middleware_counts_model_calls() -> None:
    middleware = RunBudgetMiddleware(max_steps=2)
    await middleware.abefore_model({})
    await middleware.abefore_model({})
    assert middleware.steps_used == 2
    with pytest.raises(LimitExceeded):
        await middleware.abefore_model({})


async def test_each_step_is_reported_for_the_run_record() -> None:
    model = TurnModel(
        scripts=[[tool_call_chunk("write_todos", '{"todos":[]}', "c1")], [AIMessageChunk("好了")]]
    )
    events = [e async for e in run(_spec(), run_id=RUN_ID, model=model, input_content="开始")]
    usage = next(e for e in events if e.type is EventType.USAGE_UPDATED)
    assert usage.data["steps"] == 2 == model.call_count


def _step_warned(messages: list[Any]) -> bool:
    return 'name="step_budget"' in str(messages[-1].content)


async def test_steps_near_the_limit_tell_the_model_to_wrap_up() -> None:
    model = _looping_model()
    _ = [e async for e in run(_spec(max_steps=5), run_id=RUN_ID, model=model, input_content="开始")]
    assert [_step_warned(m) for m in model.seen] == [False, False, False, True, True]
    assert "4/5 步" in str(model.seen[3][-1].content)


def _usage(uncached: int, *, cached: int = 0) -> AIMessageChunk:
    return AIMessageChunk(
        content="",
        usage_metadata={
            "input_tokens": uncached + cached,
            "output_tokens": 0,
            "total_tokens": uncached + cached,
            "input_token_details": {"cache_read": cached},
        },
    )


def _two_calls(first: AIMessageChunk) -> TurnModel:
    return TurnModel(
        scripts=[
            [tool_call_chunk("write_todos", '{"todos":[]}', "c1"), first],
            [AIMessageChunk("做完了")],
        ]
    )


async def test_token_limit_stops_before_the_next_call() -> None:
    model = _two_calls(_usage(600))
    events = [
        e
        async for e in run(
            _spec(max_total_tokens=500), run_id=RUN_ID, model=model, input_content="开始"
        )
    ]
    failed = events[-1]
    assert failed.type is EventType.RUN_FAILED
    assert failed.data["error_kind"] == LimitExceeded.kind
    assert failed.data["total_tokens"] == 600
    assert model.call_count == 1


async def test_a_finished_answer_is_not_failed_by_the_token_limit() -> None:
    model = TurnModel(scripts=[[AIMessageChunk("全部完成"), _usage(10_000)]])
    events = [
        e
        async for e in run(
            _spec(max_total_tokens=1_000), run_id=RUN_ID, model=model, input_content="开始"
        )
    ]
    assert events[-1].type is EventType.RUN_FINISHED


async def test_cache_hits_do_not_count_toward_the_token_limit() -> None:
    model = _two_calls(_usage(100, cached=90_000))
    events = [
        e
        async for e in run(
            _spec(max_total_tokens=500), run_id=RUN_ID, model=model, input_content="开始"
        )
    ]
    assert events[-1].type is EventType.RUN_FINISHED
    assert model.call_count == 2


async def test_earlier_segments_count_toward_the_token_limit() -> None:
    model = text_model("不该发出")
    events = [
        e
        async for e in run(
            _spec(max_total_tokens=500),
            run_id=RUN_ID,
            model=model,
            input_content="开始",
            prior_tokens=501,
        )
    ]
    assert events[-1].type is EventType.RUN_FAILED
    assert events[-1].data["error_kind"] == LimitExceeded.kind


async def test_tokens_near_the_limit_tell_the_model_to_wrap_up() -> None:
    model = _two_calls(_usage(450))
    _ = [
        e
        async for e in run(
            _spec(max_total_tokens=500), run_id=RUN_ID, model=model, input_content="开始"
        )
    ]
    assert 'name="token_budget"' not in str(model.seen[0][-1].content)
    assert "450/500 tokens" in str(model.seen[1][-1].content)


async def test_tool_concurrency_is_capped() -> None:
    governor = ToolGovernorMiddleware(concurrency=2)
    peak = 0
    current = 0

    async def handler(_request: Any) -> ToolMessage:
        nonlocal peak, current
        current += 1
        peak = max(peak, current)
        await asyncio.sleep(0.05)
        current -= 1
        return ToolMessage(content="ok", tool_call_id="x", name="t")

    request = type("R", (), {"tool_call": {"name": "t", "id": "x"}})()
    await asyncio.gather(*(governor.awrap_tool_call(request, handler) for _ in range(8)))

    assert peak <= 2, f"并发峰值 {peak}，超过上限 2"


async def _run_governor(governor: ToolGovernorMiddleware, *, fail: bool, times: int) -> list[Any]:
    async def handler(_request: Any) -> ToolMessage:
        return ToolMessage(
            content="炸了" if fail else "ok",
            tool_call_id="x",
            name="flaky",
            status="error" if fail else "success",
        )

    request = type("R", (), {"tool_call": {"name": "flaky", "id": "x"}})()
    return [await governor.awrap_tool_call(request, handler) for _ in range(times)]


async def test_circuit_opens_after_consecutive_failures() -> None:
    governor = ToolGovernorMiddleware(concurrency=4)
    results = await _run_governor(governor, fail=True, times=CIRCUIT_THRESHOLD + 1)

    assert governor.failures_of("flaky") == CIRCUIT_THRESHOLD
    assert "已被停用" in str(results[-1].content), "第 4 次没有被熔断拦下"


async def test_circuit_does_not_kill_the_run() -> None:
    governor = ToolGovernorMiddleware(concurrency=4)
    results = await _run_governor(governor, fail=True, times=CIRCUIT_THRESHOLD + 1)
    assert all(isinstance(r, ToolMessage) for r in results), "熔断抛异常了"


async def test_success_resets_the_counter() -> None:
    governor = ToolGovernorMiddleware(concurrency=4)
    await _run_governor(governor, fail=True, times=2)
    assert governor.failures_of("flaky") == 2

    await _run_governor(governor, fail=False, times=1)
    assert governor.failures_of("flaky") == 0, "成功一次后计数没清零"


_SUB = SubAgentSpec(
    name="r", description="d", system_prompt="s", model=ModelSpec(model="claude-sonnet-5")
)


def _delegating_spec(*, subagents: tuple[SubAgentSpec, ...]) -> AgentSpec:
    return AgentSpec(
        slug="s",
        name="n",
        system_prompt="p",
        model=ModelSpec(model="claude-sonnet-5"),
        tool_names=("task",),
        subagents=subagents,
        limits=LimitSpec(timeout_s=20),
    )


async def _delegate(spec: AgentSpec, target: str) -> tuple[list, Spawner]:
    model = TurnModel(
        scripts=[
            [tool_call_chunk("task", f'{{"description":"x","subagent_type":"{target}"}}', "c1")],
            [AIMessageChunk(content="完")],
        ]
    )
    spawner = Spawner()
    events = [
        e async for e in run(spec, run_id=RUN_ID, model=model, input_content="去", spawner=spawner)
    ]
    return events, spawner


def _tool_result(events: list) -> str:
    for event in events:
        if event.type in (EventType.SUBAGENT_FINISHED, EventType.TOOL_FAILED):
            return str(event.data.get("result", ""))
    return ""


async def test_delegation_works_when_configured() -> None:
    events, spawner = await _delegate(_delegating_spec(subagents=(_SUB,)), "r")
    assert spawner.calls == [("r", "x", False)]
    assert events[-1].type is EventType.RUN_SUSPENDED


async def test_task_unavailable_without_subagents() -> None:
    spec = AgentSpec(
        slug="s",
        name="n",
        system_prompt="p",
        model=ModelSpec(model="claude-sonnet-5"),
        tool_names=(),
        subagents=(),
        limits=LimitSpec(timeout_s=20),
    )
    events, _spawner = await _delegate(spec, "general-purpose")
    result = _tool_result(events)
    assert "not a valid tool" in result, f"没配子智能体却能派：{result[:80]}"


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        (429, ModelRateLimited),
        (500, ModelUnavailable),
        (503, ModelUnavailable),
        (401, ModelUnavailable),
        (400, ModelUnavailable),
    ],
)
def test_classify_by_status_code(status: int, expected: type[EngineError]) -> None:
    exc = type("Boom", (Exception,), {})()
    exc.status_code = status  # type: ignore[attr-defined]
    assert isinstance(classify(exc), expected)


@pytest.mark.parametrize("status", [400, 401, 500, 503, None])
def test_classify_does_not_show_upstream_text(status: int | None) -> None:
    exc = type("Boom", (Exception,), {})("Invalid proxy server token")
    exc.status_code = status  # type: ignore[attr-defined]
    found = classify(exc)
    assert found.message == SYSTEM_BUSY
    assert "Invalid proxy" not in found.message


def test_classify_reads_the_error_type_of_a_mid_stream_error() -> None:
    exc = type("Boom", (Exception,), {})("{'type': 'error', 'error': {'type': 'rate_limit_error'}}")
    exc.status_code = 200  # type: ignore[attr-defined]
    exc.body = {  # type: ignore[attr-defined]
        "type": "error",
        "error": {"type": "rate_limit_error", "message": "You exceeded your current quota"},
    }
    found = classify(exc)
    assert isinstance(found, ModelRateLimited)
    assert found.message == MODEL_QUOTA and "exceeded" not in found.message


def test_classify_passes_engine_errors_through() -> None:
    original = LimitExceeded("已超限")
    assert classify(original) is original


def test_classify_handles_missing_status_code() -> None:
    assert isinstance(classify(TimeoutError("超时了")), ModelUnavailable)


async def test_run_failed_carries_kind_and_retryable() -> None:
    exc = type("Boom", (Exception,), {})("Rate limit exceeded")
    exc.status_code = 429  # type: ignore[attr-defined]

    events = [
        e
        async for e in run(
            _spec(),
            run_id=RUN_ID,
            model=raising_model(exc),
            input_content="x",
        )
    ]

    failed = next(e for e in events if e.type is EventType.RUN_FAILED)
    assert failed.data["error_kind"] == ModelRateLimited.kind
    assert failed.data["retryable"] is True
    assert failed.data["status_code"] == 429
    assert failed.data["message"] == MODEL_QUOTA


async def test_a_turn_with_no_output_is_a_failure_not_a_success() -> None:
    ended = AIMessageChunk(content="", response_metadata={"stop_reason": "end_turn"})
    model = TurnModel(scripts=[[ended]])
    events = [e async for e in run(_spec(), run_id=RUN_ID, model=model, input_content="x")]
    assert events[-1].type is EventType.RUN_FAILED
    assert events[-1].data["error_kind"] == ModelEmptyResponse.kind
    assert events[-1].data["retryable"] is True
    assert "换一个模型" in events[-1].data["message"]


async def test_final_reply_cut_at_output_limit_is_a_failure() -> None:
    model = TurnModel(
        scripts=[
            [tool_call_chunk("write_todos", '{"todos": [{"content": "a"}]}', "c1")],
            [AIMessageChunk(content="", response_metadata={"stop_reason": "max_tokens"})],
        ]
    )
    spec = AgentSpec(
        slug="t",
        name="t",
        system_prompt="",
        model=ModelSpec(model="m"),
        tool_names=("write_todos",),
    )
    events = [e async for e in run(spec, run_id=RUN_ID, model=model, input_content="x")]
    assert events[-1].type is EventType.RUN_FAILED
    assert events[-1].data["error_kind"] == ModelOutputTruncated.kind
    assert events[-1].data["retryable"] is False


async def test_tools_without_a_closing_sentence_still_succeed() -> None:
    model = TurnModel(
        scripts=[
            [tool_call_chunk("write_todos", '{"todos": [{"content": "a"}]}', "c1")],
            [AIMessageChunk(content="")],
        ]
    )
    spec = AgentSpec(
        slug="t",
        name="t",
        system_prompt="",
        model=ModelSpec(model="m"),
        tool_names=("write_todos",),
    )
    events = [e async for e in run(spec, run_id=RUN_ID, model=model, input_content="x")]
    assert events[-1].type is EventType.RUN_FINISHED


async def test_refusal_becomes_model_refused() -> None:
    model = TurnModel(
        scripts=[
            [
                AIMessageChunk(
                    content="我不能协助这个请求。",
                    response_metadata={"stop_reason": "refusal"},
                )
            ]
        ]
    )
    events = [e async for e in run(_spec(), run_id=RUN_ID, model=model, input_content="x")]
    failed = next(e for e in events if e.type is EventType.RUN_FAILED)
    assert failed.data["error_kind"] == ModelRefused.kind
    assert failed.data["retryable"] is False
    assert "不能协助" in failed.data["message"]
