from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

from atlas_acp.v1 import AgentCaps

__all__ = ["OpenMethod", "Plan", "ReplayWant", "ResumePlanner"]

ReplayWant = Literal["none", "full"]


class OpenMethod(StrEnum):
    NEW = "new"
    LOAD = "load"
    RESUME = "resume"


@dataclass(frozen=True, slots=True)
class Plan:
    method: OpenMethod
    replayed: ReplayWant


class ResumePlanner:
    @staticmethod
    def plan(caps: AgentCaps, want: ReplayWant | None) -> Plan:
        if want is None:
            return Plan(OpenMethod.NEW, "none")
        if want == "none":
            if caps.resume:
                return Plan(OpenMethod.RESUME, "none")
            if caps.load_session:
                return Plan(OpenMethod.LOAD, "full")
        else:
            if caps.load_session:
                return Plan(OpenMethod.LOAD, "full")
            if caps.resume:
                return Plan(OpenMethod.RESUME, "none")
        return Plan(OpenMethod.NEW, "none")
