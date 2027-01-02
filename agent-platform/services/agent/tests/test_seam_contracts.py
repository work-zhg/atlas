from __future__ import annotations

from atlas_engine import contracts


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


def test_contracts_exports_are_importable_and_declared() -> None:
    for name in contracts.__all__:
        assert getattr(contracts, name, None) is not None, f"contracts.{name} 不可用"
