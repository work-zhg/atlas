from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import ClassVar

from atlas_base import joined

from ..catalog import CLOSED_TENANT, TableInfo, TotalRule
from ..catalog.names import title_of
from ..i18n import t
from ..warehouse import Slice, Staging, Warehouse
from .model import Filled

__all__ = [
    "Check",
    "CheckContext",
    "CheckLevel",
    "CheckReport",
    "CheckResult",
    "default_checks",
]


class CheckLevel(StrEnum):
    BLOCK = "block"
    WARN = "warn"


@dataclass(frozen=True)
class CheckResult:
    code: str
    level: CheckLevel
    passed: bool
    message: str = ""
    expected: Decimal | None = None
    actual: Decimal | None = None


@dataclass(frozen=True)
class CheckReport:
    results: tuple[CheckResult, ...]

    @property
    def blocked(self) -> bool:
        return any(not r.passed and r.level is CheckLevel.BLOCK for r in self.results)

    @property
    def warnings(self) -> list[CheckResult]:
        return [r for r in self.results if not r.passed and r.level is CheckLevel.WARN]

    def describe(self) -> str:
        return joined(
            r.message for r in self.results if not r.passed and r.level is CheckLevel.BLOCK
        )


@dataclass(frozen=True)
class CheckContext:
    table: TableInfo
    staging: Staging
    filled: Filled
    rows: int
    totals: Sequence[tuple[TotalRule, TableInfo]]
    recent_rows: Sequence[int]
    current_rows: int | None
    warehouse: Warehouse
    live: bool = False


class Check(ABC):
    code: ClassVar[str]
    level: ClassVar[CheckLevel] = CheckLevel.BLOCK

    def applies(self, ctx: CheckContext) -> bool:
        return True

    @abstractmethod
    async def run(self, ctx: CheckContext) -> list[CheckResult]: ...

    def result(
        self,
        passed: bool,
        *,
        ok: str,
        bad: str,
        expected: Decimal | int | None = None,
        actual: Decimal | int | None = None,
    ) -> CheckResult:
        return CheckResult(
            self.code,
            self.level,
            passed,
            ok if passed else bad,
            None if expected is None else Decimal(expected),
            None if actual is None else Decimal(actual),
        )


class RowCount(Check):
    code = "row_count"

    def applies(self, ctx: CheckContext) -> bool:
        return ctx.filled.source_rows is not None

    async def run(self, ctx: CheckContext) -> list[CheckResult]:
        assert ctx.filled.source_rows is not None
        low, high = sorted(ctx.filled.source_rows)
        want = f"{low}" if low == high else f"{low}–{high}"
        return [
            self.result(
                low <= ctx.rows <= high,
                ok=t("check.rowsMatch", rows=ctx.rows),
                bad=t("check.rowsDiffer", want=want, rows=ctx.rows),
                expected=low if ctx.rows < low else high,
                actual=ctx.rows,
            )
        ]


class NotShrunk(Check):
    code = "not_shrunk"

    def applies(self, ctx: CheckContext) -> bool:
        return ctx.filled.append_only and ctx.current_rows is not None

    async def run(self, ctx: CheckContext) -> list[CheckResult]:
        assert ctx.current_rows is not None
        return [
            self.result(
                ctx.rows >= ctx.current_rows,
                ok=t("check.rowsKept", rows=ctx.rows, current_rows=ctx.current_rows),
                bad=t("check.rowsShrunk", rows=ctx.rows, current_rows=ctx.current_rows),
                expected=ctx.current_rows,
                actual=ctx.rows,
            )
        ]


class PrimaryKey(Check):
    code = "primary_key"

    async def run(self, ctx: CheckContext) -> list[CheckResult]:
        piece, key = ctx.staging.slice, ctx.table.primary_key
        dup = await ctx.warehouse.duplicates(piece, key)
        empty = await ctx.warehouse.missing(piece, key)
        return [
            self.result(
                not dup and not empty,
                ok=t("check.keyOk"),
                bad=t("check.keyBad", key=list(key), dup=dup, empty=empty),
                expected=0,
                actual=dup + empty,
            )
        ]


