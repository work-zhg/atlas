"""上下文管理（doc/context-management-design.html）：计量、清理、封顶、压缩后工作集、
反应式恢复、熔断、附件、构成事件。"""

from __future__ import annotations

from typing import Any

import pytest
from atlas_engine.contracts import ContextOverflow, ReadResult, is_context_overflow
from atlas_engine.kernel.context import SUMMARY_PREFIX, ContextBudget, ContextMiddleware, Reminders
from atlas_engine.kernel.context.budget import TokenMeter
from atlas_engine.kernel.context.clearing import clear_plan
from atlas_engine.kernel.context.compactor import working_set
from atlas_engine.kernel.context.offload import batch_overflow
from atlas_engine.kernel.middleware.filesystem import _truncate_paginated_read
from atlas_engine.kernel.middleware.todo import todo_reminder
from atlas_engine.kernel.tokens import chars_for, estimate_text
from langchain.agents.middleware.types import ModelRequest, ModelResponse
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.graph.message import REMOVE_ALL_MESSAGES

from tests.graphs import context_pipeline

BULK = "数据" * 4000  # ≈ 6400 tokens


def _turn(i: int, tool: str = "read_file", path: str | None = None, body: str = BULK) -> list[Any]:
    cid = f"c{i}"
    return [
        HumanMessage(content=f"问题 {i}", id=f"h{i}"),
        AIMessage(
            content="",
            id=f"a{i}",
            tool_calls=[{"id": cid, "name": tool, "args": {"file_path": path or f"/f{i}.py"}}],
        ),
        ToolMessage(content=body, tool_call_id=cid, name=tool, id=f"t{i}"),
        AIMessage(content=f"回答 {i}", id=f"r{i}"),
    ]


def _history(n: int, **kw: Any) -> list[Any]:
    return [m for i in range(n) for m in _turn(i, **kw)]


async def _summ(messages: Any) -> str:
    return "摘要内容"


def _mw(**kw: Any) -> ContextMiddleware:
    base: dict[str, Any] = {
        "context_window": 200_000,
        "trigger_ratio": 0.8,
        "keep_recent_turns": 2,
        "summarizer": _summ,
    }
    return context_pipeline(**{**base, **kw})


# ─────────────────────────────────────────────── 纯函数


def test_meter_uses_last_usage_as_baseline() -> None:
    msgs = [
        HumanMessage(content="x" * 1000),
        AIMessage(
            content="y",
            usage_metadata={"input_tokens": 5000, "output_tokens": 100, "total_tokens": 5100},
        ),
        ToolMessage(content="z" * 250, tool_call_id="c"),
    ]
    tokens, basis = TokenMeter().measure(msgs)
    assert basis == "usage" and tokens == 5100 + 100
    tokens2, basis2 = TokenMeter(overhead_tokens=50).measure(msgs[:1])
    assert basis2 == "estimate" and tokens2 == 400 + 50


def test_chinese_is_not_estimated_like_english() -> None:
    """★ 统一按 2.5 个字符一个 token 算，中文少算将近一半：32K 的模型上已经超长了还不压缩。

    实测（qwen，2026-12-20）：8200 个汉字约 6800 token。
    """
    assert estimate_text("a" * 1000) == 400
    assert 6500 <= estimate_text("汉" * 8200) <= 7000
    assert estimate_text("汉" * 1000 + "a" * 1000) == 800 + 400
    # 窗口 32K、最多输出 8K：两万七千个汉字已经接近窗口，必须到压缩档
    budget = ContextBudget(context_window=32_768, max_output_tokens=8_192, compact_ratio=0.8)
    assert budget.tokens([HumanMessage(content="汉" * 27_000)]) > budget.compact_at


def test_truncation_follows_the_language_of_the_text() -> None:
    """按 token 上限截断时，中文留下的字符要比英文少，留下的部分估出来才不超过上限。"""
    assert chars_for("a" * 9000, 1000) == 2500
    kept = chars_for("汉" * 9000, 1000)
    assert estimate_text("汉" * kept) <= 1000 < estimate_text("汉" * (kept + 10))
    assert chars_for("", 1000) == 2500


