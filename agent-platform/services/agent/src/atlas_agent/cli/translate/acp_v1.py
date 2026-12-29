from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from typing import Any

from atlas_base import utcnow
from atlas_engine.contracts.events import Answer, EventType, Thinking, TraceEvent
from atlas_engine.runtime.translator import preview_args

from ...i18n import t
from .platform_results import PlatformToolResults
from .repeats import RepeatFilter

__all__ = [
    "STOP_REASONS",
    "AnswerBuffer",
    "AutoModeDenial",
    "CliUpdateTranslator",
    "EventIntent",
    "StopMapping",
    "UpdateMapping",
]

logger = logging.getLogger(__name__)

EventIntent = tuple[EventType, dict[str, Any]]

STOP_REASONS: frozenset[str] = frozenset(
    {"end_turn", "max_tokens", "max_turn_requests", "refusal", "cancelled"}
)

_RESULT_PREVIEW = 200

_TOOL_TERMINAL = {
    "completed": EventType.TOOL_COMPLETED,
    "failed": EventType.TOOL_FAILED,
}

_USAGE_KEYS: dict[str, tuple[str, ...]] = {
    "input_tokens": ("inputTokens",),
    "output_tokens": ("outputTokens",),
    "total_tokens": ("totalTokens",),
    "cache_read": ("cachedReadTokens", "cacheRead"),
    "cache_creation": ("cachedWriteTokens", "cacheCreation"),
    "thinking_tokens": ("thinkingTokens", "reasoningTokens"),
}


class AutoModeDenial:
    _PATTERNS = (
        re.compile(r"^Permission denied: \[([^\]]+)\]"),
        re.compile(r"auto mode classifier\. Reason: \[([^\]]+)\]"),
    )

    @classmethod
    def category(cls, output: str) -> str | None:
        for pattern in cls._PATTERNS:
            match = pattern.search(output)
            if match:
                return match.group(1)
        return None


class UpdateMapping:
    @staticmethod
    def map(update: Any) -> list[EventIntent]:
        if not isinstance(update, Mapping):
            return []
        kind = update.get("sessionUpdate")
        if kind == "notice" or _is_cli_notice(update):
            logger.info("CLI 自己的提示，不给用户看：%s", _notice_text(update))
            return []
        if kind in ("agent_message_chunk", "agent_thought_chunk"):
            text = _text(update.get("content"))
            if not text:
                return []
            event = (
                EventType.MESSAGE_DELTA
                if kind == "agent_message_chunk"
                else EventType.THINKING_DELTA
            )
            return [(event, {"text": text})]

        if kind == "tool_call":
            raw_input = update.get("rawInput")
            args = raw_input if raw_input is not None else {}
            return [
                (
                    EventType.TOOL_STARTED,
                    {
                        "call_id": _str(update.get("toolCallId")),
                        "name": _short_title(_str(update.get("title"))) or _str(update.get("kind")),
                        "args": args,
                        "args_preview": preview_args(args),
                    },
                )
            ]

        if kind == "tool_call_update":
            ended = _TOOL_TERMINAL.get(_str(update.get("status")))
            if ended is None:
                refined = _tool_refinement(update)
                return [(EventType.TOOL_UPDATED, refined)] if refined else []
            data: dict[str, Any] = {
                "call_id": _str(update.get("toolCallId")),
                "status": "error" if ended is EventType.TOOL_FAILED else "success",
            }
            title = _short_title(_str(update.get("title")))
            if title:
                data["name"] = title
            refined = _tool_refinement(update)
            for key in ("args", "args_preview"):
                if key in refined:
                    data[key] = refined[key]
            output = _tool_output(update.get("content"))
            if output:
                data["result"] = output
                data["result_preview"] = output[:_RESULT_PREVIEW]
                if ended is EventType.TOOL_FAILED:
                    data["error"] = output[:_RESULT_PREVIEW]
                    denied = AutoModeDenial.category(output)
                    if denied is not None:
                        data["error_kind"] = "auto_mode_denied"
                        data["denied_reason"] = denied
            return [(ended, data)]

        if kind == "plan":
            listed = update.get("entries")
            entries = listed if isinstance(listed, list) else []
            todos = [
                {"content": _str(e.get("content")), "status": _str(e.get("status")) or "pending"}
                for e in entries
                if isinstance(e, Mapping)
            ]
            return [(EventType.TODOS_UPDATED, {"todos": todos})]

        if kind == "usage_update":
            used, size = update.get("used"), update.get("size")
            if not isinstance(used, int) or not isinstance(size, int) or size <= 0:
                return []
            return [
                (
                    EventType.CONTEXT_USAGE,
                    {
                        "tokens": used,
                        "basis": "cli",
                        "context_window": size,
                        "effective_window": size,
                    },
                )
            ]

        if kind == "available_commands_update":
            return []

        logger.warning("未翻译的 session/update 类型：%s", kind or "(空)")
        return []


