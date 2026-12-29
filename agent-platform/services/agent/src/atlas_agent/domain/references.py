from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from atlas_engine.contracts.messages import content_blocks
from pydantic import BaseModel, Field

__all__ = ["MAX_REFERENCES", "Reference", "ReferenceBlocks"]

MAX_REFERENCES = 10

_BLOCK = "reference"
_SYSTEMS = {"wiki": "Wiki"}
_HEADING = "引用（用户指明说的就是下面这些，内容用到时再读）："


class Reference(BaseModel):
    """消息里引用的一项：哪个系统的哪一项。只说明「是哪个」，内容由智能体用到时再读。"""

    system: str = Field(pattern=r"^[a-z][a-z0-9-]{0,31}$", description="哪个系统，例如 wiki")
    item: str = Field(min_length=1, max_length=2048, description="这一项在那个系统里的编号")
    name: str = Field(min_length=1, max_length=255, description="给人看的名称")
    place: str = Field(default="", max_length=2048, description="在哪：项目、目录")
    href: str = Field(
        default="", max_length=8192, pattern=r"^(/([^/\\].*)?)?$", description="本站里的地址"
    )
    quote: str = Field(default="", max_length=2000, description="选中的内容")


class ReferenceBlocks:
    @staticmethod
    def of(references: Sequence[Reference]) -> list[dict[str, Any]]:
        return [{"type": _BLOCK, **r.model_dump(exclude_defaults=True)} for r in references]

    @classmethod
    def spelled_out(cls, content: Any) -> Any:
        if not isinstance(content, list):
            return content
        blocks = content_blocks(content)
        found = [b for b in blocks if b.get("type") == _BLOCK]
        if not found:
            return content
        lines = [
            _HEADING,
            *(line for number, b in enumerate(found, 1) for line in cls._of(number, b)),
        ]
        rest = [b for b in blocks if b.get("type") != _BLOCK]
        return [*rest, {"type": "text", "text": "\n\n" + "\n".join(lines)}]

    @classmethod
    def _of(cls, number: int, block: dict[str, Any]) -> list[str]:
        system, item, name, place = (
            cls._one_line(block.get(key)) for key in ("system", "item", "name", "place")
        )
        where = f"（在 {place}）" if place else ""
        lines = [f"{number}. {_SYSTEMS.get(system, system)}：{name}{where}，编号 {item}"]
        if quote := str(block.get("quote") or "").strip():
            lines += ["   选中的内容：", *(f"   > {line}" for line in quote.splitlines())]
        return lines

    @staticmethod
    def _one_line(value: Any) -> str:
        return " ".join(str(value or "").split())
