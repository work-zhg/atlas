from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

from atlas_engine.contracts.calls import new_call_id
from atlas_engine.contracts.ledger import Blocks
from atlas_engine.contracts.model import BlockPiece, CallPiece, Piece, TextPiece, ThinkingPiece

__all__ = ["ReplyBuilder", "parse_arguments"]


@dataclass
class _Call:
    id: str = ""
    name: str = ""
    args: list[str] = field(default_factory=list)


class ReplyBuilder:
    def __init__(self) -> None:
        self._parts: dict[int, list[str] | _Call | dict[str, Any]] = {}
        self._order: list[int] = []

    @property
    def spoke(self) -> bool:
        return bool(self._parts)

    def add(self, piece: Piece) -> None:
        match piece:
            case TextPiece(index, text):
                part = self._at(index, [])
                if isinstance(part, list):
                    part.append(text)
            case CallPiece(index, id, name, args):
                part = self._at(index, _Call())
                if isinstance(part, _Call):
                    part.id = part.id or id
                    part.name = part.name or name
                    part.args.append(args)
            case BlockPiece(index, block):
                self._at(index, block)
                self._parts[index] = block
            case ThinkingPiece(index, _):
                self._at(index, {"type": "thinking", "thinking": ""})

    def _at(
        self, index: int, empty: list[str] | _Call | dict[str, Any]
    ) -> list[str] | _Call | dict[str, Any]:
        if index not in self._parts:
            self._parts[index] = empty
            self._order.append(index)
        return self._parts[index]

    def content(self) -> Blocks:
        return [
            block
            for index in sorted(self._order)
            if (block := self._block(index, self._parts[index])) is not None
        ]

    def said(self) -> str:
        return "".join("".join(part) for part in self._parts.values() if isinstance(part, list))

    def _block(self, index: int, part: list[str] | _Call | dict[str, Any]) -> dict[str, Any] | None:
        if isinstance(part, dict):
            return part
        if isinstance(part, list):
            text = "".join(part)
            return {"type": "text", "text": text} if text else None
        given, broken = parse_arguments("".join(part.args))
        block: dict[str, Any] = {
            "type": "tool_use",
            "id": part.id or new_call_id(),
            "name": part.name,
            "input": given,
        }
        if broken:
            block["broken"] = broken
        return block


def parse_arguments(text: str) -> tuple[dict[str, Any], str]:
    if not text.strip():
        return {}, ""
    try:
        given = json.loads(text)
    except json.JSONDecodeError as exc:
        return {}, f"第 {exc.pos} 个字符：{exc.msg}"
    if not isinstance(given, dict):
        return {}, "要写成一个 JSON 对象"
    return given, ""
