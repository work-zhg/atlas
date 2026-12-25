"""ConnectionTester：测试连接（c4-model/report/code-connections.html）。

    地址检查 → 连上 → 版本 → 能读几张表 → 账号能不能写（指标库没有后两样）

前三步不过就失败；账号能写只在报告里提醒（企业可能只有这一个账号），不拦。平台登记的连接也走这一遍，
只是不查地址（trusted）。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any, TypedDict

from .dialects import DbError, DbErrorKind, Driver
from .guard import AddressGuard, UnresolvableAddress, UnsafeAddress
from .model import ConnectionSpec

__all__ = ["ConnectionTester", "TestFailure", "TestReport"]

#: 测试连接时建连接、每条查询的超时（秒）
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
    #: 账号能不能写（能写只提醒换只读账号）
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
            return TestReport(False, failure=TestFailure.UNSAFE_ADDRESS, message=str(exc))
        except UnresolvableAddress as exc:
            return TestReport(False, failure=TestFailure.UNREACHABLE, message=str(exc))
        try:
            async with await driver.connect(ip, spec, password, timeout=TEST_TIMEOUT_S) as s:
                seen = await driver.probe(s, spec)
        except DbError as exc:
            failure = _KIND_TO_FAILURE.get(exc.kind, TestFailure.FAILED)
            return TestReport(False, failure=failure, message=exc.message)
        message = f"连接正常 · {seen.version}"
        if seen.tables is not None:
            message += f" · {seen.tables} 张表"
        if seen.writable:
            message += "。这个账号能写数据，建议换只读账号"
        return TestReport(
            True,
            version=seen.version,
            tables=seen.tables,
            writable=seen.writable,
            message=message,
        )
