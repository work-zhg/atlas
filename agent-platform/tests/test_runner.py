"""★ P1 完成标准（文档 §16）：给一个 spec，能拿到
run.started → message.delta* → run.finished —— 且**不碰 DB、不碰网络**。

模型由外部注入，所以这里塞一个假模型即可跑完整条链路。
如果哪天这些测试需要起 Postgres 或联网，说明分层破了。
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

import pytest
from atlas_engine.contracts.events import EventType
from atlas_engine.contracts.spec import AgentSpec, LimitSpec, ModelSpec

from tests.fakes import (
    blocks_model,
    raising_model,
    slow_model,
    text_model,
    usage_model,
)
from tests.graphs import run_agent as run

RUN_ID = UUID("11111111-1111-1111-1111-111111111111")
FIXED_TIME = datetime(2026, 8, 19, 12, 0, 0, tzinfo=UTC)


def _clock() -> datetime:
    return FIXED_TIME


class AlwaysCancelled:
    async def is_cancelled(self) -> bool:
        return True


def make_spec(**limit_kwargs: Any) -> AgentSpec:
    return AgentSpec(
        slug="data-analyst",
        name="数据分析师",
        system_prompt="你是一名资深数据分析师。",
        model=ModelSpec(model="claude-opus-5", params={"effort": "low"}),
        limits=LimitSpec(**limit_kwargs) if limit_kwargs else LimitSpec(),
    )


async def collect(**kwargs: Any) -> list[Any]:
    return [e async for e in run(**kwargs)]


# ---------------------------------------------------------------------------
# 主路径 —— 这条就是 P1 的验收
# ---------------------------------------------------------------------------


async def test_p1_acceptance_event_sequence() -> None:
    events = await collect(
        spec=make_spec(),
        run_id=RUN_ID,
        model=text_model("Hello world"),
        input_content="hi",
        clock=_clock,
    )
    types = [e.type for e in events]

    assert types[0] == EventType.RUN_STARTED
    assert types[-1] == EventType.RUN_FINISHED
    assert types.count(EventType.MESSAGE_DELTA) >= 1
    assert EventType.MESSAGE_COMPLETED in types

    text = "".join(e.data["text"] for e in events if e.type == EventType.MESSAGE_DELTA)
    assert text == "Hello world"

    completed = next(e for e in events if e.type == EventType.MESSAGE_COMPLETED)
    assert completed.data["content"] == [{"type": "text", "text": "Hello world"}]


async def test_seq_is_strictly_increasing_without_gaps() -> None:
    """契约规则 2：seq 从 1 严格递增无空洞 —— 前端靠它去重补齐。"""
    events = await collect(
        spec=make_spec(),
        run_id=RUN_ID,
        model=text_model("abcd"),
        input_content="hi",
        clock=_clock,
    )
    assert [e.seq for e in events] == list(range(1, len(events) + 1))
    assert all(e.run_id == RUN_ID for e in events)
    assert all(e.ts == FIXED_TIME for e in events)


async def test_run_started_carries_model_config() -> None:
    events = await collect(
        spec=make_spec(),
        run_id=RUN_ID,
        model=text_model(),
        input_content="hi",
        clock=_clock,
    )
    data = events[0].data
    assert data["agent_slug"] == "data-analyst"
    assert data["model"] == "claude-opus-5"
    assert data["effort"] == "low" and data["params"] == {"effort": "low"}
    # 没设思考：由模型平台按登记补，这里记 auto
    assert data["thinking"] == "auto"


# ---------------------------------------------------------------------------
# usage
# ---------------------------------------------------------------------------


async def test_usage_event_emitted_with_token_counts() -> None:
    usage = {
        "input_tokens": 82,
        "output_tokens": 372,
        "total_tokens": 454,
        "input_token_details": {"cache_read": 10, "cache_creation": 0},
        "output_token_details": {"reasoning": 42},
    }
    events = await collect(
        spec=make_spec(),
        run_id=RUN_ID,
        model=usage_model("ok", usage),
        input_content="hi",
        clock=_clock,
    )
    u = next(e for e in events if e.type == EventType.USAGE_UPDATED).data
    assert u["input_tokens"] == 82
    assert u["output_tokens"] == 372
    assert u["total_tokens"] == 454
    assert u["cache_read"] == 10
    assert u["thinking_tokens"] == 42


async def test_no_token_usage_when_model_reports_none() -> None:
    """模型没报用量：usage.updated 里只有步数（run.step_count 要记），没有编出来的 token。"""
    events = await collect(
        spec=make_spec(),
        run_id=RUN_ID,
        model=text_model("ok"),
        input_content="hi",
        clock=_clock,
    )
    usage = next(e for e in events if e.type == EventType.USAGE_UPDATED).data
    assert usage == {"steps": 1, "thinking_occurred": False}


# ---------------------------------------------------------------------------
# 失败路径 —— 失败也是事件，不是异常（server 的 SSE 中继只需一条路径）
# ---------------------------------------------------------------------------


async def test_cancellation_yields_run_cancelled() -> None:
    events = await collect(
        spec=make_spec(),
        run_id=RUN_ID,
        model=text_model("ab"),
        input_content="hi",
        cancel=AlwaysCancelled(),
        clock=_clock,
    )
    assert events[-1].type == EventType.RUN_CANCELLED
    assert EventType.RUN_FINISHED not in [e.type for e in events]


async def test_a_run_has_no_time_limit() -> None:
    """★ 在干活就不中断：spec 的 timeout_s 不再限制一轮（2.5s 的模型输出远超 1s 照样跑完）。"""
    events = await collect(
        spec=make_spec(timeout_s=1),
        run_id=RUN_ID,
        model=slow_model("abcde", delay=0.5, pieces=5),
        input_content="hi",
        clock=_clock,
    )
    assert events[-1].type == EventType.RUN_FINISHED
    assert EventType.RUN_FAILED not in [e.type for e in events]


async def test_model_exception_becomes_run_failed() -> None:
    events = await collect(
        spec=make_spec(),
        run_id=RUN_ID,
        model=raising_model(RuntimeError("gateway exploded")),
        input_content="hi",
        clock=_clock,
    )
    last = events[-1]
    assert last.type == EventType.RUN_FAILED
    assert last.data["error_kind"] == "model_unavailable"
    # 用户处理不了：只说系统忙，原文进日志
    assert last.data["message"] == "系统忙不过来了，请稍后再试"
    assert "gateway exploded" not in last.data["message"]


async def test_token_limit_does_not_fail_a_completed_answer() -> None:
    """token 上限在每次调模型之前查（RunBudgetMiddleware）：答完了就是答完了，不事后改判。"""
    usage = {"input_tokens": 999_990, "output_tokens": 10, "total_tokens": 1_000_000}
    events = await collect(
        spec=make_spec(max_total_tokens=100),
        run_id=RUN_ID,
        model=usage_model("ok", usage),
        input_content="hi",
        clock=_clock,
    )
    types = [e.type for e in events]
    assert EventType.MESSAGE_COMPLETED in types
    assert types[-1] == EventType.RUN_FINISHED


async def test_invalid_spec_raises_before_any_event() -> None:
    """spec 不合法应当在发起模型调用前就炸 —— 不产生半截事件流。"""
    from atlas_engine.contracts import InvalidSpec

    bad = AgentSpec(
        slug="x",
        name="X",
        system_prompt="p",
        model=ModelSpec(model="claude-opus-5", max_output_tokens=0),
    )
    with pytest.raises(InvalidSpec):
        await collect(
            spec=bad,
            run_id=RUN_ID,
            model=text_model(),
            input_content="hi",
            clock=_clock,
        )


# ---------------------------------------------------------------------------
# 结构化 content blocks（thinking 与 text 混排）
# ---------------------------------------------------------------------------


async def test_thinking_blocks_are_not_treated_as_visible_text() -> None:
    """经网关时 thinking 文本恒为空，但不能把它当正文吐给用户。"""
    chunks = [
        [{"type": "thinking", "thinking": "", "signature": "abc"}],
        [{"type": "text", "text": "答案是 42"}],
    ]
    events = await collect(
        spec=make_spec(),
        run_id=RUN_ID,
        model=blocks_model(chunks),
        input_content="hi",
        clock=_clock,
    )
    deltas = [e.data["text"] for e in events if e.type == EventType.MESSAGE_DELTA]
    assert deltas == ["答案是 42"]


def _ticking() -> Any:
    """每取一次时间往后走一秒：用时算得出来，又是确定的。"""
    from datetime import timedelta

    n = 0

    def clock() -> datetime:
        nonlocal n
        n += 1
        return FIXED_TIME + timedelta(seconds=n)

    return clock


def _thinking_events(events: list[Any]) -> list[tuple[str, Any]]:
    return [
        (e.type.value, e.data)
        for e in events
        if e.type in (EventType.THINKING_DELTA, EventType.THINKING_COMPLETED)
    ]


async def test_thinking_streams_then_seals_before_the_answer() -> None:
    """思考正文流出来（thinking.delta），签名到了就封口（thinking.completed 带用时），再出正文。"""
    chunks = [
        [{"type": "thinking", "thinking": "先想", "index": 0}],
        [{"type": "thinking", "thinking": "一想", "index": 0}],
        [{"type": "thinking", "thinking": "", "signature": "sig", "index": 0}],
        [{"type": "text", "text": "答案是 42", "index": 1}],
    ]
    events = await collect(
        spec=make_spec(),
        run_id=RUN_ID,
        model=blocks_model(chunks),
        input_content="hi",
        clock=_ticking(),
    )
    types = [e.type for e in events]
    thinking = _thinking_events(events)
    assert "".join(d["text"] for t, d in thinking if t == "thinking.delta") == "先想一想"
    assert all(d["block"] == 0 for _, d in thinking)
    (done,) = [d for t, d in thinking if t == "thinking.completed"]
    assert done["redacted"] is False and done["duration_ms"] > 0
    assert types.index(EventType.THINKING_COMPLETED) < types.index(EventType.MESSAGE_DELTA)
    deltas = [e.data["text"] for e in events if e.type == EventType.MESSAGE_DELTA]
    assert deltas == ["答案是 42"]  # 思考不进正文


async def test_thinking_deltas_are_batched_but_the_first_goes_out_at_once() -> None:
    """一个字一个 chunk 的思考：第一条立刻发，之后攒着，封口前发完（事件少、内容不丢）。"""
    pieces = [[{"type": "thinking", "thinking": c, "index": 0}] for c in "这是一段很长的思考"]
    events = await collect(
        spec=make_spec(),
        run_id=RUN_ID,
        model=blocks_model([*pieces, [{"type": "text", "text": "好", "index": 1}]]),
        input_content="hi",
        clock=_clock,  # 时间不动：只按字数攒
    )
    deltas = [d["text"] for t, d in _thinking_events(events) if t == "thinking.delta"]
    assert deltas[0] == "这" and "".join(deltas) == "这是一段很长的思考"
    assert len(deltas) == 2


async def test_omitted_or_redacted_thinking_still_reports_how_long() -> None:
    """只有签名、没有思考正文（display=omitted）或加密的思考：没有 delta，completed 标 redacted。"""
    for block in (
        {"type": "thinking", "thinking": "", "signature": "sig", "index": 0},
        {"type": "redacted_thinking", "data": "xxx", "index": 0},
    ):
        events = await collect(
            spec=make_spec(),
            run_id=RUN_ID,
            model=blocks_model([[block], [{"type": "text", "text": "好", "index": 1}]]),
            input_content="hi",
            clock=_ticking(),
        )
        thinking = _thinking_events(events)
        assert [t for t, _ in thinking] == ["thinking.completed"], thinking
        assert thinking[0][1]["redacted"] is True and thinking[0][1]["duration_ms"] > 0


async def test_a_late_signature_after_the_answer_is_not_another_thinking_block() -> None:
    """llama.cpp 的顺序：思考 → 正文 → 末尾才补思考块的签名。迟到的签名属于已经封口的那块，
    不能再报一块「没有正文的思考」（前端会把回答夹在两块思考中间、当成过程弱化显示）。"""
    chunks = [
        [{"type": "thinking", "thinking": "打个招呼", "index": 0}],
        [{"type": "text", "text": "你好", "index": 1}],
        [{"type": "text", "text": "！", "index": 1}],
        [{"type": "thinking", "thinking": "", "signature": "atlas1:abc:", "index": 0}],
    ]
    events = await collect(
        spec=make_spec(),
        run_id=RUN_ID,
        model=blocks_model(chunks),
        input_content="hi",
        clock=_ticking(),
    )
    done = [d for t, d in _thinking_events(events) if t == "thinking.completed"]
    assert done == [{"block": 0, "duration_ms": done[0]["duration_ms"], "redacted": False}]
    types = [e.type for e in events]
    assert types.index(EventType.THINKING_COMPLETED) < types.index(EventType.MESSAGE_DELTA)
    assert "".join(e.data["text"] for e in events if e.type == EventType.MESSAGE_DELTA) == "你好！"


async def test_each_model_call_thinks_in_its_own_block_sealed_before_the_tool() -> None:
    """工具循环里每次模型调用一块思考（block 0、1）；思考在工具调用之前封口，不算写参数的时间。"""
    from langchain_core.messages import AIMessageChunk

    from tests.fakes import TurnModel, tool_call_chunk

    first = tool_call_chunk("write_todos", '{"todos": []}', "c1")
    model = TurnModel(
        scripts=[
            [
                AIMessageChunk(content=[{"type": "thinking", "thinking": "要记待办", "index": 0}]),
                AIMessageChunk(content=first.content, tool_call_chunks=first.tool_call_chunks),
            ],
            [
                AIMessageChunk(content=[{"type": "thinking", "thinking": "记好了", "index": 0}]),
                AIMessageChunk(content=[{"type": "text", "text": "完成", "index": 1}]),
            ],
        ]
    )
    events = await collect(
        spec=make_spec(), run_id=RUN_ID, model=model, input_content="hi", clock=_ticking()
    )
    types = [e.type for e in events]
    done = [e for e in events if e.type == EventType.THINKING_COMPLETED]
    assert [e.data["block"] for e in done] == [0, 1]
    assert types.index(EventType.THINKING_COMPLETED) < types.index(EventType.TOOL_STARTED)
    deltas = [d for t, d in _thinking_events(events) if t == "thinking.delta"]
    assert [(d["text"], d["block"]) for d in deltas] == [("要记待办", 0), ("记好了", 1)]


async def test_thinking_is_sealed_when_the_run_fails_mid_thought() -> None:
    """思考到一半模型调用失败：先封口（前端停表），再 run.failed。"""
    from langchain_core.messages import AIMessageChunk
    from langchain_core.outputs import ChatGenerationChunk

    from tests.fakes import TurnModel

    class DiesWhileThinking(TurnModel):
        async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
            yield ChatGenerationChunk(
                message=AIMessageChunk(content=[{"type": "thinking", "thinking": "嗯", "index": 0}])
            )
            raise RuntimeError("网关炸了")

    events = await collect(
        spec=make_spec(),
        run_id=RUN_ID,
        model=DiesWhileThinking(),
        input_content="hi",
        clock=_ticking(),
    )
    types = [e.type for e in events]
    assert types[-1] == EventType.RUN_FAILED
    assert types.index(EventType.THINKING_COMPLETED) < types.index(EventType.RUN_FAILED)


async def test_usage_is_reported_even_when_the_run_fails() -> None:
    """★ 失败前已经花掉的 token 也要入账：执行器只从 usage.updated 取用量，
    失败分支提前 return 的话失败 run 记成 0（评测 atlas-eng/long-read 撞到）。"""
    from langchain_core.messages import AIMessageChunk
    from langchain_core.outputs import ChatGenerationChunk

    from tests.fakes import TurnModel, tool_call_chunk

    class FailsOnSecondCall(TurnModel):
        async def _astream(self, messages, stop=None, run_manager=None, **kwargs):
            if self.call_count >= 1:
                raise RuntimeError("网关炸了")
            self._calls += 1
            first = tool_call_chunk("write_todos", '{"todos": []}', "c1")
            yield ChatGenerationChunk(
                message=AIMessageChunk(
                    content=first.content,
                    tool_call_chunks=first.tool_call_chunks,
                    usage_metadata={"input_tokens": 100, "output_tokens": 20, "total_tokens": 120},
                )
            )

    events = await collect(
        spec=make_spec(),
        run_id=RUN_ID,
        model=FailsOnSecondCall(),
        input_content="hi",
        clock=_clock,
    )
    types = [e.type for e in events]
    assert types[-1] == EventType.RUN_FAILED
    usage = [e for e in events if e.type == EventType.USAGE_UPDATED]
    assert usage and usage[-1].data["total_tokens"] == 120
    assert types.index(EventType.USAGE_UPDATED) < types.index(EventType.RUN_FAILED)
