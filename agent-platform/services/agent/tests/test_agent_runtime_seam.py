from __future__ import annotations

import inspect

from atlas_agent.executor import segment
from atlas_agent.executor.runtime import AgentRuntime, NativeRuntime, select_runtime


def test_native_runtime_satisfies_the_protocol_structurally() -> None:
    assert isinstance(NativeRuntime(assembly=None), AgentRuntime)  # type: ignore[arg-type]


def test_run_turn_is_an_async_generator_not_a_coroutine() -> None:
    assert inspect.isasyncgenfunction(NativeRuntime.run_turn)


def test_run_turn_takes_per_run_plumbing_as_parameters() -> None:
    params = inspect.signature(NativeRuntime.run_turn).parameters
    assert set(params) == {"self", "segment", "run_id", "redis", "relay", "journal", "yielding"}
    for name in ("run_id", "redis", "relay", "journal", "yielding"):
        assert params[name].kind is inspect.Parameter.KEYWORD_ONLY, name


def test_executor_asks_which_runtime_exactly_once() -> None:
    src = inspect.getsource(segment.SegmentExecution)
    assert src.count("self._runtimes.select(") == 1
    assert inspect.getsource(segment.RuntimeRegistry.select).count("select_runtime(") == 1


def test_runtime_does_not_persist_publish_or_unlock() -> None:
    src = inspect.getsource(NativeRuntime)
    for forbidden in ("relay.publish", "_persist", "release_thread_lock", "archive_events"):
        assert forbidden not in src, f"NativeRuntime 越界做了 {forbidden}"


def _prepared(kind: str):
    from types import SimpleNamespace

    return SimpleNamespace(spec=SimpleNamespace(kind=kind, slug="a"))


def test_select_runtime_dispatches_on_kind() -> None:
    native = NativeRuntime(assembly=None)  # type: ignore[arg-type]
    cli = object()
    assert select_runtime(_prepared("native"), native=native, cli=cli) is native  # type: ignore[arg-type]
    assert select_runtime(_prepared("cli"), native=native, cli=cli) is cli  # type: ignore[arg-type]


def test_cli_without_a_runtime_is_a_loud_error() -> None:
    import pytest
    from atlas_engine.contracts import InvalidSpec

    native = NativeRuntime(assembly=None)  # type: ignore[arg-type]
    with pytest.raises(InvalidSpec):
        select_runtime(_prepared("cli"), native=native)
