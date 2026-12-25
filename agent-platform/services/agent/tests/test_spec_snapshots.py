from __future__ import annotations

from atlas_agent.schemas.agent import (
    AgentSpecIn,
    CompactionSpecIn,
    LimitSpecIn,
    ModelSpecIn,
    SkillRefIn,
    SubAgentSpecIn,
)

_PINNED_REQUIRED: dict[type, set[str]] = {
    AgentSpecIn: {"model"},
    ModelSpecIn: {"model"},
    LimitSpecIn: set(),
    CompactionSpecIn: set(),
    SubAgentSpecIn: {"name", "model"},
    SkillRefIn: {"slug"},
}


def test_required_fields_are_pinned() -> None:
    for model_cls, pinned in _PINNED_REQUIRED.items():
        actual = {name for name, f in model_cls.model_fields.items() if f.is_required()}
        assert actual == pinned, (
            f"{model_cls.__name__} 的必填字段从 {sorted(pinned)} 变成了 {sorted(actual)}。\n"
            f"历史快照（agent_version.spec）里没有新字段，"
            f"反序列化会失败 —— 新字段请给默认值，见本文件模块注释。"
        )


_V1_BUILTIN_SPEC = {
    "system_prompt": (
        "你是 Atlas 的通用助手。回答简洁、直接，不确定时明确说明。\n"
        "需要多步骤的任务先用 write_todos 拆解再执行。"
    ),
    "model": {
        "model": "claude-sonnet-5",
        "provider": "anthropic",
        "effort": None,
        "thinking": "auto",
        "max_output_tokens": 16384,
        "prompt_cache": True,
        "temperature": None,
    },
    "tool_names": ["write_todos", "filesystem"],
    "subagents": [],
    "limits": {
        "max_steps": 40,
        "timeout_s": 300,
        "max_total_tokens": 500000,
        "max_subagent_depth": 2,
        "tool_concurrency": 4,
        "require_approval_for": [],
    },
    "compaction": {
        "enabled": True,
        "trigger_ratio": 0.75,
        "target_ratio": 0.40,
        "keep_recent_turns": 3,
        "summarizer_model": "claude-haiku-4-5",
    },
}

_V1_MINIMAL_SPEC = {
    "system_prompt": "p",
    "model": {"model": "claude-opus-5"},
}


def test_v1_snapshot_still_loads() -> None:
    for raw in (_V1_BUILTIN_SPEC, _V1_MINIMAL_SPEC):
        spec = AgentSpecIn.model_validate(raw).to_engine(slug="legacy", name="旧快照")
        spec.validate()
        assert spec.model.model.startswith("claude-")


def test_snapshots_without_approval_modes_default_to_auto_with_all_modes() -> None:
    raw = {**_V1_BUILTIN_SPEC, "tool_names": ["bash", "filesystem"]}
    raw["limits"] = {**_V1_BUILTIN_SPEC["limits"], "require_approval_for": ["execute"]}
    parsed = AgentSpecIn.model_validate(raw)
    spec = parsed.to_engine(slug="legacy", name="旧快照")
    spec.validate()
    assert spec.approval.default_mode == "auto"
    assert spec.approval.allowed_modes == ("plan", "manual", "auto")
    assert "require_approval_for" not in parsed.model_dump()["limits"]
