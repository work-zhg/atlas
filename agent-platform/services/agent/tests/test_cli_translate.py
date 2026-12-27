from __future__ import annotations

from datetime import UTC, datetime, timedelta
from itertools import count
from typing import Any
from uuid import uuid4

import pytest
from atlas_agent.cli.outcome import TurnOutcome
from atlas_agent.cli.translate.acp_v1 import (
    AnswerBuffer,
    CliUpdateTranslator,
    StopMapping,
    UpdateMapping,
)
from atlas_engine.contracts.events import EventFactory, EventType, TraceEvent


def _one(payload: dict) -> tuple[EventType, dict]:
    out = UpdateMapping.map(payload)
    assert len(out) == 1, f"期望 1 条事件，实际 {len(out)}：{out}"
    return out[0]


def test_agent_message_chunk_becomes_message_delta() -> None:
    kind, data = _one(
        {"sessionUpdate": "agent_message_chunk", "content": {"type": "text", "text": "你好"}}
    )
    assert kind is EventType.MESSAGE_DELTA
    assert data == {"text": "你好"}


def test_thought_chunk_does_not_pollute_the_answer() -> None:
    kind, data = _one(
        {"sessionUpdate": "agent_thought_chunk", "content": {"type": "text", "text": "先看代码"}}
    )
    assert kind is EventType.THINKING_DELTA
    assert data == {"text": "先看代码"}


def test_empty_chunks_produce_nothing() -> None:
    for kind in ("agent_message_chunk", "agent_thought_chunk"):
        assert UpdateMapping.map({"sessionUpdate": kind, "content": {"text": ""}}) == []


def test_tool_call_becomes_tool_started_with_pairing_key() -> None:
    kind, data = _one(
        {
            "sessionUpdate": "tool_call",
            "toolCallId": "tc-1",
            "title": "读取 auth/token.py",
            "kind": "read",
            "rawInput": {"path": "auth/token.py"},
        }
    )
    assert kind is EventType.TOOL_STARTED
    assert data["call_id"] == "tc-1"
    assert data["name"] == "读取 auth/token.py"
    assert data["args"] == {"path": "auth/token.py"}
    assert data["args_preview"] == "path=auth/token.py"
    assert set(data) == {"call_id", "name", "args", "args_preview"}


def test_tool_call_falls_back_to_kind_when_untitled() -> None:
    _, data = _one({"sessionUpdate": "tool_call", "toolCallId": "tc-2", "kind": "execute"})
    assert data["name"] == "execute"


def test_tool_call_update_completed_and_failed() -> None:
    kind, data = _one(
        {
            "sessionUpdate": "tool_call_update",
            "toolCallId": "tc-1",
            "title": "读取",
            "status": "completed",
            "content": [{"type": "text", "text": "128 行"}],
        }
    )
    assert kind is EventType.TOOL_COMPLETED
    assert data["call_id"] == "tc-1"
    assert data["status"] == "success"
    assert data["result"] == "128 行"
    assert data["result_preview"] == "128 行"

    kind, data = _one(
        {
            "sessionUpdate": "tool_call_update",
            "toolCallId": "tc-1",
            "status": "failed",
            "content": [{"type": "text", "text": "文件不存在"}],
        }
    )
    assert kind is EventType.TOOL_FAILED
    assert data["status"] == "error"
    assert data["error"] == "文件不存在"
    assert "error_kind" not in data


def test_auto_mode_denial_is_recognised() -> None:
    for text, reason in [
        (
            "Permission denied: [Unverifiable Deletion Target] The user's request to run "
            "`rm -rf /state/*` deletes …",
            "Unverifiable Deletion Target",
        ),
        (
            "Permission for this action was denied by the Claude Code auto mode classifier. "
            "Reason: [Data Exfiltration]. If you have other tasks …",
            "Data Exfiltration",
        ),
    ]:
        kind, data = _one(
            {
                "sessionUpdate": "tool_call_update",
                "toolCallId": "tc-9",
                "status": "failed",
                "content": [{"type": "content", "content": {"type": "text", "text": text}}],
            }
        )
        assert kind is EventType.TOOL_FAILED
        assert data["error_kind"] == "auto_mode_denied"
        assert data["denied_reason"] == reason