@pytest.mark.parametrize(("char", "at_least", "at_most"), [("a", 70, 85), ("汉", 20, 30)])
def test_one_page_of_a_file_stays_within_its_token_limit(
    char: str, at_least: int, at_most: int
) -> None:
    """read_file 的结果不外置：一页中文要是照英文的字符数放，一次就能把 32K 的窗口塞满。

    一行 90 个字：英文按 4 个字符一个 token 约 25 token，中文约 74 token；一页上限 2000 token。
    """
    lines = [f"{i:>6}  {char * 90}" for i in range(1, 1001)]
    page = ReadResult(total_lines=1000, start_line=1, end_line=1000)
    out = _truncate_paginated_read("\n".join(lines), "/a.md", page, 2000)
    shown = out.count(char * 90)
    assert at_least <= shown <= at_most
    assert f"remaining from offset {shown}." in out  # 从没显示的第一行接着读，不跳行


def test_clear_plan_keeps_recent_and_last_batch() -> None:
    msgs = _history(8)
    plan = clear_plan(msgs, clearable={"read_file"}, keep_recent=3)
    cleared = {m.id for m in plan}
    assert cleared == {"t0", "t1", "t2", "t3", "t4"}  # 8 个里保留最近 3 个
    assert all(m.content.startswith("[旧的工具结果已清除") for m in plan)
    assert all(m.tool_call_id == f"c{m.id[1:]}" for m in plan)  # 配对不变
    # 不可再生的工具不清；最后一批（最后一条 AI 之后）不清
    assert clear_plan(_history(8, tool="write_file"), clearable={"read_file"}, keep_recent=0) == []
    tail = [*_history(2)[:-1]]  # 以 ToolMessage 结尾
    assert "t1" not in {m.id for m in clear_plan(tail, clearable={"read_file"}, keep_recent=0)}


def test_batch_overflow_picks_largest_first() -> None:
    batch = [
        AIMessage(
            content="", tool_calls=[{"id": f"b{i}", "name": "x", "args": {}} for i in range(3)]
        ),
        ToolMessage(content="a" * 25_000, tool_call_id="b0", id="m0"),
        ToolMessage(content="a" * 250_000, tool_call_id="b1", id="m1"),
        ToolMessage(content="a" * 50_000, tool_call_id="b2", id="m2"),
    ]
    assert [m.id for m in batch_overflow(batch, cap_tokens=40_000)] == ["m1"]
    assert batch_overflow(batch, cap_tokens=200_000) == []


def test_working_set_orders_by_recency_and_splits_skills() -> None:
    msgs = [
        *_turn(0, path="/a.py"),
        *_turn(1, path="/skills/pdf/SKILL.md"),
        *_turn(2, path="/b.py"),
        *_turn(3, path="/a.py"),
        *_turn(4, path="/large_tool_results/x.txt"),
    ]
    files, skills = working_set(msgs, max_files=5)
    assert files == ["/a.py", "/b.py"] and skills == ["/skills/pdf/SKILL.md"]


def test_working_set_follows_the_callers_layout() -> None:
    """外置目录由调用方给（Atlas 放在工作区的 .atlas/{会话}/ 下）。

    技能按 …/skills/<技能>/<版本>/SKILL.md 认。
    """
    atlas = "/data/r/workspace/.atlas/t"
    msgs = [
        *_turn(0, path="/data/r/workspace/a.py"),
        *_turn(1, path="/data/skills/pdf/3/SKILL.md"),
        *_turn(2, path=f"{atlas}/large_tool_results/x.txt"),
    ]
    files, skills = working_set(msgs, max_files=5, offload_dir=f"{atlas}/large_tool_results")
    assert files == ["/data/r/workspace/a.py"] and skills == ["/data/skills/pdf/3/SKILL.md"]


def _refusal(text: str = "", *, status: int = 400, category: str | None = None) -> Exception:
    """模型调用被拒。category：模型网关写在错误体里的类别；直接连供应商时没有。"""
    exc = type("Refused", (Exception,), {})(text)
    exc.status_code = status  # type: ignore[attr-defined]
    if category is not None:
        error = {"type": "invalid_request_error", "message": text, "category": category}
        exc.body = {"type": "error", "error": error}  # type: ignore[attr-defined]
    return exc


