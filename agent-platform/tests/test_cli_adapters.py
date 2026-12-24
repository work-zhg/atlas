"""CLI 类型的登记：没登记的保存时就拒绝，已经存进去的跑之前说清楚。不连库。"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from atlas_agent.cli.capabilities import CliCapabilityAssembly
from atlas_agent.domain.cli_adapters import CliModel, UnknownCli, cli_adapter
from atlas_agent.errors import CapabilityUnavailable
from atlas_agent.ops.setup import GeneralAgentTemplate
from atlas_agent.schemas.agent import AgentSpecIn
from atlas_agent.services.agent import AgentService
from atlas_agent.services.agent_templates import agent_templates
from atlas_engine.contracts import InvalidSpec
from atlas_engine.contracts.spec import CliSpec, ModelSpec

_CLI = {"adapter": "x", "image": "img"}


def _validate(spec: dict[str, Any]) -> None:
    service = AgentService.__new__(AgentService)
    service._settings = None
    service._validate(AgentSpecIn.model_validate(spec), slug="a", name="a")


def _cli_spec(cli_type: str) -> dict[str, Any]:
    return {"model": {"model": "m"}, "kind": "cli", "cli": {"cli_type": cli_type, **_CLI}}


def test_an_unknown_cli_cannot_be_saved() -> None:
    _validate(_cli_spec("claude-code"))
    with pytest.raises(InvalidSpec, match="不支持的 CLI 类型「codex」，可选：claude-code"):
        _validate(_cli_spec("codex"))


def test_an_unknown_cli_cannot_hide_in_a_subagent() -> None:
    sub = {"name": "coder", "description": "写代码", **_cli_spec("codex")}
    with pytest.raises(InvalidSpec, match="codex"):
        _validate({"model": {"model": "m"}, "tool_names": ["task"], "subagents": [sub]})


def test_the_template_uses_a_known_cli() -> None:
    [coder] = [t for t in agent_templates(GeneralAgentTemplate()) if t.spec.cli]
    assert coder.spec.cli is not None
    cli_adapter(coder.spec.cli.cli_type)


async def test_an_agent_saved_before_says_why_it_cannot_run() -> None:
    """原来不取模型也不报错，只能从 CLI 自己的报错里倒查。"""
    assembly = CliCapabilityAssembly(SimpleNamespace(), None)  # type: ignore[arg-type]
    spec = SimpleNamespace(
        cli=CliSpec(cli_type="codex", adapter="x", image="img"),
        model=ModelSpec(model="m"),
        name="a",
    )
    with pytest.raises(CapabilityUnavailable, match="codex"):
        await assembly._model(SimpleNamespace(spec=spec))  # type: ignore[arg-type]


def test_claude_code_points_every_alias_at_the_same_model() -> None:
    env = cli_adapter("claude-code").model_env(
        CliModel("https://gw", "sk-secret", "m-1", "m-1", {"X-Agent": "a"}, prompt_cache=False)
    )
    assert env["ANTHROPIC_BASE_URL"] == "https://gw"
    assert {v for k, v in env.items() if k.endswith("_MODEL")} == {"m-1"}
    assert env["ANTHROPIC_CUSTOM_HEADERS"] == "X-Agent: a"
    assert env["DISABLE_PROMPT_CACHING"] == "1"
    # Key 不在里面：由拉起脚本单独放
    assert "sk-secret" not in str(env)


def test_unknown_type_lists_what_is_supported() -> None:
    with pytest.raises(UnknownCli, match="claude-code"):
        cli_adapter("")