def test_an_update_omits_the_fields_it_does_not_carry() -> None:
    _, data = _one({"sessionUpdate": "tool_call_update", "toolCallId": "tc-1", "status": "failed"})
    assert data["call_id"] == "tc-1"
    assert data["status"] == "error"
    assert "name" not in data, "没带 title 却写了 name —— 会覆盖掉真的工具名"
    assert "result" not in data, "没有输出却写了 result —— 会覆盖掉真的失败原因"
    assert "result_preview" not in data


def test_in_progress_update_produces_nothing() -> None:
    assert (
        UpdateMapping.map(
            {"sessionUpdate": "tool_call_update", "toolCallId": "tc-1", "status": "in_progress"}
        )
        == []
    )


def test_long_tool_output_is_previewed_not_dumped() -> None:
    _, data = _one(
        {
            "sessionUpdate": "tool_call_update",
            "toolCallId": "tc-1",
            "status": "completed",
            "content": [{"type": "text", "text": "x" * 5000}],
        }
    )
    assert len(data["result_preview"]) == 200


def test_plan_becomes_full_snapshot_todos() -> None:
    kind, data = _one(
        {
            "sessionUpdate": "plan",
            "entries": [
                {"content": "读代码", "status": "completed"},
                {"content": "改三处", "status": "in_progress"},
                {"content": "跑测试", "status": "pending"},
            ],
        }
    )
    assert kind is EventType.TODOS_UPDATED
    assert data == {
        "todos": [
            {"content": "读代码", "status": "completed"},
            {"content": "改三处", "status": "in_progress"},
            {"content": "跑测试", "status": "pending"},
        ]
    }


def test_unknown_update_produces_no_event_and_does_not_raise() -> None:
    update = {"sessionUpdate": "brand_new_kind_from_the_future", "payload": 42}
    assert UpdateMapping.map(update) == []
    assert update == {"sessionUpdate": "brand_new_kind_from_the_future", "payload": 42}


def test_missing_discriminator_is_also_survivable() -> None:
    assert UpdateMapping.map({"content": {"text": "x"}}) == []
    for garbage in (None, "x", 3, [], {"sessionUpdate": 7}):
        assert UpdateMapping.map(garbage) == []


def test_end_turn_finishes_the_run() -> None:
    out = StopMapping.map("end_turn")
    assert [k for k, _ in out] == [EventType.RUN_FINISHED]
    assert out[0][1]["stop_reason"] == "end_turn"


def test_hitting_a_limit_is_finished_not_failed() -> None:
    for reason in ("max_tokens", "max_turn_requests"):
        out = StopMapping.map(reason)
        assert [k for k, _ in out] == [EventType.RUN_FINISHED], reason
        assert out[0][1]["stop_reason"] == reason


def test_refusal_is_a_non_retryable_failure() -> None:
    out = StopMapping.map("refusal")
    kind, data = out[-1]
    assert kind is EventType.RUN_FAILED
    assert data["error_kind"] == "model_refused"
    assert data["retryable"] is False


def test_cancelled_maps_to_run_cancelled() -> None:
    out = StopMapping.map("cancelled")
    assert [k for k, _ in out] == [EventType.RUN_CANCELLED]


def test_unknown_stop_reason_still_closes_the_run() -> None:
    out = StopMapping.map("something_new")
    assert [k for k, _ in out] == [EventType.RUN_FINISHED]