def test_overflow_is_read_from_the_gateway_category() -> None:
    """网关写明了类别就只看类别：说明文字怎么写都不影响。流式中途的错误 HTTP 已经回了 200。"""
    category = "context_length_exceeded"
    assert is_context_overflow(_refusal("输入太长", category=category))
    assert is_context_overflow(_refusal("输入太长", status=200, category=category))
    assert not is_context_overflow(_refusal("no such context window", category="bad_request"))


@pytest.mark.parametrize(
    "text",
    [
        "prompt is too long: 210000 tokens > 200000 maximum",
        "This model's maximum context length is 65536 tokens",
        # llama.cpp（自己部署的 qwen）
        "request (37455 tokens) exceeds the available context size (32768 tokens)",
    ],
)
def test_overflow_is_recognized_without_a_gateway(text: str) -> None:
    assert is_context_overflow(_refusal(text))
    assert not is_context_overflow(_refusal(text, status=500))


def test_other_refusals_are_not_overflow() -> None:
    assert not is_context_overflow(_refusal("invalid api key"))
    # 每分钟的 token 数到了上限：是限流，不是这次的输入太长
    assert not is_context_overflow(_refusal("Too many tokens per minute", status=429))


# ─────────────────────────────────────────────── before_model


async def test_clearing_tier_replaces_old_results_in_place() -> None:
    mw = _mw(context_window=60_000, clear_ratio=0.3, trigger_ratio=0.95, keep_recent_tool_results=2)
    out = await mw.abefore_model({"messages": _history(8)})
    assert out is not None
    msgs = out["messages"]
    assert all(m.type == "tool" for m in msgs)  # 按 id 原地替换，不重写整段
    assert {m.id for m in msgs} == {f"t{i}" for i in range(6)}


async def test_idle_trigger_clears_once_even_below_threshold() -> None:
    mw = _mw(clear_ratio=0.9, cache_expired=True, keep_recent_tool_results=1)
    out = await mw.abefore_model({"messages": _history(3)})
    assert out is not None and {m.id for m in out["messages"]} == {"t0", "t1"}
    assert await mw.abefore_model({"messages": _history(3)}) is None  # 只在首次调用时判断


async def test_compaction_restores_working_set_from_filesystem() -> None:
    class FS:
        async def aread(self, path: str, offset: int = 0, limit: int = 2000) -> Any:
            class R:
                def __init__(self) -> None:
                    self.file_data = {"content": f"当前内容 of {path}"}

            return R()

    persisted: list[dict[str, Any]] = []

    async def on_compacted(p: dict[str, Any]) -> None:
        persisted.append(p)

    mw = _mw(context_window=20_000, workspace=FS(), on_compacted=on_compacted)
    out = await mw.abefore_model({"messages": _history(6)})
    assert out is not None
    msgs = out["messages"]
    assert msgs[0].id == REMOVE_ALL_MESSAGES
    summary = msgs[1]
    assert summary.content.startswith(SUMMARY_PREFIX + "摘要内容")
    assert "当前内容 of /f3.py" in summary.content and "压缩前正在处理的内容" in summary.content
    # 持久化的摘要不含工作集（文件之后会变，下一轮重新读）
    assert persisted[0]["summary"] == "摘要内容" and "/f3.py" in persisted[0]["restored_files"]


async def test_compaction_reports_where_the_kept_turns_start() -> None:
    """★ 自动压缩保留最近几个回合不进摘要：交给宿主的覆盖边界必须落在它们之前。

    kept_from 是保留区第一条消息的 id（载入历史时就是库里那一行的身份）。宿主以前用「历史的最后
    一条」当边界，下一轮按边界切历史时，保留的回合既不在摘要里、也不在原文里。
    """
    persisted: list[dict[str, Any]] = []

    async def on_compacted(p: dict[str, Any]) -> None:
        persisted.append(p)

    mw = _mw(context_window=20_000, on_compacted=on_compacted)  # 保留最近 2 个回合
    out = await mw.abefore_model({"messages": _history(6)})
    assert out is not None
    assert out["messages"][2].id == "h4"  # [0] 清空、[1] 摘要、[2] 起是保留区
    assert persisted[0]["kept_from"] == "h4"