class TenantId(Check):
    code = "tenant_id"

    async def run(self, ctx: CheckContext) -> list[CheckResult]:
        empty = await ctx.warehouse.missing(ctx.staging.slice, ["tenant_uuid"])
        return [
            self.result(
                not empty,
                ok=t("check.tenantOk"),
                bad=t("check.tenantBad", empty=empty),
                expected=0,
                actual=empty,
            )
        ]


class TotalMatch(Check):
    code = "total"

    def applies(self, ctx: CheckContext) -> bool:
        return bool(ctx.totals)

    async def run(self, ctx: CheckContext) -> list[CheckResult]:
        out = []
        # 逐个：加工文件头部写明的几条对账规则，每条是分析库里的一次加总
        for rule, upstream in ctx.totals:
            if rule.by is not None:
                out.append(await self._each(ctx, rule, rule.by, upstream))
                continue
            source = Slice(upstream.spec(), ctx.staging.biz_date)
            want = (
                Decimal(await ctx.warehouse.rows(source))
                if rule.upstream_column is None
                else await ctx.warehouse.total(source, rule.upstream_column)
            )
            got = await ctx.warehouse.total(ctx.staging.slice, rule.column)
            out.append(
                self.result(
                    want == got,
                    ok=t("check.totalMatch", column=rule.column, upstream=rule.upstream, got=got),
                    bad=t(
                        "check.totalDiffer",
                        column=rule.column,
                        upstream=rule.upstream,
                        got=got,
                        want=want,
                    ),
                    expected=want,
                    actual=got,
                )
            )
        return out

    async def _each(
        self, ctx: CheckContext, rule: TotalRule, by: str, upstream: TableInfo
    ) -> CheckResult:
        source = Slice(upstream.spec(), ctx.staging.biz_date)
        column = rule.upstream_column or rule.column
        want = await ctx.warehouse.totals(source, column, by)
        got = await ctx.warehouse.totals(ctx.staging.slice, rule.column, by)
        got.pop(CLOSED_TENANT, None)
        wrong = sorted(k for k in want.keys() | got.keys() if want.get(k) != got.get(k))
        return self.result(
            not wrong,
            ok=t("check.eachMatch", column=rule.column, upstream=rule.upstream, count=len(got)),
            bad=t(
                "check.eachDiffers",
                column=rule.column,
                upstream=rule.upstream,
                count=len(wrong),
                first=wrong[0] if wrong else "",
            ),
            expected=sum(want.values(), Decimal(0)),
            actual=sum(got.values(), Decimal(0)),
        )


class Documented(Check):
    code = "documented"

    async def run(self, ctx: CheckContext) -> list[CheckResult]:
        missing = ctx.table.undocumented()
        return [
            self.result(
                not missing,
                ok=t("check.documented"),
                bad=t("check.undocumented", missing=list(missing)),
            )
        ]


class Fluctuation(Check):
    code = "fluctuation"
    level = CheckLevel.WARN

    MIN_DAYS = 3
    MIN_ROWS = 100

    def applies(self, ctx: CheckContext) -> bool:
        days = ctx.recent_rows
        return (
            not ctx.live and len(days) >= self.MIN_DAYS and sum(days) >= self.MIN_ROWS * len(days)
        )

    async def run(self, ctx: CheckContext) -> list[CheckResult]:
        average = Decimal(sum(ctx.recent_rows)) / len(ctx.recent_rows)
        return [
            self.result(
                average / 2 <= ctx.rows <= average * 2,
                ok=t(
                    "check.volumeOk",
                    rows=ctx.rows,
                    count=len(ctx.recent_rows),
                    average=f"{average:.0f}",
                ),
                bad=t(
                    "check.volumeOdd",
                    title=title_of(ctx.table),
                    rows=ctx.rows,
                    count=len(ctx.recent_rows),
                    average=f"{average:.0f}",
                ),
                expected=average.quantize(Decimal("1")),
                actual=ctx.rows,
            )
        ]


def default_checks() -> tuple[Check, ...]:
    return (
        RowCount(),
        NotShrunk(),
        PrimaryKey(),
        TenantId(),
        TotalMatch(),
        Documented(),
        Fluctuation(),
    )
