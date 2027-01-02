from __future__ import annotations

from dataclasses import replace

import pytest
from atlas_engine.contracts import InvalidSpec
from atlas_engine.contracts.spec import (
    AgentSpec,
    CompactionSpec,
    LimitSpec,
    ModelSpec,
    SkillRefSpec,
    SubAgentSpec,
    spec_for_subagent,
)
from atlas_engine.contracts.tool_names import ASK_USER_QUESTION

MODEL = ModelSpec(model="claude-sonnet-5")
HAIKU = ModelSpec(model="claude-haiku-4-5")


def _parent(**sub_kwargs) -> AgentSpec:
    return AgentSpec(
        slug="assistant",
        name="助理",
        system_prompt="你是主 agent",
        model=MODEL,
        tool_names=("filesystem", "bash"),
        skills=(SkillRefSpec("writing", 3),),
        limits=LimitSpec(max_steps=17, timeout_s=99),
        compaction=CompactionSpec(trigger_ratio=0.8, target_ratio=0.3),
        subagents=(
            SubAgentSpec(
                name="coder",
                description="写代码",
                system_prompt="你是 coder",
                model=HAIKU,
                tool_names=("filesystem",),
                **sub_kwargs,
            ),
        ),
    )


def test_child_spec_is_a_full_agent_spec() -> None:
    child = spec_for_subagent(_parent(), "coder")

    assert isinstance(child, AgentSpec)
    assert child.name == "coder"
    assert child.system_prompt == "你是 coder"
    assert child.model == HAIKU
    assert child.tool_names == ("filesystem", "task")
    assert child.slug == "assistant/coder"


def test_a_native_subagent_keeps_the_roster() -> None:
    parent = _parent()
    child = spec_for_subagent(parent, "coder")
    assert child.subagents == parent.subagents
    assert spec_for_subagent(child, "coder").subagents == parent.subagents


def test_an_acp_subagent_has_no_roster() -> None:
    from atlas_engine.contracts.spec import CliSpec

    child = spec_for_subagent(_parent(kind="cli", cli=CliSpec(cli_type="claude-code")), "coder")
    assert child.subagents == ()


def test_child_carries_its_own_skills_not_the_parents() -> None:
    parent = _parent(skills=(SkillRefSpec("dataviz", 2),))
    child = spec_for_subagent(parent, "coder")

    assert child.skills == (SkillRefSpec("dataviz", 2),)
    assert parent.skills == (SkillRefSpec("writing", 3),)


def test_limits_are_inherited() -> None:
    parent = _parent()
    child = spec_for_subagent(parent, "coder")
    assert child.limits == parent.limits


def test_compaction_falls_back_to_the_parents() -> None:
    inherited = spec_for_subagent(_parent(), "coder")
    assert inherited.compaction.trigger_ratio == 0.8

    own = CompactionSpec(trigger_ratio=0.5, target_ratio=0.2)
    overridden = spec_for_subagent(_parent(compaction=own), "coder")
    assert overridden.compaction is own


def test_unknown_subagent_is_a_loud_error() -> None:
    with pytest.raises(InvalidSpec):
        spec_for_subagent(_parent(), "researcher")


def test_session_mode_defaults_to_persistent() -> None:
    assert _parent().subagents[0].session_mode == "persistent"


def test_a_subagent_does_not_ask_the_user() -> None:
    parent = replace(
        _parent(),
        tool_names=(ASK_USER_QUESTION,),
        subagents=(
            SubAgentSpec("writer", "写", "p", MODEL, tool_names=(ASK_USER_QUESTION, "write_todos")),
        ),
    )
    child = spec_for_subagent(parent, "writer")
    assert ASK_USER_QUESTION not in child.tool_names and "write_todos" in child.tool_names