async def test_circuit_breaker_stops_after_failures() -> None:
    calls = 0

    async def bad(messages: Any) -> str:
        nonlocal calls
        calls += 1
        raise RuntimeError("summarizer down")

    failures: list[int] = []

    async def on_failed(n: int) -> None:
        failures.append(n)

    mw = _mw(context_window=20_000, summarizer=bad, failure_count=2, on_failed=on_failed)
    out = await mw.abefore_model({"messages": _history(6)})
    assert out is not None and failures == [3]  # 降级照样压掉，计数到 3
    assert await mw.abefore_model({"messages": _history(6)}) is None  # 熔断：不再主动压缩
    assert calls == 1


# ─────────────────────────────────────────────── wrap_model_call


class _Model:
    max_tokens = 4096


def _req(messages: list[Any], **kw: Any) -> ModelRequest:
    return ModelRequest(model=_Model(), messages=messages, state=kw.pop("state", {}), **kw)  # type: ignore[arg-type]


async def test_overflow_triggers_forced_compaction_and_retry() -> None:
    seen: list[int] = []

    async def handler(req: ModelRequest) -> ModelResponse:
        seen.append(len(req.messages))
        if len(seen) == 1:
            raise _refusal("输入太长", category="context_length_exceeded")
        return ModelResponse(result=[AIMessage(content="ok")])

    mw = _mw()
    history = _history(6)
    resp = await mw.awrap_model_call(_req(history), handler)
    assert resp.result[0].content == "ok"
    assert seen[0] == len(history) and seen[1] < len(history)
    # 压缩结果在下一个 before_model 写回 state（含之后新增的消息）
    later = [*history, AIMessage(content="ok", id="new")]
    out = await mw.abefore_model({"messages": later})
    assert out["messages"][0].id == REMOVE_ALL_MESSAGES
    assert out["messages"][1].content.startswith(SUMMARY_PREFIX) and out["messages"][-1].id == "new"


async def test_one_long_message_is_sent_before_it_is_called_too_long() -> None:
    """★ 到了压缩档但没有早期消息可压：档位是粗估的，先照常调用；模型真说超长才报给用户。

    只有一条长消息时原先直接报错，而它多半装得下。
    """
    mw = _mw(context_window=10_000)
    history = [HumanMessage(content=BULK * 2, id="h")]
    assert await mw.abefore_model({"messages": history}) is None

    async def fits(_req: ModelRequest) -> ModelResponse:
        return ModelResponse(result=[AIMessage(content="ok")])

    assert (await mw.awrap_model_call(_req(history), fits)).result[0].content == "ok"

    async def too_long(_req: ModelRequest) -> ModelResponse:
        raise _refusal("输入太长", category="context_length_exceeded")

    with pytest.raises(ContextOverflow, match="换一个上下文更长的模型"):
        await mw.awrap_model_call(_req(history), too_long)


async def test_truncated_output_retries_with_higher_limit() -> None:
    settings: list[dict[str, Any]] = []

    async def handler(req: ModelRequest) -> ModelResponse:
        settings.append(dict(req.model_settings))
        stop = "max_tokens" if len(settings) == 1 else "end_turn"
        return ModelResponse(
            result=[AIMessage(content="x", response_metadata={"stop_reason": stop})]
        )

    mw = _mw(max_output_cap=32_000)
    resp = await mw.awrap_model_call(_req([HumanMessage(content="hi")]), handler)
    assert settings == [{}, {"max_tokens": 8192}]
    assert resp.result[0].response_metadata["stop_reason"] == "end_turn"


