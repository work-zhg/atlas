from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable, Sequence
from pathlib import PurePosixPath
from typing import Any, Protocol

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage

from atlas_engine.contracts import CONTEXT_TOO_LONG, ContextOverflow
from atlas_engine.contracts.messages import content_blocks
from atlas_engine.kernel.context._split import (
    MessageFacts,
    drop_thinking,
    plan_split,
    plan_split_within_turn,
)
from atlas_engine.kernel.context._text import SUMMARY_PREFIX, emit, estimate_tokens
from atlas_engine.kernel.context.offload import OFFLOAD_DIR
from atlas_engine.kernel.tokens import chars_for, estimate_text

logger = logging.getLogger(__name__)

__all__ = ["DEGRADED_SUMMARY", "Compactor", "Summarizer", "facts_from", "working_set"]

DEGRADED_SUMMARY = "【早期对话已省略：摘要生成失败】"
_RESTORE_HEADER = "\n\n【压缩前正在处理的内容（已重新读取当前版本）】"
_KEEP_RECENT_ROUNDS = 3
_CONTINUE_NOTE = (
    "（以下为平台附加的说明，不是用户说的话）上文的早期过程已压缩为摘要，"
    "用户的原始请求见摘要。请从当前进度继续，不要重复已完成的步骤。"
)
_FILE_TOOLS = {"read_file", "write_file", "edit_file"}


class Summarizer(Protocol):
    async def __call__(self, messages: Sequence[BaseMessage]) -> str: ...


def facts_from(messages: Sequence[BaseMessage]) -> list[MessageFacts]:
    out: list[MessageFacts] = []
    for i, message in enumerate(messages):
        kind = message.type
        blocks = content_blocks(message.content)
        issues: set[str] = set()
        if kind == "ai":
            for call in getattr(message, "tool_calls", None) or []:
                if call_id := call.get("id"):
                    issues.add(str(call_id))
            for block in blocks:
                if block.get("type") == "tool_use" and block.get("id"):
                    issues.add(str(block["id"]))
        answers: set[str] = set()
        if kind == "tool" and (call_id := getattr(message, "tool_call_id", None)):
            answers.add(str(call_id))
        for block in blocks:
            if block.get("type") == "tool_result" and block.get("tool_use_id"):
                answers.add(str(block["tool_use_id"]))
        starts_turn = kind == "human" and not answers
        thinking_only = bool(blocks) and all(
            b.get("type") in ("thinking", "redacted_thinking") for b in blocks
        )
        out.append(
            MessageFacts(
                index=i,
                starts_turn=starts_turn,
                is_thinking_only=thinking_only,
                issues=frozenset(issues),
                answers=frozenset(answers),
            )
        )
    return out


def _is_skill_md(path: str) -> bool:
    parts = PurePosixPath(path).parts
    return parts[-1:] == ("SKILL.md",) and "skills" in parts[-4:-2]


def working_set(
    messages: Sequence[BaseMessage], *, max_files: int, offload_dir: str = OFFLOAD_DIR
) -> tuple[list[str], list[str]]:
    seen: dict[str, int] = {}
    order = 0
    for m in messages:
        for call in getattr(m, "tool_calls", None) or []:
            if call.get("name") not in _FILE_TOOLS:
                continue
            path = str((call.get("args") or {}).get("file_path") or "")
            if path:
                order += 1
                seen[path] = order
    ranked = [p for p, _ in sorted(seen.items(), key=lambda kv: -kv[1])]
    offloaded = PurePosixPath(offload_dir)
    skills = [p for p in ranked if _is_skill_md(p)]
    files = [p for p in ranked if not _is_skill_md(p)
             and offloaded not in PurePosixPath(p).parents][:max_files]  # fmt: skip
    return files, skills


