"""持久指令与记忆附件的装配（doc/context-management-design.html §10 / §11）。"""

from __future__ import annotations

from typing import Any, ClassVar
from uuid import uuid4

import pytest
from atlas_agent.executor import context as ctx


class _FS:
    def __init__(self, files: dict[str, str]) -> None:
        self.files = files

    async def aread(self, path: str, offset: int = 0, limit: int = 2000) -> Any:
        if path not in self.files:
            raise FileNotFoundError(path)

        class R:
            error = None

            def __init__(self, c: str) -> None:
                self.file_data = {"content": c}

        return R(self.files[path])


class _Store:
    """库里的平台 / 个人指令（InstructionService 的替身）。"""

    payload: ClassVar[dict[str, str]] = {}
    fail = False

    def __init__(self, _session: Any) -> None: ...

    async def for_user(self, user_id: Any) -> tuple[str, str]:
        if _Store.fail:
            raise RuntimeError("db down")
        assert user_id
        return _Store.payload["platform"], _Store.payload["user"]


class _Session:
    async def __aenter__(self) -> _Session:
        return self

    async def __aexit__(self, *_exc: Any) -> None: ...


def _sessions() -> _Session:
    return _Session()


@pytest.fixture(autouse=True)
def _fake_store(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ctx, "InstructionService", _Store)
    _Store.payload = {"platform": "", "user": ""}
    _Store.fail = False


async def test_layers_are_ordered_platform_user_workspace() -> None:
    _Store.payload = {"platform": "遵守合规", "user": "默认中文"}
    fs = _FS({"AGENTS.md": "用 pnpm"})
    text = await ctx.load_instructions(_sessions, fs, uuid4())
    assert text.index("遵守合规") < text.index("默认中文") < text.index("用 pnpm")
    assert "工作区约定（AGENTS.md）" in text


async def test_atlas_md_preferred_and_empty_means_nothing() -> None:
    fs = _FS({"ATLAS.md": "A", "AGENTS.md": "B"})
    text = await ctx.load_instructions(_sessions, fs, uuid4())
    assert "ATLAS.md" in text and "\nB" not in text
    assert await ctx.load_instructions(_sessions, _FS({}), uuid4()) == ""


async def test_store_outage_does_not_fail_the_turn() -> None:
    _Store.fail = True
    text = await ctx.load_instructions(_sessions, _FS({"ATLAS.md": "仍然有我"}), uuid4())
    assert "仍然有我" in text


async def test_long_layers_are_clipped() -> None:
    _Store.payload = {"platform": "x" * 50_000, "user": ""}
    text = await ctx.load_instructions(_sessions, None, uuid4())
    assert len(text) < 11_000 and "已截断" in text


def test_extract_summary_falls_back_to_unclosed_analysis() -> None:
    from atlas_engine.runtime.summarize import _extract_summary

    assert _extract_summary("<analysis>草稿</analysis>\n<summary>正文</summary>") == "正文"
    assert _extract_summary("<analysis>草稿</analysis>\n直接写的摘要") == "直接写的摘要"
    # 模型只写了草稿就结束：退回草稿，而不是空串
    assert _extract_summary("<analysis>\n1. 用户要写 wordfreq") == "1. 用户要写 wordfreq"
    assert _extract_summary("<analysis>草稿</analysis>\n<summary>") == "草稿"


def test_summarizer_model_defaults_to_the_agent_model() -> None:
    from atlas_engine.contracts.spec import resolve_summarizer_model

    assert resolve_summarizer_model("", "deepseek-chat") == "deepseek-chat"
    assert resolve_summarizer_model(None, "deepseek-chat") == "deepseek-chat"
    assert resolve_summarizer_model("qwen-max", "deepseek-chat") == "qwen-max"


def test_migration_clears_the_legacy_summarizer_default() -> None:
    """旧版编辑器写进去的 claude-haiku-4-5 不是用户的选择：迁移 0056 清成空（含子智能体）。"""
    import importlib.util
    from pathlib import Path

    path = (
        Path(__file__).parents[1]
        / "src/atlas_agent/migrations/versions/0056_clear_legacy_summarizer.py"
    )
    loader = importlib.util.spec_from_file_location("m0056", path)
    assert loader is not None and loader.loader is not None
    module = importlib.util.module_from_spec(loader)
    loader.loader.exec_module(module)
    spec = {
        "compaction": {"summarizer_model": "claude-haiku-4-5"},
        "subagents": [
            {"compaction": {"summarizer_model": "claude-haiku-4-5"}},
            {"compaction": None},
        ],
    }
    fixed = module._cleared(spec)
    assert fixed["compaction"]["summarizer_model"] == ""
    assert fixed["subagents"][0]["compaction"]["summarizer_model"] == ""
    # 用户自己选的、没设置的不动
    assert module._cleared({"compaction": {"summarizer_model": "qwen-max"}}) is None
    assert module._cleared({"model": {"model": "claude-haiku-4-5"}}) is None
