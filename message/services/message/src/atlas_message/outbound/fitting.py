from __future__ import annotations

__all__ = ["split_text"]

_FENCE = "```"


def split_text(text: str, limit: int) -> list[str]:
    text = text.strip()
    if len(text) <= limit:
        return [text]
    room = limit - 2 * (len(_FENCE) + 1)
    out: list[str] = []
    fenced = False
    while text:
        cut = len(text) if len(text) <= room else _cut(text, room)
        piece, text = text[:cut].strip("\n"), text[cut:].lstrip("\n")
        if not piece:
            continue
        opened = fenced
        if piece.count(_FENCE) % 2:
            fenced = not fenced
        out.append(
            (f"{_FENCE}\n" if opened else "") + piece + (f"\n{_FENCE}" if fenced and text else "")
        )
    return out


def _cut(text: str, room: int) -> int:
    for mark in ("\n\n", "\n"):
        at = text.rfind(mark, 0, room)
        if at >= room // 3:
            return at
    return room