class Compactor:
    def __init__(
        self,
        *,
        summarizer: Summarizer,
        keep_recent_turns: int,
        workspace: Any = None,
        restore_files: int = 5,
        restore_file_tokens: int = 5_000,
        restore_total_tokens: int = 40_000,
        restore_skill_tokens: int = 20_000,
        failure_count: int = 0,
        max_failures: int = 3,
        on_compacted: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
        on_failed: Callable[[int], Awaitable[None]] | None = None,
        offload_dir: str = OFFLOAD_DIR,
    ) -> None:
        self._offload_dir = offload_dir
        self._summarize = summarizer
        self._keep_recent_turns = keep_recent_turns
        self._fs = workspace
        self._restore_files = restore_files
        self._restore_file_tokens = restore_file_tokens
        self._restore_total = restore_total_tokens
        self._restore_skills = restore_skill_tokens
        self._failures = failure_count
        self._max_failures = max_failures
        self._on_compacted = on_compacted
        self._on_failed = on_failed

    @property
    def circuit_open(self) -> bool:
        return self._failures >= self._max_failures

    def can_split(self, messages: Sequence[BaseMessage]) -> bool:
        return self._split(facts_from(messages))[0] > 0

    def _split(self, facts: list[MessageFacts]) -> tuple[int, bool]:
        split = plan_split(facts, keep_recent_turns=self._keep_recent_turns)
        if split > 0:
            return split, False
        return plan_split_within_turn(facts, keep_recent_rounds=_KEEP_RECENT_ROUNDS), True

    async def compact(
        self,
        messages: list[BaseMessage],
        *,
        tokens: int,
        reason: str,
        measure: Callable[[Sequence[BaseMessage]], int] = estimate_tokens,
    ) -> list[BaseMessage]:
        facts = facts_from(messages)
        split, intra_turn = self._split(facts)
        if split <= 0:
            logger.warning(
                "上下文 %s tokens 需要压缩，但最近 %s 轮工具调用本身就装不下",
                tokens,
                _KEEP_RECENT_ROUNDS,
            )
            raise ContextOverflow(CONTEXT_TOO_LONG)
        dropped = set(drop_thinking(facts, split))
        head = messages[:split]
        to_summarize = [m for i, m in enumerate(head) if i not in dropped]
        try:
            summary = await self._summarize(to_summarize)
            degraded = False
            self._failures = 0
        except Exception:
            logger.warning("摘要生成失败，降级为丢弃早期消息", exc_info=True)
            summary = DEGRADED_SUMMARY
            degraded = True
            self._failures += 1
            if self._on_failed is not None:
                await self._on_failed(self._failures)

        restore_text, restored = await self._restore_working_set(head)
        kept = messages[split:]
        summary_message = AIMessage(content=SUMMARY_PREFIX + summary + restore_text)
        after_messages: list[BaseMessage] = [summary_message, *kept]
        if kept and not isinstance(kept[0], HumanMessage):
            after_messages.insert(1, HumanMessage(content=_CONTINUE_NOTE))
        payload = {
            "kind": "context.compacted",
            "reason": reason,
            "messages_summarized": split,
            "tokens_before": tokens,
            "tokens_after": measure(after_messages),
            "summary": summary,
            "degraded": degraded,
            "restored_files": restored,
            "intra_turn": intra_turn,
            "failures": self._failures,
            "circuit_open": self.circuit_open,
        }
        emit(payload)
        if self._on_compacted is not None and not degraded and not intra_turn:
            await self._on_compacted(
                {
                    **{k: v for k, v in payload.items() if k != "kind"},
                    "kept_from": kept[0].id if kept else None,
                }
            )
        return after_messages

    async def _restore_working_set(self, head: Sequence[BaseMessage]) -> tuple[str, list[str]]:
        if self._fs is None or self._restore_files <= 0:
            return "", []
        files, skills = working_set(
            head, max_files=self._restore_files, offload_dir=self._offload_dir
        )
        parts: list[str] = []
        restored: list[str] = []
        budget = self._restore_total
        skill_budget = self._restore_skills
        # 逐个：恢复的就几个文件，读一个扣一次剩下的预算，用完就停
        for path, is_skill in [*((p, False) for p in files), *((p, True) for p in skills)]:
            cap = min(self._restore_file_tokens, skill_budget if is_skill else budget)
            if cap <= 200:
                continue
            try:
                result = await self._fs.aread(path, offset=0, limit=2_000)
            except Exception:
                continue
            data = getattr(result, "file_data", None) or {}
            content = data.get("content") if isinstance(data, dict) else None
            if not isinstance(content, str) or not content:
                continue
            chars = chars_for(content, cap)
            body = content if len(content) <= chars else content[:chars] + "\n…（已截断）"
            parts.append(f"\n--- {path} ---\n{body}")
            used = estimate_text(body)
            if is_skill:
                skill_budget -= used
            else:
                budget -= used
            restored.append(path)
        if not parts:
            return "", []
        return _RESTORE_HEADER + "".join(parts), restored