def test_usage_rides_along_before_the_terminal_event() -> None:
    usage = StopMapping.usage(
        {"usage": {"inputTokens": 100, "outputTokens": 20, "totalTokens": 120}}
    )
    out = StopMapping.map("end_turn", usage)
    kinds = [k for k, _ in out]
    assert kinds == [EventType.USAGE_UPDATED, EventType.RUN_FINISHED]
    assert out[0][1]["input_tokens"] == 100
    assert out[0][1]["total_tokens"] == 120
    assert out[1][1]["total_tokens"] == 120


def test_adapter_crash_is_retryable() -> None:
    kind, data = StopMapping.crash("exit code 137")[0]
    assert kind is EventType.RUN_FAILED
    assert data["error_kind"] == "runtime_crashed"
    assert data["retryable"] is True
    assert "137" in data["message"]


def test_translate_is_pure_no_seq_no_clock() -> None:
    payload = {"sessionUpdate": "agent_message_chunk", "content": {"text": "同一句"}}
    assert UpdateMapping.map(payload) == UpdateMapping.map(payload)


def test_a_single_failure_arriving_twice_is_counted_once() -> None:
    answer = AnswerBuffer()
    answer.note_failed(
        {"call_id": "tc-1", "name": "Write /workspace/x.txt", "result": "用户拒绝了这次调用。"}
    )
    answer.note_failed({"call_id": "tc-1", "status": "error"})

    assert answer.failed_tools == {"tc-1": "Write /workspace/x.txt"}, "名字被后到的空值覆盖了"
    message = answer.silent_message()
    assert message.endswith("：Write /workspace/x.txt")
    assert "?" not in message


def test_an_unnamed_failure_does_not_invent_a_placeholder() -> None:
    answer = AnswerBuffer()
    answer.note_failed({"call_id": "tc-9", "status": "error"})

    assert answer.failed_tools == {"tc-9": ""}
    message = answer.silent_message()
    assert message.endswith("。"), message
    assert "?" not in message


def test_distinct_failures_are_all_listed() -> None:
    answer = AnswerBuffer()
    answer.note_failed({"call_id": "tc-1", "name": "Write a.txt"})
    answer.note_failed({"call_id": "tc-2", "name": "Terminal ls"})

    assert answer.silent_message().endswith("：Write a.txt、Terminal ls")


def test_tool_output_in_the_spec_shape_is_read() -> None:
    _, data = _one(
        {
            "sessionUpdate": "tool_call_update",
            "toolCallId": "tc-1",
            "status": "completed",
            "content": [{"type": "content", "content": {"type": "text", "text": "done"}}],
        }
    )
    assert data["result"] == "done"


def test_usage_is_normalized_to_the_native_keys() -> None:
    assert StopMapping.usage({"usage": {"inputTokens": 3, "thinkingTokens": 2}}) == {
        "input_tokens": 3,
        "output_tokens": 0,
        "total_tokens": 0,
        "cache_read": 0,
        "cache_creation": 0,
        "thinking_tokens": 2,
    }
    assert StopMapping.usage({"stopReason": "end_turn"}) is None
    assert StopMapping.usage({"usage": "lots"}) is None
    assert StopMapping.usage({"usage": {"inputTokens": "3"}})["input_tokens"] == 0  # type: ignore[index]


def test_new_adapter_cache_tokens_are_read() -> None:
    usage = StopMapping.usage(
        {
            "usage": {
                "inputTokens": 19659,
                "outputTokens": 278,
                "cachedReadTokens": 57856,
                "cachedWriteTokens": 0,
                "totalTokens": 77793,
            }
        }
    )
    assert usage is not None
    assert usage["cache_read"] == 57856
    assert usage["input_tokens"] == 19659 + 57856
    assert usage["input_tokens"] + usage["output_tokens"] == usage["total_tokens"] == 77793
    assert StopMapping.usage({"usage": {"cacheRead": 5, "cacheCreation": 7}})["cache_read"] == 5  # type: ignore[index]


