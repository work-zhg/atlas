from __future__ import annotations

from typing import Any

from atlas_engine.contracts.approval import approval_id_for

__all__ = [
    "EXPIRED_RESULT",
    "GATE_FAILED_RESULT",
    "REJECTED_RESULT",
    "approval_id_for",
    "run_id_of",
]

REJECTED_RESULT = "用户拒绝执行该工具。请换一种方式完成任务，或说明为什么必须使用它。"
EXPIRED_RESULT = "等待人工确认超时，该工具未被执行。"

GATE_FAILED_RESULT = (
    "审批系统故障，该工具未被执行 —— 这不是用户的拒绝，没有人看到过这次请求。"
    "请把这个故障如实报告给用户，不要改用别的方式绕过它。"
)

def run_id_of(request: Any) -> str:
    for holder in (getattr(request, "runtime", None), getattr(request, "state", None)):
        if holder is None:
            continue
        found = (
            holder.get("run_id")
            if isinstance(holder, dict)
            else getattr(holder, "run_id", None)
        )
        if found:
            return str(found)
    return ""
