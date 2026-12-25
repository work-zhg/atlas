from __future__ import annotations

from atlas_engine import contracts
from atlas_engine.runtime.tool_registry import SUBAGENT_TOOL


def test_task_tool_name_matches_the_event_discriminator() -> None:
    from atlas_engine.kernel.middleware.subagents import _build_task_tool

    tool = _build_task_tool([{"name": "coder", "description": "写代码", "system_prompt": "x"}])
    assert tool.name == SUBAGENT_TOOL


def test_spawner_protocol_is_published_from_one_place() -> None:
    from atlas_engine.kernel.middleware import subagents

    assert contracts.SubAgentSpawner is subagents.SubAgentSpawner


def test_subagent_service_satisfies_the_protocol() -> None:
    from types import SimpleNamespace
    from uuid import uuid4

    from atlas_agent.services.subagent import SubAgentService
    from atlas_engine.contracts.spec import AgentSpec, ModelSpec

    thread = SimpleNamespace(thread_uuid=uuid4(), agent_uuid=uuid4(), created_by_uuid=uuid4())
    service = SubAgentService(
        None,  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        None,  # type: ignore[arg-type]
        parent_run_id=uuid4(),
        parent_thread=thread,  # type: ignore[arg-type]
        parent_spec=AgentSpec(
            slug="a", name="a", system_prompt="", model=ModelSpec(model="claude-sonnet-5")
        ),
        agent_version_id=uuid4(),
    )
    assert isinstance(service, contracts.SubAgentSpawner)


def test_runner_state_keys_exist_in_kernel_schemas() -> None:
    from atlas_engine.kernel.middleware.todo import TodoListMiddleware

    todo_keys = TodoListMiddleware().state_schema.__annotations__
    assert "todos" in todo_keys, "待办状态键变了，runner 的 todos.updated 会静默消失"


def test_contracts_exports_are_importable_and_declared() -> None:
    for name in contracts.__all__:
        assert getattr(contracts, name, None) is not None, f"contracts.{name} 不可用"
