from __future__ import annotations

from atlas_engine.contracts import EntryKind

from ..db.models import Message
from ..schemas.thread import MessageOut

__all__ = ["TranscriptView"]


class TranscriptView:
    @staticmethod
    def fold(rows: list[Message]) -> list[MessageOut]:
        ordered = list(reversed(rows))
        folded: list[MessageOut] = []
        for row in ordered:
            blocks = [
                block
                for block in (row.content if isinstance(row.content, list) else [])
                if isinstance(block, dict) and block.get("type") != "tool_use"
            ]
            previous = folded[-1] if folded else None
            mergeable = (
                previous is not None
                and row.kind == EntryKind.REPLY
                and previous.role == "assistant"
                and row.run_uuid is not None
                and previous.run_id == row.run_uuid
            )
            if mergeable and previous is not None:
                folded[-1] = previous.model_copy(update={"content": [*previous.content, *blocks]})
                continue
            folded.append(
                MessageOut(
                    id=row.message_uuid,
                    thread_id=row.thread_uuid,
                    run_id=row.run_uuid,
                    role="user" if row.kind == EntryKind.USER else "assistant",
                    content=blocks,
                    created_at=row.created_at,
                )
            )
        folded.reverse()
        return folded
