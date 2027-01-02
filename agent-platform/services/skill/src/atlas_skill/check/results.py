from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import cast

from atlas_tenancy import TenantScope
from sqlalchemy import select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import SkillCheckResult
from .items import CheckItem, Kind, Subject
from .rules import RULES_VERSION, Finding

__all__ = ["CheckResult", "CheckResults", "ModelState"]


class ModelState(StrEnum):
    NONE = "none"
    DONE = "done"
    TOO_LARGE = "too_large"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True)
class CheckResult:
    subject: Subject
    rules: tuple[Finding, ...] = ()
    model: tuple[Finding, ...] = ()
    model_state: ModelState = ModelState.NONE
    problem: str | None = None
    rules_version: int = RULES_VERSION

    @property
    def settled(self) -> bool:
        return self.rules_version >= RULES_VERSION and (
            self.model_state is not ModelState.UNAVAILABLE
        )

    @property
    def unfinished(self) -> tuple[CheckItem, ...]:
        if self.model_state in (ModelState.NONE, ModelState.DONE):
            return ()
        return self.subject.model_items

    def findings(self) -> list[Finding]:
        written = {f.id: f for f in self.model}
        out = [self._explained(f, written.get(f.id)) for f in self.rules]
        known = {f.id for f in self.rules}
        return [*out, *(f for f in self.model if f.id not in known)]

    @staticmethod
    def _explained(finding: Finding, by_model: Finding | None) -> Finding:
        if by_model is None:
            return finding
        fix = finding.fix if finding.fix is not None else by_model.fix
        return replace(finding, fix=fix, why=finding.why or by_model.why)


class CheckResults:
    def __init__(self, session: AsyncSession) -> None:
        self._s = session

    async def of(self, subjects: Collection[Subject]) -> dict[Subject, CheckResult]:
        if not subjects:
            return {}
        rows = await self._s.scalars(
            select(SkillCheckResult).where(
                tuple_(SkillCheckResult.kind, SkillCheckResult.fingerprint).in_(
                    sorted({(s.kind, s.fingerprint) for s in subjects})
                )
            )
        )
        return {r.subject: r for r in map(_read, rows)}

    async def save(self, results: Sequence[CheckResult]) -> None:
        if not results:
            return
        stmt = insert(SkillCheckResult).values(
            [
                {
                    "tenant_uuid": TenantScope.require(),
                    "kind": r.subject.kind,
                    "fingerprint": r.subject.fingerprint,
                    "rules_version": r.rules_version,
                    "findings": [f.as_json() for f in r.rules],
                    "model_state": r.model_state.value,
                    "model_findings": [f.as_json() for f in r.model],
                    "model_problem": {"reason": r.problem} if r.problem else {},
                }
                for r in results
            ]
        )
        new = stmt.excluded
        await self._s.execute(
            stmt.on_conflict_do_update(
                index_elements=["tenant_uuid", "kind", "fingerprint"],
                set_={
                    "rules_version": new.rules_version,
                    "findings": new.findings,
                    "model_state": new.model_state,
                    "model_findings": new.model_findings,
                    "model_problem": new.model_problem,
                    "updated_at": new.updated_at,
                },
                where=(SkillCheckResult.model_state != ModelState.DONE.value)
                | (SkillCheckResult.rules_version < new.rules_version),
            )
        )


def _read(row: SkillCheckResult) -> CheckResult:
    return CheckResult(
        Subject(cast(Kind, row.kind), row.fingerprint),
        tuple(Finding.from_json(f) for f in row.findings),
        tuple(Finding.from_json(f) for f in row.model_findings),
        ModelState(row.model_state),
        row.model_problem.get("reason"),
        row.rules_version,
    )
