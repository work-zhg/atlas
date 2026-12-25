from __future__ import annotations

import hashlib
import logging
import math
import random
import time
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from uuid import UUID

from ..shared.health import AccountIssue, IssueRecord, RouteHealth
from ..shared.kernel import FailureKind, Route, UpstreamFailure

__all__ = [
    "AccountIssue",
    "FailurePolicy",
    "IssueRecord",
    "RouteHealth",
    "RouteSelector",
    "StickyPlacement",
    "Verdict",
]

logger = logging.getLogger(__name__)

DEFAULT_COOL_S = 60.0
MAX_COOL_S = 3600.0


@dataclass(frozen=True)
class Verdict:
    switch: bool
    cool_route_s: float | None = None
    account_issue: AccountIssue | None = None


class FailurePolicy:
    @staticmethod
    def verdict(failure: UpstreamFailure) -> Verdict:
        match failure.kind:
            case FailureKind.BAD_REQUEST | FailureKind.CONTEXT_LENGTH_EXCEEDED:
                return Verdict(switch=False)
            case FailureKind.RATE_LIMITED:
                wait = failure.retry_after_s if failure.retry_after_s else DEFAULT_COOL_S
                return Verdict(switch=True, cool_route_s=min(max(wait, 1.0), MAX_COOL_S))
            case FailureKind.AUTH_FAILED:
                return Verdict(switch=True, account_issue=AccountIssue.AUTH_FAILED)
            case FailureKind.NO_BALANCE:
                return Verdict(switch=True, account_issue=AccountIssue.NO_BALANCE)
            case _:
                return Verdict(switch=True, cool_route_s=DEFAULT_COOL_S)


class StickyPlacement:
    @staticmethod
    def score(session_key: str, route: Route) -> float:
        digest = hashlib.sha256(f"{session_key}|{route.uuid}".encode()).digest()
        unit = (int.from_bytes(digest[:8], "big") + 1) / (2**64 + 2)
        return -max(route.weight, 1) / math.log(unit)

    @classmethod
    def rank(cls, session_key: str, routes: Iterable[Route]) -> list[Route]:
        return sorted(routes, key=lambda r: cls.score(session_key, r), reverse=True)

    @staticmethod
    def weighted_order(routes: Iterable[Route]) -> list[Route]:
        return sorted(
            routes,
            key=lambda r: -max(r.weight, 1) / math.log(random.uniform(1e-12, 1.0 - 1e-12)),
            reverse=True,
        )


class RouteSelector:
    def __init__(self, health: RouteHealth) -> None:
        self.health = health

    async def pick(
        self,
        routes: Sequence[Route],
        session_key: str | None = None,
        *,
        tried: Iterable[UUID] = (),
    ) -> Route | None:
        tried_set = set(tried)
        cooling, issues = await self.health.snapshot(routes)
        usable = [
            r
            for r in routes
            if r.account.enabled and r.uuid not in tried_set and r.account.uuid not in issues
        ]
        if not usable:
            return None
        now = time.time()
        for priority in sorted({r.priority for r in usable}):
            group = [r for r in usable if r.priority == priority]
            ordered = (
                StickyPlacement.rank(session_key, group)
                if session_key
                else StickyPlacement.weighted_order(group)
            )
            for route in ordered:
                if cooling.get(route.uuid, 0) <= now:
                    return route
        candidate = min(usable, key=lambda r: cooling.get(r.uuid, 0))
        if await self.health.try_acquire_probe(candidate.uuid):
            return candidate
        return None

    async def cooling_retry_after(self, routes: Sequence[Route]) -> float | None:
        cooling, issues = await self.health.snapshot(routes)
        usable = [r for r in routes if r.account.enabled and r.account.uuid not in issues]
        if not usable:
            return None
        now = time.time()
        waits = [cooling.get(r.uuid, 0.0) - now for r in usable]
        earliest = min(waits)
        return max(1.0, earliest) if earliest > 0 else 1.0

    async def report(self, route: Route, failure: UpstreamFailure) -> Verdict:
        verdict = FailurePolicy.verdict(failure)
        if verdict.cool_route_s:
            await self.health.cool(route.uuid, verdict.cool_route_s)
        if verdict.account_issue:
            await self.health.mark(route.account.uuid, verdict.account_issue, failure.message)
        return verdict

    async def unusable_reasons(self, routes: Sequence[Route]) -> dict[UUID, IssueRecord]:
        _, issues = await self.health.snapshot(routes)
        return issues
