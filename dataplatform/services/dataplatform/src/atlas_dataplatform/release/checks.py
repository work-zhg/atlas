from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from typing import ClassVar

from ..catalog import TableInfo, TotalRule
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
        return "；".join(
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
        want = f"{low}" if low == high else f"{low}～{high}"
        return [
            self.result(
                low <= ctx.rows <= high,
                ok=f"行数和源头一致：{ctx.rows} 行",
                bad=f"行数对不上：源头 {want} 行，搬过来 {ctx.rows} 行",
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
                ok=f"不比已经发布的少：{ctx.rows} 行，原来 {ctx.current_rows} 行",
                bad=f"业务库里只剩 {ctx.rows} 行，比已经发布的 {ctx.current_rows} 行少，"
                "多半是它清了旧数据，不覆盖",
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
                ok="主键不重复、不为空",
                bad=f"主键 {', '.join(key)}：{dup} 组重复，{empty} 行为空",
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
                ok="每一行都有企业编号",
                bad=f"{empty} 行没有企业编号",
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
                    ok=f"{rule.column} 加起来和 {rule.upstream} 一致：{got}",
                    bad=f"{rule.column} 加起来是 {got}，{rule.upstream} 里是 {want}",
                    expected=want,
                    actual=got,
                )
            )
        return out


class Documented(Check):
    code = "documented"

    async def run(self, ctx: CheckContext) -> list[CheckResult]:
        missing = ctx.table.undocumented()
        return [
            self.result(
                not missing,
                ok="表和每个字段都有中文说明",
                bad=f"没有中文说明：{', '.join(missing)}",
            )
        ]


class Fluctuation(Check):
    code = "fluctuation"
    level = CheckLevel.WARN

    MIN_DAYS = 3
    MIN_ROWS = 100

    def applies(self, ctx: CheckContext) -> bool:
        days = ctx.recent_rows
        return len(days) >= self.MIN_DAYS and sum(days) >= self.MIN_ROWS * len(days)

    async def run(self, ctx: CheckContext) -> list[CheckResult]:
        average = Decimal(sum(ctx.recent_rows)) / len(ctx.recent_rows)
        return [
            self.result(
                average / 2 <= ctx.rows <= average * 2,
                ok=f"和平时差不多：{ctx.rows} 行，"
                f"前 {len(ctx.recent_rows)} 天平均 {average:.0f} 行",
                bad=f"{ctx.table.title} 有 {ctx.rows} 行，"
                f"前 {len(ctx.recent_rows)} 天平均 {average:.0f} 行",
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
