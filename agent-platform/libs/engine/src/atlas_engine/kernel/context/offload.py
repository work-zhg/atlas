from __future__ import annotations

import logging
from collections.abc import Sequence
from dataclasses import replace

from atlas_engine.contracts.calls import CallResult
from atlas_engine.contracts.filesystem import FilesystemProtocol
from atlas_engine.contracts.ledger import Blocks, Entry
from atlas_engine.kernel.tokens import chars_for, estimate_text
from atlas_engine.kernel.tools.paths import safe_name, with_line_numbers

__all__ = ["INPUT_DIR", "OFFLOAD_DIR", "ResultOffloader", "clipped", "preview"]

logger = logging.getLogger(__name__)

OFFLOAD_DIR = "/large_tool_results"
INPUT_DIR = "/conversation_history"
_SHOWN_IN_FULL = frozenset({"read_file", "write_file", "edit_file", "delete"})
_BATCH_CLIP_CHARS = 2_000
_PREVIEW_LINES = 5
_PREVIEW_LINE_CHARS = 1_000


def preview(text: str) -> str:
    lines = text.splitlines()
    if len(lines) <= 2 * _PREVIEW_LINES:
        return with_line_numbers([line[:_PREVIEW_LINE_CHARS] for line in lines])
    head = with_line_numbers([line[:_PREVIEW_LINE_CHARS] for line in lines[:_PREVIEW_LINES]])
    tail = with_line_numbers(
        [line[:_PREVIEW_LINE_CHARS] for line in lines[-_PREVIEW_LINES:]],
        start_line=len(lines) - _PREVIEW_LINES + 1,
    )
    return f"{head}\n... [{len(lines) - 2 * _PREVIEW_LINES} lines truncated] ...\n{tail}"


def clipped(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    head, tail = int(limit * 0.7), int(limit * 0.3)
    return f"{text[:head]}\n\n…[省略中间 {len(text) - head - tail} 字符]…\n\n{text[-tail:]}"


class ResultOffloader:
    def __init__(
        self,
        store: FilesystemProtocol | None,
        *,
        single_limit: int = 32_000,
        batch_limit: int = 80_000,
        input_limit: int = 80_000,
        offload_dir: str = OFFLOAD_DIR,
        input_dir: str = INPUT_DIR,
    ) -> None:
        self._store = store
        self._single_limit = single_limit
        self._batch_limit = batch_limit
        self._input_limit = input_limit
        self._offload_dir = offload_dir.rstrip("/")
        self._input_dir = input_dir.rstrip("/")

    @property
    def offload_dir(self) -> str:
        return self._offload_dir

    async def single(self, result: CallResult) -> CallResult:
        text = result.text
        if result.name in _SHOWN_IN_FULL or estimate_text(text) <= self._single_limit:
            return result
        return await self._moved(
            result, text, subject="工具结果过大", clip=chars_for(text, self._single_limit)
        )

    async def batch(self, results: Sequence[CallResult]) -> list[CallResult]:
        sizes = {result.call_id: estimate_text(result.text) for result in results}
        total = sum(sizes.values())
        heavy: set[str] = set()
        for call_id, size in sorted(sizes.items(), key=lambda item: -item[1]):
            if total <= self._batch_limit:
                break
            heavy.add(call_id)
            total -= size
        # 逐个：只有超出的几条才写，每条写自己的一个文件
        return [
            await self._moved(
                result,
                result.text,
                subject="本批工具结果总量过大，此条",
                clip=_BATCH_CLIP_CHARS,
            )
            if result.call_id in heavy
            else result
            for result in results
        ]

    async def user_input(self, entry: Entry) -> str | None:
        text = entry.text
        if estimate_text(text) <= self._input_limit:
            return None
        path = await self.save_history(f"input-{entry.run_id or 'run'}-{entry.seq}", text)
        if path is None:
            shown = clipped(text, chars_for(text, self._input_limit))
            return f"[消息过长，已截断] 没能保存完整内容。\n{shown}"
        return (
            f"[消息过长，全文已保存到 {path}，需要时用 read_file 分页读取（offset / limit）]\n"
            f"预览（开头和结尾）：\n{preview(text)}"
        )

    async def save_history(self, name: str, text: str) -> str | None:
        return await self._write(f"{self._input_dir}/{safe_name(name)}.md", text)

    async def _moved(self, result: CallResult, text: str, *, subject: str, clip: int) -> CallResult:
        path = await self._write(f"{self._offload_dir}/{safe_name(result.call_id)}", text)
        if path is not None:
            body = (
                f"[{subject}，已外置] 完整内容已保存到 {path}，需要时用 read_file 分页读取"
                "（offset / limit）。\n预览（开头和结尾，中间省略的行标为 ... [N lines truncated] "
                f"...）：\n{preview(text)}"
            )
        else:
            body = f"[{subject}，已截断] 没能保存完整内容。\n{clipped(text, clip)}"
        media: Blocks = (
            [block for block in result.content if block.get("type") != "text"]
            if isinstance(result.content, list)
            else []
        )
        content = [{"type": "text", "text": body}, *media] if media else body
        return replace(result, content=content)

    async def _write(self, path: str, text: str) -> str | None:
        if self._store is None:
            return None
        try:
            wrote = await self._store.awrite(path, text)
        except Exception:
            logger.warning("外置 %s 失败，改为截断", path, exc_info=True)
            return None
        if wrote.error:
            logger.warning("外置 %s 失败，改为截断：%s", path, wrote.error)
            return None
        return path
