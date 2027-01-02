from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass

from ..schemas import CheckOut, FindingOut, UnfinishedOut
from .items import HINTS, CheckItem, Kind, Subject
from .results import CheckResult, ModelState
from .rules import Finding, RuleScan
from .targets import Target

__all__ = ["CheckReport", "Grant", "Placed", "Unfinished"]


@dataclass(frozen=True)
class Grant:
    item: CheckItem
    subject: Subject
    unchecked: bool = False


@dataclass(frozen=True)
class Placed:
    target: Target
    finding: Finding

    @property
    def path(self) -> str:
        return self.finding.path or self.target.path

    @property
    def grant(self) -> Grant:
        return Grant(self.finding.item, self.target.subject)

    def out(self) -> FindingOut:
        one = self.finding
        return FindingOut(
            id=one.id,
            item=one.item,
            kind=self.target.subject.kind,
            path=self.path,
            line=one.line,
            text=one.text,
            fix=None if one.fix is None else RuleScan.mask(one.fix),
            why=one.why,
            by=one.by,
        )


@dataclass(frozen=True)
class Unfinished:
    target: Target
    item: CheckItem
    state: ModelState
    problem: str | None

    @property
    def grant(self) -> Grant:
        return Grant(self.item, self.target.subject, unchecked=True)

    def out(self) -> UnfinishedOut:
        return UnfinishedOut(
            item=self.item,
            path=self.target.path,
            too_large=self.state is ModelState.TOO_LARGE,
            reason=self.problem,
        )


@dataclass(frozen=True)
class CheckReport:
    targets: Sequence[Target]
    done: int
    risks: Sequence[Placed]
    approved: Sequence[Placed]
    hints: Sequence[Placed]
    unfinished: Sequence[Unfinished]
    passed: Sequence[CheckItem]

    @classmethod
    def of(
        cls,
        targets: Sequence[Target],
        results: Mapping[Subject, CheckResult],
        granted: Collection[Grant] = (),
    ) -> CheckReport:
        known = [(x, results[x.subject]) for x in targets if x.subject in results]
        placed = [Placed(x, f) for x, r in known for f in r.findings()]
        risks = [p for p in placed if p.finding.item not in HINTS]
        unfinished = [
            one
            for x, r in known
            for one in (Unfinished(x, i, r.model_state, r.problem) for i in r.unfinished)
            if one.grant not in granted
        ]
        seen = {p.finding.item for p in placed} | {u.item for u in unfinished}
        return cls(
            targets,
            len(known),
            [p for p in risks if p.grant not in granted],
            [p for p in risks if p.grant in granted],
            [p for p in placed if p.finding.item in HINTS],
            unfinished,
            [i for i in _checked({x.subject.kind for x in targets}) if i not in seen],
        )

    @property
    def complete(self) -> bool:
        return self.done == len(self.targets)

    @property
    def clean(self) -> bool:
        return self.complete and not self.risks and not self.unfinished

    def open(self) -> list[Placed | Unfinished]:
        return [*self.risks, *self.unfinished]

    def out(self) -> CheckOut:
        return CheckOut(
            risks=[p.out() for p in self.risks],
            approved=[p.out() for p in self.approved],
            hints=[p.out() for p in self.hints],
            unfinished=[u.out() for u in self.unfinished],
            passed=list(self.passed),
        )


def _checked(kinds: Iterable[Kind]) -> list[CheckItem]:
    if set(kinds) == {"description"}:
        return list(RuleScan.items("description"))
    return list(CheckItem)
