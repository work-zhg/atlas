from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, TypedDict

from atlas_base import said

from ..i18n import t
from .dialects import DbError, DbErrorKind, Driver, Probe
from .guard import AddressGuard, UnresolvableAddress, UnsafeAddress
from .model import ConnectionSpec

__all__ = ["ConnectionTester", "TestFailure", "TestReport"]

TEST_TIMEOUT_S = 10.0


class TestFailure(StrEnum):
    UNSAFE_ADDRESS = "unsafe_address"
    UNREACHABLE = "unreachable"
    AUTH_FAILED = "auth_failed"
    NO_DATABASE = "no_database"
    FAILED = "failed"


class TestReportOut(TypedDict):
    ok: bool
    version: str | None
    tables: int | None
    writable: bool | None
    failure: TestFailure | None
    message: str


@dataclass(frozen=True)
class TestReport:
    ok: bool
    version: str | None = None
    tables: int | None = None
    writable: bool | None = None
    failure: TestFailure | None = None
    message: str = ""

    def view(self) -> TestReportOut:
        return {
            "ok": self.ok,
            "version": self.version,
            "tables": self.tables,
            "writable": self.writable,
            "failure": self.failure,
            "message": self.message,
        }


_KIND_TO_FAILURE = {
    DbErrorKind.AUTH_FAILED: TestFailure.AUTH_FAILED,
    DbErrorKind.NO_DATABASE: TestFailure.NO_DATABASE,
    DbErrorKind.UNREACHABLE: TestFailure.UNREACHABLE,
    DbErrorKind.TIMEOUT: TestFailure.UNREACHABLE,
}


class ConnectionTester:
    def __init__(self, guard: AddressGuard) -> None:
        self._guard = guard

    async def test(
        self,
        driver: Driver[Any],
        spec: ConnectionSpec,
        password: str,
        *,
        denied: tuple[str, ...],
        allowed: tuple[str, ...] = (),
        trusted: bool = False,
    ) -> TestReport:
        try:
            ip = (
                await self._guard.resolved(spec.host)
                if trusted
                else await self._guard.pinned(spec.host, denied, allowed)
            )
        except UnsafeAddress as exc:
            return TestReport(False, failure=TestFailure.UNSAFE_ADDRESS, message=said(exc))
        except UnresolvableAddress as exc:
            return TestReport(False, failure=TestFailure.UNREACHABLE, message=said(exc))
        try:
            async with await driver.connect(ip, spec, password, timeout=TEST_TIMEOUT_S) as s:
                seen = await driver.probe(s, spec)
        except DbError as exc:
            failure = _KIND_TO_FAILURE.get(exc.kind, TestFailure.FAILED)
            return TestReport(False, failure=failure, message=exc.message)
        return TestReport(
            True,
            version=seen.version,
            tables=seen.tables,
            writable=seen.writable,
            message=_summary(seen),
        )


def _summary(seen: Probe) -> str:
    if seen.tables is None:
        found = t("source.connected", version=seen.version)
    else:
        found = t("source.connectedTables", version=seen.version, count=seen.tables)
    if not seen.writable:
        return found
    return t("source.writable", found=found)