async def test_attachments_are_appended_not_persisted() -> None:
    sent: list[Any] = []

    async def handler(req: ModelRequest) -> ModelResponse:
        sent.append(req.messages)
        return ModelResponse(result=[AIMessage(content="ok")])

    todos = [{"content": "写测试", "status": "in_progress"}]
    history = [HumanMessage(content="开始"), *[AIMessage(content=f"step{i}") for i in range(9)]]

    def todo(state: Any) -> list[tuple[str, str]]:
        text = todo_reminder(state, after=8)
        return [("todo", text)] if text else []

    reminders = Reminders(budget_tokens=10_000, static=[("memory", "用户偏好中文")], sources=[todo])
    mw = _mw(reminders=reminders)
    await mw.awrap_model_call(_req(history, state={"todos": todos, "messages": history}), handler)
    last = sent[0][-1]
    assert isinstance(last, HumanMessage) and "<system-reminder" in last.content
    assert "用户偏好中文" in last.content and "写测试" in last.content
    assert len(history) == 10  # 原始消息列表没被改


async def test_usage_warning_reminder_near_limit() -> None:
    sent: list[Any] = []

    async def handler(req: ModelRequest) -> ModelResponse:
        sent.append(req.messages)
        return ModelResponse(result=[AIMessage(content="ok")])

    mw = _mw(context_window=10_000, warn_ratio=0.5, trigger_ratio=0.95)
    big = [HumanMessage(content="数据" * 8000)]
    await mw.awrap_model_call(_req(big), handler)
    assert 'name="context_usage"' in sent[0][-1].content


@pytest.mark.parametrize("ratio", [0.8])
def test_effective_window_reserves_output(ratio: float) -> None:
    budget = ContextBudget(context_window=100_000, max_output_tokens=16_384, compact_ratio=ratio)
    assert budget.effective == 100_000 - 16_384
    assert budget.compact_at == int((100_000 - 16_384) * ratio)


# ─────────────────────────────────────────────── 回合内压缩（单轮长任务）


def _single_turn(rounds: int) -> list[Any]:
    """一条用户消息 + 若干轮工具调用：Agent 最典型的形态。"""
    msgs: list[Any] = [HumanMessage(content="逐份阅读 30 份档案后回答问题", id="h0")]
    for i in range(rounds):
        cid = f"c{i}"
        msgs.append(
            AIMessage(
                content="",
                id=f"a{i}",
                tool_calls=[{"id": cid, "name": "read_file", "args": {"file_path": f"/f{i}.md"}}],
            )
        )
        msgs.append(ToolMessage(content=BULK, tool_call_id=cid, name="read_file", id=f"t{i}"))
    return msgs


def test_plan_split_within_turn_keeps_recent_rounds() -> None:
    from atlas_engine.kernel.context._split import plan_split_within_turn
    from atlas_engine.kernel.context.compactor import facts_from

    facts = facts_from(_single_turn(6))
    # 1 条用户消息 + 6 轮（每轮 2 条）：保留最近 3 轮 → 切在第 4 轮的开头（下标 7）
    assert plan_split_within_turn(facts, keep_recent_rounds=3) == 7
    assert plan_split_within_turn(facts_from(_single_turn(3)), keep_recent_rounds=3) == 0


async def test_single_long_turn_compacts_instead_of_overflowing() -> None:
    """★ 只按用户回合切的话，单轮长任务超过阈值就只能报上下文溢出（评测 atlas-eng/long-read）。"""
    persisted: list[Any] = []

    async def on_compacted(p: dict[str, Any]) -> None:
        persisted.append(p)

    mw = _mw(context_window=20_000, on_compacted=on_compacted)
    out = await mw.abefore_model({"messages": _single_turn(8)})
    assert out is not None
    msgs = out["messages"]
    assert msgs[0].id == REMOVE_ALL_MESSAGES
    assert msgs[1].content.startswith(SUMMARY_PREFIX)
    # 保留区从 assistant 开始：补一条平台附加的衔接，避免两条 assistant 相连
    assert isinstance(msgs[2], HumanMessage) and "不是用户说的话" in msgs[2].content
    assert [m.id for m in msgs[3:]] == ["a5", "t5", "a6", "t6", "a7", "t7"]
    assert persisted == []  # 回合内的摘要不落库