class StopMapping:
    @staticmethod
    def map(stop_reason: str, usage: dict[str, Any] | None = None) -> list[EventIntent]:
        out: list[EventIntent] = []
        if usage is not None:
            out.append((EventType.USAGE_UPDATED, dict(usage)))

        if stop_reason == "cancelled":
            out.append((EventType.RUN_CANCELLED, {"stop_reason": stop_reason}))
            return out
        if stop_reason == "refusal":
            out.append(
                (
                    EventType.RUN_FAILED,
                    {
                        "error_kind": "model_refused",
                        "message": t("cli.refused"),
                        "retryable": False,
                        "stop_reason": stop_reason,
                    },
                )
            )
            return out
        if stop_reason not in STOP_REASONS:
            logger.warning("未知的 StopReason：%s", stop_reason)
        out.append(
            (
                EventType.RUN_FINISHED,
                {
                    "total_tokens": usage["total_tokens"] if usage else 0,
                    "text_len": 0,
                    "stop_reason": stop_reason,
                },
            )
        )
        return out

    @staticmethod
    def crash(detail: str = "") -> list[EventIntent]:
        return [
            (
                EventType.RUN_FAILED,
                {
                    "error_kind": "runtime_crashed",
                    "message": detail or t("cli.crashed"),
                    "retryable": True,
                },
            )
        ]

    @staticmethod
    def usage(response: Any) -> dict[str, int] | None:
        raw = response.get("usage") if isinstance(response, Mapping) else None
        if not isinstance(raw, Mapping):
            return None
        usage: dict[str, int] = {}
        for key, wires in _USAGE_KEYS.items():
            value = next((raw[w] for w in (*wires, key) if w in raw), 0)
            usage[key] = value if isinstance(value, int) and not isinstance(value, bool) else 0
        usage["input_tokens"] += usage["cache_read"] + usage["cache_creation"]
        return usage

    @staticmethod
    def model(response: Any) -> str | None:
        meta = response.get("_meta") if isinstance(response, Mapping) else None
        quota = meta.get("quota") if isinstance(meta, Mapping) else None
        usages = quota.get("model_usage") if isinstance(quota, Mapping) else None
        if isinstance(usages, list):
            for item in usages:
                if (
                    isinstance(item, Mapping)
                    and isinstance(item.get("model"), str)
                    and item["model"]
                ):
                    return str(item["model"])
        return None


class AnswerBuffer(Answer):
    def __init__(self, *, spoke: bool = False) -> None:
        super().__init__()
        self._spoke = spoke
        self.failed_tools: dict[str, str] = {}

    def has_failed(self, data: Mapping[str, Any]) -> bool:
        call_id = str(data.get("call_id") or "")
        return bool(call_id) and call_id in self.failed_tools

    def note_failed(self, data: Mapping[str, Any]) -> None:
        call_id = str(data.get("call_id") or "")
        name = str(data.get("name") or "")
        if name or call_id not in self.failed_tools:
            self.failed_tools[call_id] = name or self.failed_tools.get(call_id, "")

    @property
    def silenced(self) -> bool:
        return not self._spoke and not self.text.strip() and bool(self.failed_tools)

    def silent_message(self) -> str:
        named = list(dict.fromkeys(name for name in self.failed_tools.values() if name))
        if not named:
            return t("cli.subagentSilent")
        return t("cli.subagentSilentTools", tools=named)


