from __future__ import annotations

from typing import TYPE_CHECKING, TypedDict

from atlas_engine.runtime import Summarizer

from ..domain.workspace_layout import WorkspaceLayout

if TYPE_CHECKING:
    from ..db.models import Thread
    from ..providers.llm.model_builder import ModelBuilder
    from .model_access import ResolvedModel

__all__ = ["HistoryDirs", "history_dirs", "summarizer"]

_SUMMARY_TOKENS = 8_192


class HistoryDirs(TypedDict):
    offload_dir: str
    input_dir: str


def summarizer(build: ModelBuilder, found: ResolvedModel) -> Summarizer:
    most = min(_SUMMARY_TOKENS, found.entry.max_output_tokens or _SUMMARY_TOKENS)
    return Summarizer(found.open(build, max_output=most), max_output=most)


def history_dirs(thread: Thread) -> HistoryDirs:
    layout = WorkspaceLayout.of(
        thread.owner_uuid, thread.thread_uuid, thread.workspace_dir, space=thread.space_prefix
    )
    own = layout.real(layout.atlas_dir)
    return {
        "offload_dir": f"{own}/large_tool_results",
        "input_dir": f"{own}/conversation_history",
    }