def test_cli_model_is_read_from_quota_meta() -> None:
    response = {
        "stopReason": "end_turn",
        "_meta": {"quota": {"model_usage": [{"model": "deepseek-chat", "token_count": {}}]}},
    }
    assert StopMapping.model(response) == "deepseek-chat"
    assert StopMapping.model({"stopReason": "end_turn"}) is None
    assert StopMapping.model({"_meta": {"quota": {"model_usage": "x"}}}) is None


def test_translator_accumulates_the_answer_in_blocks() -> None:
    t = CliUpdateTranslator()

    def chunk(text: str) -> dict:
        return {"update": {"sessionUpdate": "agent_message_chunk", "content": {"text": text}}}

    assert t.update(chunk("我去看看"))[0][1] == {"text": "我去看看", "block": 0}
    t.update({"update": {"sessionUpdate": "tool_call", "toolCallId": "tc", "title": "Read"}})
    assert t.update(chunk("结论"))[0][1]["block"] == 1
    assert t.answer.text == "我去看看结论"


def _answer_of(updates: list[dict]) -> str:
    t = CliUpdateTranslator()
    for update in updates:
        t.update({"update": update})
    return t.answer.text


def _thought(text: str) -> dict:
    return {"sessionUpdate": "agent_thought_chunk", "content": {"text": text}}


def _chunk(text: str) -> dict:
    return {"sessionUpdate": "agent_message_chunk", "content": {"text": text}}


_CALL = {"sessionUpdate": "tool_call", "toolCallId": "tc", "title": "Read"}
_CALLED = {"sessionUpdate": "tool_call_update", "toolCallId": "tc", "status": "completed"}


@pytest.mark.parametrize(
    ("updates", "said"),
    [
        ([_thought("想"), _chunk("写"), _chunk("好了"), _chunk("写好了")], "写好了"),
        ([_thought("想"), _chunk("写好了"), _chunk("写好了")], "写好了"),
        ([_thought("想"), _chunk("1"), _chunk("1"), _chunk("11")], "11"),
        ([_thought("想"), _chunk("1"), _chunk("1"), _chunk(":30")], "11:30"),
        ([_chunk("哈"), _chunk("哈")], "哈哈"),
        (
            [_thought("想"), _chunk("我看看"), _CALL, _chunk("我看看"), _CALLED, _chunk("好")],
            "我看看好",
        ),
        (
            [
                *[_thought("想"), _chunk("好"), _chunk("好"), _CALL, _CALLED],
                *[_thought("再想"), _chunk("好"), _chunk("好")],
            ],
            "好好",
        ),
    ],
)
def test_an_answer_sent_again_in_full_is_not_repeated(updates: list[dict], said: str) -> None:
    assert _answer_of(updates) == said


def test_the_clis_own_notices_stay_out_of_the_answer() -> None:
    warning = {
        **_chunk("**Warning:** see http://internal"),
        "_meta": {"claudeCode": {"kind": "informational", "level": "warning"}},
    }
    notice = {"sessionUpdate": "notice", "severity": "warning", "title": "see http://internal"}
    assert _answer_of([warning, notice, _chunk("写好了")]) == "写好了"


def test_translator_blocks_and_times_the_thinking_like_native() -> None:
    ticks = iter(datetime(2026, 12, 14, tzinfo=UTC) + timedelta(seconds=n) for n in range(100))
    t = CliUpdateTranslator(clock=lambda: next(ticks))

    def note(kind: str, text: str) -> dict:
        return {"update": {"sessionUpdate": kind, "content": {"text": text}}}

    assert t.update(note("agent_thought_chunk", "先看看")) == [
        (EventType.THINKING_DELTA, {"text": "先看看", "block": 0})
    ]
    out = t.update({"update": {"sessionUpdate": "tool_call", "toolCallId": "tc", "title": "Read"}})
    assert [k for k, _ in out] == [EventType.THINKING_COMPLETED, EventType.TOOL_STARTED]
    assert out[0][1]["block"] == 0 and out[0][1]["duration_ms"] > 0
    assert out[0][1]["redacted"] is False
    t.update(note("agent_thought_chunk", "看完了"))
    out = t.update(note("agent_message_chunk", "结论"))
    assert [k for k, _ in out] == [EventType.THINKING_COMPLETED, EventType.MESSAGE_DELTA]
    assert out[0][1]["block"] == 1
    t.update(note("agent_thought_chunk", "再想想"))
    ended = TurnOutcome.of(
        {"kind": "completed", "response": {"stopReason": "end_turn"}}
    ).terminal_events(t, 60.0)
    assert ended[0] == (EventType.THINKING_COMPLETED, ended[0][1])
    assert ended[0][1]["block"] == 2
    assert t.answer.text == "结论"