class CliUpdateTranslator:
    def __init__(
        self,
        redact: Callable[[str], str] | None = None,
        platform: PlatformToolResults | None = None,
        clock: Callable[[], datetime] = utcnow,
        spoke: bool = False,
    ) -> None:
        self.answer = AnswerBuffer(spoke=spoke)
        self.thinking = Thinking()
        self._clock = clock
        self._redact = redact
        self._platform = platform
        self._tool_seen: dict[str, tuple[str, str]] = {}
        self._tool_args: dict[str, Any] = {}
        self._repeats = RepeatFilter()

    def recall(self, events: Iterable[TraceEvent]) -> None:
        for event in events:
            match event.type:
                case EventType.THINKING_DELTA | EventType.THINKING_COMPLETED:
                    self.thinking.recall(event)
                    self._repeats.recall_thought()
                case EventType.MESSAGE_DELTA:
                    self.answer.append(str(event.data.get("text", "")))
                    self._repeats.recall_text(str(event.data.get("text", "")))
                case EventType.TOOL_STARTED:
                    self.answer.seal()
                    self._repeats.recall_tool()
                    self._note_call(event.data)
                case EventType.TOOL_UPDATED:
                    self._note_call(event.data)
                case EventType.TOOL_FAILED:
                    self.answer.note_failed(event.data)

    def update(self, params: Any) -> list[EventIntent]:
        if not isinstance(params, Mapping):
            return []
        update = params.get("update")
        fresh = self._repeats.feed(update) if isinstance(update, Mapping) else []
        out: list[EventIntent] = []
        for kind, data in (intent for u in fresh for intent in UpdateMapping.map(u)):
            if kind is EventType.THINKING_DELTA:
                out.extend(self.thinking.add(str(data.get("text", "")), self._clock()))
                continue
            if kind in (EventType.MESSAGE_DELTA, EventType.TOOL_STARTED):
                out.extend(self.thinking.seal(self._clock()))
            if kind is EventType.MESSAGE_DELTA:
                self.answer.append(str(data.get("text", "")))
                data = {**data, "block": self.answer.index}
            elif kind is EventType.TOOL_STARTED:
                self.answer.seal()
                self._note_call(data)
            elif kind in (EventType.TOOL_COMPLETED, EventType.TOOL_FAILED):
                if self.answer.has_failed(data):
                    continue
                if kind is EventType.TOOL_FAILED:
                    self.answer.note_failed(data)
                if self._redact:
                    data = _redacted(data, self._redact)
                if kind is EventType.TOOL_COMPLETED and self._platform is not None:
                    data = self._with_platform_artifact(data)
            elif kind is EventType.TOOL_UPDATED:
                if not self._note_call(data):
                    continue
            out.append((kind, data))
        return out

    def stop(self, stop_reason: str, usage: dict[str, Any] | None = None) -> list[EventIntent]:
        return [
            (kind, {**data, "text_len": len(self.answer.text)})
            if kind is EventType.RUN_FINISHED
            else (kind, data)
            for kind, data in StopMapping.map(stop_reason, usage)
        ]

    def park(self, waits: list[dict[str, str]]) -> list[EventIntent]:
        return [
            *self.finish_thinking(),
            (EventType.MESSAGE_COMPLETED, {"content": self.answer.content()}),
            (
                EventType.RUN_SUSPENDED,
                {"waiting_on": waits, "partial_text_len": len(self.answer.text)},
            ),
        ]

    def crash(self, detail: str = "") -> list[EventIntent]:
        return StopMapping.crash(detail)

    def finish_thinking(self) -> list[EventIntent]:
        return self.thinking.seal(self._clock())

    def _note_call(self, data: Mapping[str, Any]) -> bool:
        call_id = str(data.get("call_id"))
        if "args" in data:
            self._tool_args[call_id] = data["args"]
        before = self._tool_seen.get(call_id, ("", ""))
        after = (
            str(data.get("name") or before[0]),
            str(data.get("args_preview") or before[1]),
        )
        self._tool_seen[call_id] = after
        return after != before

    def _with_platform_artifact(self, data: dict[str, Any]) -> dict[str, Any]:
        assert self._platform is not None
        call_id = str(data.get("call_id"))
        name = str(data.get("name") or self._tool_seen.get(call_id, ("", ""))[0])
        artifact = self._platform.take(
            call_id, name, data.get("args", self._tool_args.get(call_id))
        )
        return {**data, "artifact": artifact} if artifact is not None else data


def _redacted(data: dict[str, Any], redact: Callable[[str], str]) -> dict[str, Any]:
    out = dict(data)
    if not isinstance(out.get("result"), str):
        return out
    out["result"] = redact(out["result"])
    out["result_preview"] = out["result"][:_RESULT_PREVIEW]
    if "error" in out:
        out["error"] = out["result"][:_RESULT_PREVIEW]
    if isinstance(out.get("denied_reason"), str):
        out["denied_reason"] = redact(out["denied_reason"])
    return out


def _str(value: Any) -> str:
    return value if isinstance(value, str) else ""


_TITLE_MAX = 80


def _short_title(title: str) -> str:
    lines = [x.strip() for x in title.strip().splitlines() if x.strip()]
    if not lines:
        return ""
    first = lines[0]
    more = len(lines) > 1 or len(first) > _TITLE_MAX
    return first[:_TITLE_MAX].rstrip() + ("…" if more else "")


def _tool_refinement(update: Mapping[str, Any]) -> dict[str, Any]:
    data: dict[str, Any] = {}
    title = _short_title(_str(update.get("title")))
    if title:
        data["name"] = title
    raw = update.get("rawInput")
    if isinstance(raw, Mapping) and raw:
        data["args"] = dict(raw)
        data["args_preview"] = preview_args(dict(raw))
    else:
        paths = [
            _str(loc.get("path"))
            for loc in update.get("locations") or []
            if isinstance(loc, Mapping) and _str(loc.get("path"))
        ]
        if paths:
            data["args_preview"] = ", ".join(paths)
    if not data:
        return {}
    return {"call_id": _str(update.get("toolCallId")), **data}


_CLI_NOTICE_KINDS = frozenset({"informational"})


def _is_cli_notice(update: Mapping[str, Any]) -> bool:
    meta = update.get("_meta")
    source = meta.get("claudeCode") if isinstance(meta, Mapping) else None
    return isinstance(source, Mapping) and source.get("kind") in _CLI_NOTICE_KINDS


def _notice_text(update: Mapping[str, Any]) -> str:
    return _str(update.get("title")) or _text(update.get("content"))[:_RESULT_PREVIEW]


def _text(block: Any) -> str:
    return _str(block.get("text")) if isinstance(block, Mapping) else ""


def _tool_output(content: Any) -> str:
    if not isinstance(content, list):
        return ""
    parts = []
    for item in content:
        if not isinstance(item, Mapping):
            continue
        inner = item.get("content") if item.get("type") == "content" else item
        parts.append(_text(inner))
    return "".join(parts)
