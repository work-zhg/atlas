from __future__ import annotations

from atlas_engine.contracts.messages import KIND_CHAT, KIND_TOOL_RESULT, StoredMessage
from atlas_engine.kernel.context.compactor import facts_from
from atlas_engine.runtime.messages import from_storage, to_storage
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage


def _ai_with_call(text: str, call_id: str, name: str = "write_file") -> AIMessage:
    return AIMessage(
        content=[{"type": "text", "text": text}],
        tool_calls=[{"type": "tool_call", "id": call_id, "name": name, "args": {"path": "a.txt"}}],
    )


def test_tool_calls_become_tool_use_blocks_on_the_assistant_turn() -> None:
    stored = to_storage(
        [
            _ai_with_call("我来写这个文件", "toolu_1"),
            ToolMessage(content="ok", tool_call_id="toolu_1"),
        ]
    )

    assert [(s.role, s.kind) for s in stored] == [
        ("assistant", KIND_CHAT),
        ("user", KIND_TOOL_RESULT),
    ]
    assistant = stored[0]
    assert assistant.content[0] == {"type": "text", "text": "我来写这个文件"}
    assert assistant.content[1]["type"] == "tool_use"
    assert assistant.content[1]["id"] == "toolu_1"
    assert assistant.content[1]["input"] == {"path": "a.txt"}


def test_tool_calls_are_synthesized_from_the_field_not_read_from_content() -> None:
    openai_shaped = AIMessage(
        content="我来写这个文件",
        tool_calls=[{"type": "tool_call", "id": "call_1", "name": "write_file", "args": {}}],
    )
    stored = to_storage([openai_shaped, ToolMessage(content="ok", tool_call_id="call_1")])

    types = [b["type"] for b in stored[0].content]
    assert types == ["text", "tool_use"]


def test_a_batch_of_tool_results_stays_in_one_user_turn() -> None:
    stored = to_storage(
        [
            AIMessage(
                content=[],
                tool_calls=[
                    {"type": "tool_call", "id": "a", "name": "read_file", "args": {}},
                    {"type": "tool_call", "id": "b", "name": "read_file", "args": {}},
                ],
            ),
            ToolMessage(content="1", tool_call_id="a"),
            ToolMessage(content="2", tool_call_id="b"),
        ]
    )

    assert len(stored) == 2
    assert stored[1].kind == KIND_TOOL_RESULT
    assert [b["tool_use_id"] for b in stored[1].content] == ["a", "b"]


def test_thinking_blocks_survive() -> None:
    message = AIMessage(
        content=[
            {"type": "thinking", "thinking": "", "signature": "sig-abc"},
            {"type": "text", "text": "好"},
        ],
        tool_calls=[{"type": "tool_call", "id": "t1", "name": "ls", "args": {}}],
    )
    stored = to_storage([message, ToolMessage(content="ok", tool_call_id="t1")])

    thinking = [b for b in stored[0].content if b["type"] == "thinking"]
    assert thinking == [{"type": "thinking", "thinking": "", "signature": "sig-abc"}]


def test_error_status_becomes_is_error() -> None:
    stored = to_storage(
        [
            _ai_with_call("试试", "t1"),
            ToolMessage(content="boom", tool_call_id="t1", status="error"),
        ]
    )
    assert stored[1].content[0]["is_error"] is True


def test_images_in_tool_results_are_not_stored_only_where_they_are() -> None:
    shot = ToolMessage(
        content=[{"type": "image", "base64": "iVBOR" * 1000, "mime_type": "image/png"}],
        tool_call_id="t1",
        additional_kwargs={"read_file_path": "/data/look-1.png"},
    )
    stored = to_storage([_ai_with_call("看一眼", "t1", name="read_file"), shot])

    text = stored[1].content[0]["content"]
    assert "iVBOR" not in text
    assert "/data/look-1.png" in text
    restored = from_storage(stored)[1]
    assert isinstance(restored, ToolMessage)
    assert restored.content == text


def test_text_blocks_in_tool_results_are_stored_as_text() -> None:
    stored = to_storage(
        [
            _ai_with_call("查一下", "t1", name="search"),
            ToolMessage(
                content=[{"type": "text", "text": "第一条"}, {"type": "text", "text": "第二条"}],
                tool_call_id="t1",
            ),
        ]
    )
    assert stored[1].content[0]["content"] == "第一条\n第二条"


def test_system_and_remove_messages_are_not_stored() -> None:
    from langchain_core.messages import RemoveMessage, SystemMessage

    stored = to_storage(
        [SystemMessage(content="你是助手"), RemoveMessage(id="x"), HumanMessage(content="在吗")]
    )
    assert [(s.role, s.kind) for s in stored] == [("user", KIND_CHAT)]


def test_a_tool_call_with_no_result_gets_one_synthesized() -> None:
    stored = to_storage([_ai_with_call("我来写", "toolu_1")])

    assert len(stored) == 2, "缺的那条 tool_result 必须被补上"
    assert stored[1].kind == KIND_TOOL_RESULT
    assert stored[1].content[0]["tool_use_id"] == "toolu_1"
    assert stored[1].content[0]["is_error"] is True


