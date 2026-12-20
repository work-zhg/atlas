"""P6 · 运行限制全量生效 + 错误分类（文档 §4.4 / §13）。

这些控件在编辑器里一直是可填的，但直到 P6 才真正生效。
「配了不生效」比「没有这个选项」更糟 —— 用户以为设了上限，实际没有。
"""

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
    """永远只发工具调用、从不给结论 —— 模拟跑飞的 agent。"""
    return TurnModel(
        scripts=[[tool_call_chunk("write_todos", '{"todos":[]}', f"c{i}")] for i in range(50)]
    )


# ---------------------------------------------------------------- max_steps


async def test_step_limit_stops_a_runaway_agent() -> None:
    """★ 一个陷在「调工具→再调」循环里的 agent 每步 token 不多，只有步数拦得住。"""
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
    """run.step_count 的来源：每一步报一次 steps=1，usage.updated 里是这一段的步数。"""
    model = TurnModel(
        scripts=[[tool_call_chunk("write_todos", '{"todos":[]}', "c1")], [AIMessageChunk("好了")]]
    )
    events = [e async for e in run(_spec(), run_id=RUN_ID, model=model, input_content="开始")]
    usage = next(e for e in events if e.type is EventType.USAGE_UPDATED)
    assert usage.data["steps"] == 2 == model.call_count


def _step_warned(messages: list[Any]) -> bool:
    return 'name="step_budget"' in str(messages[-1].content)


async def test_steps_near_the_limit_tell_the_model_to_wrap_up() -> None:
    """用到 80% 起，每次调用前提醒收尾 —— 撞线前模型知道还剩多少（会话 01a1f830 盲重试到撞线）。"""
    model = _looping_model()
    _ = [e async for e in run(_spec(max_steps=5), run_id=RUN_ID, model=model, input_content="开始")]
    assert [_step_warned(m) for m in model.seen] == [False, False, False, True, True]
    assert "4/5 步" in str(model.seen[3][-1].content)


# ---------------------------------------------------------------- max_total_tokens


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
    assert model.call_count == 1  # 第二次调用没有发出去


async def test_a_finished_answer_is_not_failed_by_the_token_limit() -> None:
    """会话 01a1f830：13 首都下完、回答写好了，最后一段被改判「超过上限」。"""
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
    """上限跨段累计：之前几段已经用过头，续跑的这一段一次也不调。"""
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


# ---------------------------------------------------------------- 并发


async def test_tool_concurrency_is_capped() -> None:
    """★ 模型一次可以发多个 tool_call，图会并发执行。

    不设闸的话 10 个并发 SQL 能把数据库打满 —— 这正是这个配置项存在的理由。
    """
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


# ---------------------------------------------------------------- 熔断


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
    """§13.2：同一工具连续失败 3 次即熔断，继续试只是烧钱。"""
    governor = ToolGovernorMiddleware(concurrency=4)
    results = await _run_governor(governor, fail=True, times=CIRCUIT_THRESHOLD + 1)

    assert governor.failures_of("flaky") == CIRCUIT_THRESHOLD
    assert "已被停用" in str(results[-1].content), "第 4 次没有被熔断拦下"


async def test_circuit_does_not_kill_the_run() -> None:
    """★ 熔断也是把结果回给 agent，不是终止 run（§13.2）。

    agent 收到「该工具不可用」后可以换方案继续，而不是整轮白跑。
    """
    governor = ToolGovernorMiddleware(concurrency=4)
    results = await _run_governor(governor, fail=True, times=CIRCUIT_THRESHOLD + 1)
    assert all(isinstance(r, ToolMessage) for r in results), "熔断抛异常了"


async def test_success_resets_the_counter() -> None:
    """熔断针对「一直不通」，不是「偶尔抖动」。"""
    governor = ToolGovernorMiddleware(concurrency=4)
    await _run_governor(governor, fail=True, times=2)
    assert governor.failures_of("flaky") == 2

    await _run_governor(governor, fail=False, times=1)
    assert governor.failures_of("flaky") == 0, "成功一次后计数没清零"