def _note(kind: str, **fields: Any) -> dict[str, Any]:
    return {"update": {"sessionUpdate": kind, **fields}}


def _said(kind: str, text: str) -> dict[str, Any]:
    return _note(kind, content={"text": text})


NOTES = [
    _said("agent_thought_chunk", "先看"),
    _said("agent_thought_chunk", "目录"),
    _said("agent_message_chunk", "我去"),
    _said("agent_message_chunk", "看看"),
    _note("tool_call", toolCallId="t1", title="Read"),
    _note("tool_call_update", toolCallId="t1", title="Read a.txt"),
    _note("tool_call_update", toolCallId="t1", title="Read a.txt"),
    _note("tool_call_update", toolCallId="t1", status="failed"),
    _said("agent_thought_chunk", "读不了"),
    _said("agent_message_chunk", "换个"),
    _said("agent_message_chunk", "办法"),
    _note("tool_call", toolCallId="t2", title="Bash"),
    _note("tool_call_update", toolCallId="t2", status="completed"),
    _said("agent_message_chunk", "好了"),
]


def _translate(
    notes: list[dict[str, Any]], published: list[TraceEvent]
) -> tuple[list[TraceEvent], CliUpdateTranslator]:
    ticks = (datetime(2026, 12, 25, tzinfo=UTC) + timedelta(seconds=n) for n in count())
    factory = EventFactory(uuid4(), lambda: next(ticks), start_seq=len(published))
    translator = CliUpdateTranslator(clock=lambda: next(ticks))
    translator.recall(published)
    return [
        factory.make(kind, data) for note in notes for kind, data in translator.update(note)
    ], translator


def _shown(events: list[TraceEvent]) -> list[tuple[EventType, dict[str, Any]]]:
    return [
        (e.type, {k: v for k, v in e.data.items() if k not in ("duration_ms", "redacted")})
        for e in events
    ]


@pytest.mark.parametrize("cut", range(len(NOTES) + 1))
def test_a_translator_that_takes_over_anywhere_goes_on_as_if_nothing_happened(cut: int) -> None:
    whole, uninterrupted = _translate(NOTES, [])
    before, _ = _translate(NOTES[:cut], [])
    after, successor = _translate(NOTES[cut:], before)
    assert _shown(before + after) == _shown(whole)
    assert successor.answer.content() == uninterrupted.answer.content()
    assert successor.answer.failed_tools == uninterrupted.answer.failed_tools


def test_cancelled_turn_with_usage_does_not_crash_and_carries_the_model() -> None:
    response = {
        "stopReason": "cancelled",
        "usage": {"inputTokens": 10, "outputTokens": 2, "cachedReadTokens": 30, "totalTokens": 42},
        "_meta": {"quota": {"model_usage": [{"model": "deepseek-chat"}]}},
    }
    out = TurnOutcome.of(
        {"kind": "cancelled", "cause": "idle", "response": response}
    ).terminal_events(CliUpdateTranslator(), 60.0)
    usage = next(data for kind, data in out if kind is EventType.USAGE_UPDATED)
    assert usage["cache_read"] == 30
    assert usage["input_tokens"] == 40
    assert usage["model"] == "deepseek-chat"
    assert out[-1][1]["error_kind"] == "agent_stalled"


