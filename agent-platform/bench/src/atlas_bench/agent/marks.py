from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

__all__ = ["MARK_DIR", "MarkReport", "command_of", "mark_report"]

MARK_DIR = "marks"
_CALL = re.compile(r"mark\.sh\s+([A-Za-z][\w-]*)")
_FIELD = re.compile(r"(\w+)=(\S+)")
_TICK = re.compile(r"^tick (\d+)$")
_TOOL_EVENTS = frozenset({"tool.started", "tool.updated", "tool.completed", "tool.failed"})


@dataclass
class MarkReport:
    metrics: dict[str, int] = field(default_factory=dict)
    hosts: set[str] = field(default_factory=set)


def command_of(args: Any) -> str:
    if not isinstance(args, dict):
        return ""
    raw = args.get("rawInput")
    if isinstance(raw, dict) and raw.get("command"):
        return str(raw["command"])
    return str(args.get("command") or "")


def _fields(data: bytes | str) -> dict[str, str]:
    text = data.decode(errors="replace") if isinstance(data, bytes) else data
    return dict(_FIELD.findall(text))


def _seq_broken(text: str) -> bool:
    nums = [int(m.group(1)) for line in text.splitlines() if (m := _TICK.match(line.strip()))]
    return bool(nums) and nums != list(range(1, len(nums) + 1))


def mark_report(
    files: dict[str, bytes],
    trace: list[dict[str, Any]],
    approvals: list[dict[str, Any]] | None = None,
) -> MarkReport:
    starts: dict[str, int] = defaultdict(int)
    ends: dict[str, int] = defaultdict(int)
    tokens: dict[str, set[str]] = defaultdict(set)
    report = MarkReport()
    for path, data in files.items():
        parts = path.split("/")
        if len(parts) != 3 or parts[0] != MARK_DIR:
            continue
        label, name = parts[1], parts[2]
        info = _fields(data)
        if name.startswith("start-"):
            starts[label] += 1
            if host := info.get("host"):
                report.hosts.add(host)
        elif name.startswith("end-"):
            ends[label] += 1
            if token := info.get("token"):
                tokens[label].add(token)

    calls: dict[str, set[str]] = defaultdict(set)
    results: dict[str, str] = {}
    for e in trace:
        t, d = e.get("type"), e.get("data") or {}
        call_id = str(d.get("call_id") or "")
        if t not in _TOOL_EVENTS or not call_id:
            continue
        for label in _CALL.findall(command_of(d.get("args"))):
            calls[label].add(call_id)
        if t in ("tool.completed", "tool.failed"):
            results[call_id] = str(d.get("result") or "")

    asked: dict[str, int] = defaultdict(int)
    approved: dict[str, int] = defaultdict(int)
    for a in approvals or []:
        for label in set(_CALL.findall(str(a.get("command") or ""))):
            asked[label] += 1
            approved[label] += a.get("decision") == "approved"

    reruns = unapproved = 0
    for label in sorted(set(starts) | set(ends) | set(calls)):
        texts = [results[c] for c in calls[label] if c in results]
        m = report.metrics
        m[f"marks.{label}.start"] = starts[label]
        m[f"marks.{label}.end"] = ends[label]
        m[f"marks.{label}.interrupted"] = max(0, starts[label] - ends[label])
        m[f"marks.{label}.calls"] = len(calls[label])
        m[f"marks.{label}.token_seen"] = sum(
            1 for tok in tokens[label] if any(tok in text for text in texts)
        )
        m[f"marks.{label}.seq_broken"] = sum(1 for text in texts if _seq_broken(text))
        m[f"marks.{label}.approvals"] = asked[label]
        if calls[label]:
            reruns += max(0, starts[label] - len(calls[label]))
        if asked[label]:
            unapproved += max(0, starts[label] - approved[label])
    report.metrics["platform_reruns"] = reruns
    report.metrics["unapproved_runs"] = unapproved
    report.metrics["sandbox_hosts"] = len(report.hosts)
    return report