# ---------------------------------------------------------------- SubAgent 的有无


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
    """让模型调一次 task，返回 (这一段的事件, spawner)。

    ★ 用行为断言而不是查图结构：静态检查区分不了「装了 task」与「装了但拦着」，
      写出来会是个永远通过的空断言。
    """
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
    """★ 没配子智能体时 `task` 根本不该存在。

    kernel 原本无条件注入一个 general-purpose 子智能体，于是即使调用方
    一个都没配，agent 也能派 SubAgent —— 用户没开这个能力。这与 unsupported_tools() 的契约直接冲突
    （它明确把「没配子智能体时的 task」报为不可用）。
    kernel 是自有代码，已在 graph.py 改为「调用方给了才补默认的」。
    """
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


# ---------------------------------------------------------------- 错误分类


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
    """★ 依据是实例上的 status_code（实测 anthropic SDK 异常都带它），
    不是类名匹配 —— 类名会随 SDK 版本变，状态码是协议的一部分。"""
    exc = type("Boom", (Exception,), {})()
    exc.status_code = status  # type: ignore[attr-defined]
    assert isinstance(classify(exc), expected)


@pytest.mark.parametrize("status", [400, 401, 500, 503, None])
def test_classify_does_not_show_upstream_text(status: int | None) -> None:
    """用户处理不了的故障统一说「系统忙」：原文（网关、供应商的报错）只进日志。"""
    exc = type("Boom", (Exception,), {})("Invalid proxy server token")
    exc.status_code = status  # type: ignore[attr-defined]
    found = classify(exc)
    assert found.message == SYSTEM_BUSY
    assert "Invalid proxy" not in found.message


def test_classify_reads_the_error_type_of_a_mid_stream_error() -> None:
    """流式响应中途出错：HTTP 已经回了 200，原因只在错误体的 error.type 里（LiteLLM 实测）。"""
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
    """超时与连接失败没有状态码。"""
    assert isinstance(classify(TimeoutError("超时了")), ModelUnavailable)


async def test_run_failed_carries_kind_and_retryable() -> None:
    """★ 429 走完整条链路后，事件里要既有正确的 kind 也有 retryable。

    前端靠 kind 决定文案、靠 retryable 决定显不显示「重试」按钮。
    全都归成 model_unavailable 的话，用户看到限流会以为服务挂了。
    """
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
    # 额度用完 / 太频繁：告诉用户可以换模型，不给原文
    assert failed.data["message"] == MODEL_QUOTA


async def test_a_turn_with_no_output_is_a_failure_not_a_success() -> None:
    """模型一句话不说、一个工具不调就结束（Gemini 把工具调用写坏时 LiteLLM 转成了 end_turn）：
    不能记成成功 —— 用户看到的是「发了消息、没有回复」。"""
    ended = AIMessageChunk(content="", response_metadata={"stop_reason": "end_turn"})
    model = TurnModel(scripts=[[ended]])
    events = [e async for e in run(_spec(), run_id=RUN_ID, model=model, input_content="x")]
    assert events[-1].type is EventType.RUN_FAILED
    assert events[-1].data["error_kind"] == ModelEmptyResponse.kind
    assert events[-1].data["retryable"] is True
    assert "换一个模型" in events[-1].data["message"]


async def test_final_reply_cut_at_output_limit_is_a_failure() -> None:
    """调过工具，最后一次回复写到输出上限被截断（qwen4 思考到 8K 上限，正文为空）：没写完，
    不能记成功。没登记输出上限，上下文中间件不会调高重试，直接走到收尾。"""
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
    """调了工具、最后没再说话：干了活，不算空回复。"""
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
    """§13.1：模型拒答不是故障，重试无用，原样展示它的说明。"""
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