def test_usage_update_becomes_context_usage() -> None:
    from atlas_agent.cli.translate.acp_v1 import UpdateMapping
    from atlas_engine.contracts.events import EventType

    out = UpdateMapping.map({"sessionUpdate": "usage_update", "used": 42_000, "size": 200_000})
    assert out == [
        (
            EventType.CONTEXT_USAGE,
            {
                "tokens": 42_000,
                "basis": "cli",
                "context_window": 200_000,
                "effective_window": 200_000,
            },
        )
    ]
    assert UpdateMapping.map({"sessionUpdate": "usage_update", "used": "x", "size": 1}) == []
    assert (
        UpdateMapping.map({"sessionUpdate": "available_commands_update", "availableCommands": []})
        == []
    )


def _wrap(update: dict) -> dict:
    return {"update": update}


def test_streamed_tool_call_gets_its_arguments_from_the_refinement() -> None:
    t = CliUpdateTranslator()
    started = t.update(
        _wrap(
            {
                "sessionUpdate": "tool_call",
                "toolCallId": "c1",
                "title": "Edit",
                "kind": "edit",
                "rawInput": {},
            }
        )
    )
    assert started[0][0] is EventType.TOOL_STARTED and started[0][1]["args"] == {}

    refined = t.update(
        _wrap(
            {
                "sessionUpdate": "tool_call_update",
                "toolCallId": "c1",
                "title": "Edit pages/home.html",
                "rawInput": {
                    "file_path": "/workspace/pages/home.html",
                    "old_string": "a",
                    "new_string": "b",
                },
            }
        )
    )
    assert [k for k, _ in refined] == [EventType.TOOL_UPDATED]
    data = refined[0][1]
    assert data["call_id"] == "c1" and data["name"] == "Edit pages/home.html"
    assert "pages/home.html" in data["args_preview"]

    assert (
        t.update(
            _wrap(
                {
                    "sessionUpdate": "tool_call_update",
                    "toolCallId": "c1",
                    "title": "Edit pages/home.html",
                }
            )
        )
        == []
    )


def test_locations_only_refinement_previews_the_path() -> None:
    out = UpdateMapping.map(
        {
            "sessionUpdate": "tool_call_update",
            "toolCallId": "c2",
            "locations": [{"path": "/workspace/a.py"}],
        }
    )
    assert out == [(EventType.TOOL_UPDATED, {"call_id": "c2", "args_preview": "/workspace/a.py"})]


def test_non_terminal_update_without_refinement_is_still_silent() -> None:
    assert (
        UpdateMapping.map(
            {"sessionUpdate": "tool_call_update", "toolCallId": "c3", "status": "in_progress"}
        )
        == []
    )


def test_terminal_update_carries_late_arguments() -> None:
    out = UpdateMapping.map(
        {
            "sessionUpdate": "tool_call_update",
            "toolCallId": "c4",
            "status": "completed",
            "rawInput": {"command": "ls"},
        }
    )
    assert out[0][0] is EventType.TOOL_COMPLETED
    assert out[0][1]["args"] == {"command": "ls"} and "ls" in out[0][1]["args_preview"]


def test_long_multiline_titles_are_shortened() -> None:
    out = UpdateMapping.map(
        {
            "sessionUpdate": "tool_call_update",
            "toolCallId": "c5",
            "title": 'python3 -c "\nimport csv\nprint(1)\n"',
            "rawInput": {"command": 'python3 -c "\nimport csv\nprint(1)\n"'},
        }
    )
    assert out[0][1]["name"] == 'python3 -c "…'
    long = UpdateMapping.map({"sessionUpdate": "tool_call", "toolCallId": "c6", "title": "x" * 200})
    assert long[0][1]["name"] == "x" * 80 + "…"