def test_partial_results_are_topped_up_in_place() -> None:
    stored = to_storage(
        [
            AIMessage(
                content=[],
                tool_calls=[
                    {"type": "tool_call", "id": "a", "name": "ls", "args": {}},
                    {"type": "tool_call", "id": "b", "name": "ls", "args": {}},
                ],
            ),
            ToolMessage(content="1", tool_call_id="a"),
        ]
    )

    assert len(stored) == 2
    assert [b["tool_use_id"] for b in stored[1].content] == ["a", "b"]
    assert stored[1].content[0]["is_error"] is False
    assert stored[1].content[1]["is_error"] is True


def test_every_tool_use_has_a_result_after_a_multi_round_interruption() -> None:
    stored = to_storage(
        [
            _ai_with_call("第一步", "t1"),
            ToolMessage(content="ok", tool_call_id="t1"),
            _ai_with_call("第二步", "t2"),
        ]
    )

    uses = [b["id"] for s in stored for b in s.content if b.get("type") == "tool_use"]
    results = [
        b["tool_use_id"] for s in stored for b in s.content if b.get("type") == "tool_result"
    ]
    assert sorted(uses) == sorted(results) == ["t1", "t2"]


def test_round_trip_preserves_tool_calls() -> None:
    original = [
        _ai_with_call("我来写这个文件", "toolu_1"),
        ToolMessage(content="ok", tool_call_id="toolu_1", name="write_file"),
        AIMessage(content=[{"type": "text", "text": "写好了"}]),
    ]
    restored = from_storage(to_storage(original))

    assert isinstance(restored[0], AIMessage)
    assert [c["id"] for c in restored[0].tool_calls] == ["toolu_1"]
    assert restored[0].tool_calls[0]["args"] == {"path": "a.txt"}
    assert isinstance(restored[1], ToolMessage)
    assert restored[1].tool_call_id == "toolu_1"
    assert restored[1].name == "write_file"
    assert isinstance(restored[2], AIMessage)


def test_restored_assistant_keeps_tool_use_out_of_content() -> None:
    restored = from_storage(
        to_storage([_ai_with_call("写", "t1"), ToolMessage(content="ok", tool_call_id="t1")])
    )

    blocks = restored[0].content
    assert isinstance(blocks, list)
    assert [b["type"] for b in blocks] == ["text"]
    assert restored[0].tool_calls


def test_error_results_round_trip_to_error_status() -> None:
    restored = from_storage(
        [
            StoredMessage(
                role="user",
                kind=KIND_TOOL_RESULT,
                content=[
                    {
                        "type": "tool_result",
                        "tool_use_id": "t1",
                        "content": "boom",
                        "is_error": True,
                    }
                ],
            )
        ]
    )
    assert isinstance(restored[0], ToolMessage)
    assert restored[0].status == "error"


def test_legacy_rows_without_tool_blocks_still_load() -> None:
    restored = from_storage(
        [
            StoredMessage(role="user", kind=KIND_CHAT, content=[{"type": "text", "text": "在吗"}]),
            StoredMessage(
                role="assistant", kind=KIND_CHAT, content=[{"type": "text", "text": "在"}]
            ),
        ]
    )
    assert isinstance(restored[0], HumanMessage)
    assert isinstance(restored[1], AIMessage)
    assert restored[1].tool_calls == []


def test_row_identity_goes_to_the_first_message_of_the_row_only() -> None:
    restored = from_storage(
        [
            StoredMessage(
                role="user",
                kind=KIND_CHAT,
                content=[{"type": "text", "text": "读两个文件"}],
                ref="row-q",
            ),
            StoredMessage(
                role="user",
                kind=KIND_TOOL_RESULT,
                content=[
                    {"type": "tool_result", "tool_use_id": "t1", "content": "a"},
                    {"type": "tool_result", "tool_use_id": "t2", "content": "b"},
                ],
                ref="row-results",
            ),
            StoredMessage(
                role="assistant", kind=KIND_CHAT, content=[{"type": "text", "text": "好"}]
            ),
        ]
    )
    assert [m.id for m in restored] == ["row-q", "row-results", None, None]


def test_bare_strings_in_content_are_text() -> None:
    thinking = {"type": "thinking", "thinking": "想", "signature": "s"}
    content: list[str | dict[str, str]] = ["", thinking, "答案"]
    (stored,) = to_storage([AIMessage(content=content)])  # type: ignore[arg-type]
    assert stored.content == [thinking, {"type": "text", "text": "答案"}]


def test_message_with_thinking_and_bare_text_is_not_thinking_only() -> None:
    thinking = {"type": "thinking", "thinking": "想", "signature": "s"}
    facts = facts_from([AIMessage(content=[thinking]), AIMessage(content=[thinking, "答案"])])
    assert [f.is_thinking_only for f in facts] == [True, False]
