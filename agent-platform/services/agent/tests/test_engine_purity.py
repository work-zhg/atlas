from __future__ import annotations

import subprocess
import sys

import pytest
from atlas_engine.contracts import InvalidSpec
from atlas_engine.contracts.events import TERMINAL_EVENTS, EventType, TraceEvent
from atlas_engine.contracts.spec import AgentSpec, CompactionSpec, ModelSpec, SubAgentSpec

FORBIDDEN = ("sqlalchemy", "fastapi", "redis", "alembic", "uvicorn", "pydantic_settings")


def test_engine_import_pulls_no_server_dependency() -> None:
    modules = ("contracts", "kernel", "runtime")
    code = (
        "import sys, importlib;"
        f"[importlib.import_module('atlas_engine.' + m) for m in {modules!r}];"
        f"bad=[m for m in {FORBIDDEN!r} if m in sys.modules];"
        "print(','.join(bad))"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    leaked = proc.stdout.strip()
    assert leaked == "", f"engine 泄漏了 server 侧依赖：{leaked}"


def test_model_params_are_not_judged_by_model_name() -> None:
    ModelSpec(model="claude-opus-5", params={"temperature": 0.2}).validate()
    ModelSpec(model="claude-fable-5", params={"thinking": "off", "effort": "max"}).validate()
    ModelSpec(model="qwen3-max", params={"enable_search": True}).validate()


def test_params_go_into_the_request_body() -> None:
    from atlas_engine.runtime.models import build_chat_model

    chat = build_chat_model(
        ModelSpec(model="m", params={"thinking": "off", "x": 1}),
        base_url="http://gw.invalid",
        api_key="k",
        request_timeout_s=10,
    )
    assert chat.model_kwargs == {
        "extra_body": {"params": {"thinking_display": "summarized", "thinking": "off", "x": 1}}
    }
    assert chat.thinking is None and chat.temperature is None


def test_max_output_tokens_must_be_positive() -> None:
    with pytest.raises(InvalidSpec, match="max_output_tokens"):
        ModelSpec(model="m", max_output_tokens=0).validate()


def test_compaction_rejects_target_above_trigger() -> None:
    with pytest.raises(InvalidSpec, match="target_ratio"):
        CompactionSpec(trigger_ratio=0.5, target_ratio=0.8).validate()


def test_compaction_defaults_valid() -> None:
    CompactionSpec().validate()


def _sub(name: str) -> SubAgentSpec:
    return SubAgentSpec(
        name=name,
        description="d",
        system_prompt="p",
        model=ModelSpec(model="claude-sonnet-5"),
    )


def test_agent_spec_rejects_duplicate_subagent_names() -> None:
    spec = AgentSpec(
        slug="a",
        name="A",
        system_prompt="p",
        model=ModelSpec(model="claude-opus-5"),
        subagents=(_sub("research"), _sub("research")),
    )
    with pytest.raises(InvalidSpec, match="唯一"):
        spec.validate()


def test_agent_spec_propagates_subagent_model_validation() -> None:
    bad = SubAgentSpec(
        name="x",
        description="d",
        system_prompt="p",
        model=ModelSpec(model="claude-opus-5", max_output_tokens=0),
    )
    spec = AgentSpec(
        slug="a",
        name="A",
        system_prompt="p",
        model=ModelSpec(model="claude-opus-5"),
        subagents=(bad,),
    )
    with pytest.raises(InvalidSpec, match="max_output_tokens"):
        spec.validate()


def _event(seq: int, type_: EventType) -> TraceEvent:
    from datetime import UTC, datetime
    from uuid import UUID

    return TraceEvent(
        seq=seq,
        run_id=UUID("11111111-1111-1111-1111-111111111111"),
        ts=datetime(2026, 8, 19, tzinfo=UTC),
        type=type_,
    )


def test_seq_must_start_at_one() -> None:
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        _event(0, EventType.RUN_STARTED)


def test_terminal_events_are_marked() -> None:
    assert _event(1, EventType.RUN_FINISHED).is_terminal
    assert _event(1, EventType.RUN_FAILED).is_terminal
    assert _event(1, EventType.RUN_CANCELLED).is_terminal
    assert not _event(1, EventType.MESSAGE_DELTA).is_terminal
    assert len(TERMINAL_EVENTS) == 3


def test_sse_frame_uses_seq_as_id() -> None:
    frame = _event(42, EventType.MESSAGE_DELTA).to_sse()
    assert frame.startswith("id: 42\n")
    assert "event: message.delta\n" in frame
    assert frame.endswith("\n\n")


def test_todos_updated_is_a_snapshot_contract() -> None:
    assert EventType.TODOS_UPDATED.value == "todos.updated"


def test_kernel_imports_from_the_host_only_via_contracts() -> None:
    import re
    from pathlib import Path

    kernel = (
        Path(__file__).resolve().parents[3] / "libs" / "engine" / "src" / "atlas_engine" / "kernel"
    )
    allowed = ("atlas_engine.kernel", "atlas_engine.contracts", "atlas_engine.i18n")
    pattern = re.compile(r"^\s*(?:from|import)\s+(atlas_engine[.\w]*)", re.M)
    offenders: list[str] = []
    for f in kernel.rglob("*.py"):
        for target in pattern.findall(f.read_text(encoding="utf-8")):
            if not target.startswith(allowed):
                offenders.append(f"{f.name} → {target}")
    assert offenders == [], f"kernel 越过 contracts 依赖了外层：{offenders}"


def test_cli_translation_pulls_no_infrastructure() -> None:
    modules = ("atlas_agent.cli.translate.acp_v1",)
    code = (
        "import sys, importlib;"
        f"[importlib.import_module(m) for m in {modules!r}];"
        f"bad=[m for m in {FORBIDDEN!r} if m in sys.modules];"
        "print(','.join(bad))"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=True)
    leaked = proc.stdout.strip()
    assert leaked == "", f"server 纯计算层拖进了基础设施：{leaked}"
