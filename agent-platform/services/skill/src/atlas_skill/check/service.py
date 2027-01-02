from __future__ import annotations

import asyncio
import posixpath
from collections.abc import Mapping
from dataclasses import replace
from pathlib import Path

from .items import CheckItem
from .package import ArchiveGuard, Limits, RawPackage
from .report import CheckReport
from .results import CheckResult, ModelState
from .reviewer import ModelReviewer, ModelUnavailable, TooLarge
from .rules import RULES_VERSION, Finding, RuleScan
from .scanner import ParsedSkill, StructureCheck
from .targets import MANUAL, Target

__all__ = ["Material", "PackageCheck", "SafetyCheck"]


class PackageCheck:
    @staticmethod
    def load_zip(data: bytes, limits: Limits) -> RawPackage:
        return ArchiveGuard.read_zip(data, limits)

    @staticmethod
    def load_dir(path: Path, limits: Limits) -> RawPackage:
        return ArchiveGuard.read_dir(path, limits)

    @staticmethod
    def parse(pkg: RawPackage, *, description_max: int) -> ParsedSkill:
        return StructureCheck.parse(pkg, description_max=description_max)

    @staticmethod
    def by_rules(pkg: RawPackage, parsed: ParsedSkill) -> CheckReport:
        targets = [x for x in Target.package(parsed.files) if x.subject.kind != "consistency"]
        texts = Material(pkg.files, parsed.description)
        report = CheckReport.of(
            targets, {x.subject: CheckResult(x.subject, texts.scan(x)) for x in targets}
        )
        return replace(report, passed=[i for i in report.passed if i is not CheckItem.MISMATCH])


class Material:
    def __init__(self, files: Mapping[str, bytes], description: str) -> None:
        self._files = files
        self._description = description

    def text(self, target: Target) -> str:
        if target.subject.kind == "description":
            return self._description
        return self._files[target.path].decode("utf-8", errors="replace")

    def scan(self, target: Target) -> tuple[Finding, ...]:
        suffix = posixpath.splitext(target.path)[1].lower()
        return tuple(RuleScan.scan(target.subject.kind, self.text(target), suffix=suffix))

    def scripts(self, paths: list[str]) -> dict[str, str]:
        return {p: self._files[p].decode("utf-8", errors="replace") for p in paths}


class SafetyCheck:
    def __init__(self, reviewer: ModelReviewer) -> None:
        self._reviewer = reviewer

    async def examine(
        self,
        target: Target,
        material: Material,
        scripts: list[str],
        known: CheckResult | None = None,
        *,
        down: str | None = None,
    ) -> CheckResult:
        if known is not None and known.settled:
            return known
        rules = await asyncio.to_thread(material.scan, target)
        if known is not None and known.model_state is not ModelState.UNAVAILABLE:
            return replace(known, rules=rules, rules_version=RULES_VERSION)
        if not target.subject.model_items:
            return CheckResult(target.subject, rules)
        if down is not None:
            return CheckResult(
                target.subject, rules, model_state=ModelState.UNAVAILABLE, problem=down
            )
        try:
            found = await self._ask(target, material, scripts, rules)
        except TooLarge:
            return CheckResult(target.subject, rules, model_state=ModelState.TOO_LARGE)
        except ModelUnavailable as exc:
            return CheckResult(
                target.subject, rules, model_state=ModelState.UNAVAILABLE, problem=exc.reason
            )
        return CheckResult(target.subject, rules, tuple(found), ModelState.DONE)

    async def _ask(
        self,
        target: Target,
        material: Material,
        scripts: list[str],
        rules: tuple[Finding, ...],
    ) -> list[Finding]:
        kind = target.subject.kind
        if kind == "consistency":
            manual = material.scripts([MANUAL])[MANUAL]
            return await self._reviewer.consistency(manual, material.scripts(scripts))
        return await self._reviewer.review(kind, target.path, material.text(target), rules)
