from __future__ import annotations

from collections.abc import Mapping
from typing import Any

__all__ = ["RepeatFilter"]

_FINISHED = ("completed", "failed")


class RepeatFilter:
    def __init__(self) -> None:
        self._thought = False
        self._closed: list[str] = []
        self._current = ""
        self._held: Mapping[str, Any] | None = None

    def feed(self, update: Mapping[str, Any]) -> list[Mapping[str, Any]]:
        match update.get("sessionUpdate"):
            case "agent_thought_chunk":
                if not self._thought or self._current or self._closed:
                    self._start()
                self._thought = True
            case "tool_call":
                self._close()
            case "tool_call_update" if update.get("status") in _FINISHED:
                self._start()
            case "agent_message_chunk":
                return self._text(update)
        return [update]

    def recall_text(self, text: str) -> None:
        self._current += text

    def recall_thought(self) -> None:
        self._start()
        self._thought = True

    def recall_tool(self) -> None:
        self._close()

    def _start(self) -> None:
        self._thought = False
        self._closed = []
        self._current = ""
        self._held = None

    def _close(self) -> None:
        self._held = None
        if self._current:
            self._closed.append(self._current)
        self._current = ""

    def _text(self, update: Mapping[str, Any]) -> list[Mapping[str, Any]]:
        text = _text_of(update)
        if not self._thought or not text:
            return [update]
        out: list[Mapping[str, Any]] = []
        if self._held is not None:
            out.append(self._held)
            self._current += _text_of(self._held)
            self._held = None
        if text in self._closed:
            self._closed.remove(text)
        elif text == self._current:
            self._held = update
        else:
            self._current += text
            out.append(update)
        return out


def _text_of(update: Mapping[str, Any]) -> str:
    content = update.get("content")
    text = content.get("text") if isinstance(content, Mapping) else None
    return text if isinstance(text, str) else ""
