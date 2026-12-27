from __future__ import annotations

from typing import Any, Literal

from atlas_engine.contracts.messages import DENIED_REASON, content_blocks
from atlas_engine.runtime.messages import tool_result_text


def extract_text(content: Any) -> str:
    return "".join(
        b["text"]
        for b in content_blocks(content)
        if b.get("type") == "text" and isinstance(b.get("text"), str)
    )


def extract_thinking(content: Any) -> str:
    if not isinstance(content, list):
        return ""
    return "".join(
        b["thinking"]
        for b in content
        if isinstance(b, dict)
        and b.get("type") == "thinking"
        and isinstance(b.get("thinking"), str)
    )


def thinking_signal(content: Any) -> Literal["none", "signature", "redacted"]:
    if not isinstance(content, list):
        return "none"
    for b in content:
        if not isinstance(b, dict):
            continue
        if b.get("type") == "redacted_thinking":
            return "redacted"
        if b.get("type") == "thinking" and b.get("signature"):
            return "signature"
    return "none"


def has_thinking(content: Any) -> bool:
    if isinstance(content, list):
        return any(
            isinstance(b, dict) and b.get("type") in ("thinking", "redacted_thinking")
            for b in content
        )
    return False


def normalize_usage(usage: Any) -> dict[str, int]:
    if not isinstance(usage, dict):
        return {}

    input_details = usage.get("input_token_details") or {}
    output_details = usage.get("output_token_details") or {}

    def _int(source: Any, key: str) -> int:
        value = source.get(key) if isinstance(source, dict) else None
        return int(value) if isinstance(value, int) else 0

    return {
        "input_tokens": _int(usage, "input_tokens"),
        "output_tokens": _int(usage, "output_tokens"),
        "total_tokens": _int(usage, "total_tokens"),
        "cache_read": _int(input_details, "cache_read"),
        "cache_creation": _int(input_details, "cache_creation"),
        "thinking_tokens": _int(output_details, "reasoning"),
    }


def tool_calls_from(message: Any) -> list[dict[str, Any]]:
    calls = getattr(message, "tool_calls", None)
    if not calls:
        return []
    out: list[dict[str, Any]] = []
    for call in calls:
        args = call.get("args") or {}
        out.append(
            {
                "call_id": call.get("id", ""),
                "name": call.get("name", ""),
                "args": args,
                "args_preview": preview_args(args),
            }
        )
    return out


def tool_result_from(message: Any) -> dict[str, Any] | None:
    tool_call_id = getattr(message, "tool_call_id", None)
    if tool_call_id is None:
        return None
    text = tool_result_text(message)
    data: dict[str, Any] = {
        "call_id": tool_call_id,
        "name": getattr(message, "name", "") or "",
        "status": getattr(message, "status", "success") or "success",
        "result": text,
        "result_preview": text[:200],
    }
    if denied := (getattr(message, "additional_kwargs", None) or {}).get(DENIED_REASON):
        data["error_kind"] = "auto_mode_denied"
        data["denied_reason"] = denied
    artifact = getattr(message, "artifact", None)
    if isinstance(artifact, dict):
        data["artifact"] = artifact
    return data


def preview_args(args: Any, limit: int = 120) -> str:
    if isinstance(args, dict):
        parts = [f"{k}={_short(v)}" for k, v in args.items()]
        text = " ".join(parts)
    else:
        text = str(args)
    return text[:limit]


def _short(value: Any, limit: int = 60) -> str:
    text = value if isinstance(value, str) else str(value)
    text = text.replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"
