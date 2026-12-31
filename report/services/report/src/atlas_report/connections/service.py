from __future__ import annotations

import builtins
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from atlas_base import dump_text, utcnow
from atlas_kmsclient import KmsClient, KmsError
from pydantic import SecretStr
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import Conflict, Invalid, NotFound, SourceUnreachable, Unavailable
from ..i18n import t
from ..params import Params
from .dialects import ColumnInfo, DbError, PromSession, TableInfo
from .model import (
    DEFAULT_PORT,
    Connection,
    ConnectionSpec,
    ConnStatus,
    DbKind,
    QueryLimits,
    SslMode,
)
from .repository import ConnectionRepository
from .runner import QueryRunner
from .tester import ConnectionTester, TestFailure, TestReport

__all__ = ["ConnectionDraft", "ConnectionService"]

_FAILED = (ConnStatus.UNREACHABLE.value, ConnStatus.AUTH_FAILED.value)


@dataclass
class ConnectionDraft:
    name: str
    kind: DbKind
    host: str
    database: str = ""
    account: str = ""
    port: int | None = None
    schema: str | None = None
    ssl_mode: SslMode = SslMode.DISABLE
    password: SecretStr | None = None
    description: str | None = None
    timeout_s: int | None = None
    max_concurrent: int | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def needs_password(self) -> bool:
        return self.kind.sql or bool(self.account.strip())

    def secret(self) -> SecretStr | None:
        if not self.needs_password:
            return None
        if self.password is None:
            raise Invalid("PASSWORD_REQUIRED", t("source.passwordRequired"))
        return self.password

    def spec(self) -> ConnectionSpec:
        return ConnectionSpec(
            kind=self.kind,
            host=self.host.strip(),
            port=self.port or DEFAULT_PORT[self.kind],
            database=self.database.strip() if self.kind.sql else "",
            schema=(self.schema or "").strip() or None if self.kind is DbKind.POSTGRESQL else None,
            ssl_mode=self.ssl_mode,
            account=self.account.strip(),
        )

    def limits(self, system: Params) -> QueryLimits:
        return QueryLimits(
            self.timeout_s or system.default_timeout_s,
            self.max_concurrent or system.default_concurrency,
        ).clamp(system)


class ConnectionService:
    def __init__(
        self,
        session: AsyncSession,
        runner: QueryRunner,
        tester: ConnectionTester,
        kms: KmsClient,
        *,
        kms_key: str,
        params: Callable[[], Awaitable[Params]],
    ) -> None:
        self.session = session
        self.repo = ConnectionRepository(session)
        self.runner = runner
        self._tester = tester
        self._kms = kms
        self._kms_key = kms_key
        self._params = params

    async def list(self) -> list[Connection]:
        return await self.repo.list()

    async def names(self, uuids: Iterable[UUID]) -> dict[UUID, str]:
        return await self.repo.names(uuids)

    async def get(self, conn_uuid: UUID, *, lock: str | None = None) -> Connection:
        conn = await self.repo.get(conn_uuid, lock=lock)
        if conn is None:
            raise NotFound("CONNECTION_NOT_FOUND", t("source.missing"))
        return conn

    async def release_session(self) -> None:
        await self.session.commit()

    async def tables(self, conn_uuid: UUID) -> builtins.list[TableInfo]:
        conn = await self.get(conn_uuid)
        self._require_sql(conn)
        system = await self._params()
        await self.release_session()
        try:
            return await self.runner.metadata(
                conn, lambda d, s: d.tables(s, conn.spec()), system=system, cache_key="tables"
            )
        except DbError as exc:
            raise SourceUnreachable(conn.shown, exc.message) from exc

    async def describe(
        self, conn_uuid: UUID, table: str, *, fresh: bool = False, lock: str | None = None
    ) -> builtins.list[ColumnInfo]:
        conn = await self.get(conn_uuid, lock=lock)
        return await self.describe_conn(conn, table, fresh=fresh)

    async def describe_conn(
        self, conn: Connection, table: str, *, fresh: bool = False
    ) -> builtins.list[ColumnInfo]:
        self._require_sql(conn)
        system = await self._params()
        if fresh:
            self.runner.forget_schema(conn.conn_uuid)
        return await self.runner.metadata(
            conn,
            lambda d, s: d.columns(s, conn.spec(), table),
            system=system,
            cache_key=f"cols:{table}",
        )

    async def metrics(self, conn_uuid: UUID) -> dict[str, tuple[str, str]]:
        conn = await self.get(conn_uuid)
        if conn.sql:
            raise Invalid("CONNECTION_KIND_MISMATCH", t("source.notPrometheus", name=conn.shown))

        async def fetch(session: PromSession, _: int) -> dict[str, tuple[str, str]]:
            return await session.metrics()

        system = await self._params()
        await self.release_session()
        try:
            return await self.runner.query(conn, fetch, system=system)
        except DbError as exc:
            raise SourceUnreachable(conn.shown, exc.message) from exc

    @staticmethod
    def _require_sql(conn: Connection) -> None:
        if not conn.sql:
            raise Invalid(
                "CONNECTION_KIND_MISMATCH",
                t("source.isPrometheus", name=conn.shown),
            )

    async def test_draft(self, draft: ConnectionDraft) -> TestReport:
        return await self._test(draft.spec(), _plain(draft.secret()))

    async def test_saved(self, conn_uuid: UUID, draft: ConnectionDraft | None = None) -> TestReport:
        conn = await self.get(conn_uuid)
        spec = draft.spec() if draft else conn.spec()
        if conn.password_kms is None or (
            draft is not None and (draft.password is not None or not draft.needs_password)
        ):
            password = _plain(draft.secret()) if draft else ""
        else:
            password = await self._decrypt(conn.password_kms)
        await self.release_session()
        report = await self._test(spec, password)
        if draft is None or (draft.password is None and not conn.needs_retest(spec)):
            await self._record(conn, report)
        return report

    async def _test(self, spec: ConnectionSpec, password: str) -> TestReport:
        system = await self._params()
        return await self._tester.test(
            self.runner.driver(spec.kind),
            spec,
            password,
            denied=system.denied_networks,
            allowed=system.allowed_networks,
        )

    async def add(self, draft: ConnectionDraft, operator: str) -> tuple[Connection, TestReport]:
        password = draft.secret()
        await self._unique_name(draft.name)
        report = await self.test_draft(draft)
        if not report.ok:
            raise Invalid("CONNECTION_TEST_FAILED", report.message, report=report.view())
        system = await self._params()
        limits = draft.limits(system)
        spec = draft.spec()
        conn = Connection(
            name=draft.name.strip(),
            description=(draft.description or "").strip() or None,
            kind=spec.kind.value,
            host=spec.host,
            port=spec.port,
            database_name=spec.database,
            schema_name=spec.schema,
            ssl_mode=spec.ssl_mode.value,
            account=spec.account,
            password_kms=await self._encrypt(password),
            timeout_s=limits.timeout_s,
            max_concurrent=limits.max_concurrent,
            created_by=operator,
        )
        self._mark(conn, report)
        self.repo.add(conn)
        await self.repo.save()
        return conn, report

    async def update(
        self, conn_uuid: UUID, draft: ConnectionDraft, *, expected_version: int
    ) -> tuple[Connection, TestReport | None]:
        conn = await self.get(conn_uuid)
        if conn.row_version != expected_version:
            raise Conflict("VERSION_CONFLICT", t("source.changed"))
        if draft.name.strip() != conn.name:
            await self._unique_name(draft.name)
        spec = draft.spec()
        report: TestReport | None = None
        if draft.password is not None or conn.needs_retest(spec):
            report = await self.test_saved(conn_uuid, draft)
            if not report.ok:
                raise Invalid("CONNECTION_TEST_FAILED", report.message, report=report.view())
        system = await self._params()
        limits = draft.limits(system)
        conn.revise(name=draft.name, description=draft.description, spec=spec)
        conn.timeout_s, conn.max_concurrent = limits.timeout_s, limits.max_concurrent
        if draft.password is not None or not draft.needs_password:
            conn.password_kms = await self._encrypt(draft.secret())
        if report is not None:
            self._mark(conn, report)
        await self.repo.save()
        self.runner.forget_schema(conn.conn_uuid)
        return conn, report

    async def remove(self, conn_uuid: UUID) -> None:
        conn = await self.get(conn_uuid, lock="update")
        await self.repo.delete(conn)
        await self.runner.drop(conn_uuid)

    async def mark_failure(self, conn: Connection, status: ConnStatus, reason: str) -> None:
        await self.session.execute(
            update(Connection)
            .where(Connection.conn_uuid == conn.conn_uuid)
            .values(
                status=status.value,
                status_reason=reason[:500],
                status_reason_text=dump_text(reason),
                updated_at=Connection.updated_at,
            )
            .execution_options(synchronize_session=False)
        )

    async def mark_reachable(self, conn: Connection) -> None:
        if conn.status not in _FAILED:
            return
        await self.session.execute(
            update(Connection)
            .where(Connection.conn_uuid == conn.conn_uuid, Connection.status.in_(_FAILED))
            .values(
                status=ConnStatus.OK.value,
                status_reason=None,
                status_reason_text=None,
                checked_at=utcnow(),
                updated_at=Connection.updated_at,
            )
            .execution_options(synchronize_session=False)
        )

    async def _record(self, conn: Connection, report: TestReport) -> None:
        probe = Connection()
        self._mark(probe, report)
        values: dict[str, Any] = {
            "status": probe.status,
            "status_reason": probe.status_reason,
            "status_reason_text": probe.status_reason_text,
            "checked_at": probe.checked_at,
            "updated_at": Connection.updated_at,
        }
        if report.ok:
            values |= {"server_version": probe.server_version, "writable": probe.writable}
        await self.session.execute(
            update(Connection)
            .where(Connection.conn_uuid == conn.conn_uuid)
            .values(**values)
            .execution_options(synchronize_session=False)
        )

    async def _unique_name(self, name: str) -> None:
        if not name.strip():
            raise Invalid("NAME_REQUIRED", t("common.nameRequired"))
        if await self.repo.by_name(name.strip()) is not None:
            raise Conflict("NAME_TAKEN", t("source.nameTaken", name=name.strip()))

    def _mark(self, conn: Connection, report: TestReport) -> None:
        if report.ok:
            conn.status, conn.problem = ConnStatus.OK.value, None
            conn.server_version = report.version
            conn.writable = report.writable
        else:
            conn.status = (
                ConnStatus.AUTH_FAILED.value
                if report.failure is TestFailure.AUTH_FAILED
                else ConnStatus.UNREACHABLE.value
            )
            conn.problem = report.message
        conn.checked_at = utcnow()

    async def _encrypt(self, password: SecretStr | None) -> str | None:
        if password is None:
            return None
        try:
            return await self._kms.encrypt(self._kms_key, password)
        except KmsError as exc:
            raise Unavailable("KMS_UNAVAILABLE", t("common.kmsBusy")) from exc

    async def _decrypt(self, ciphertext: str) -> str:
        try:
            return (await self._kms.decrypt(ciphertext)).get_secret_value()
        except KmsError as exc:
            raise Unavailable("KMS_UNAVAILABLE", t("common.kmsBusy")) from exc


def _plain(password: SecretStr | None) -> str:
    return password.get_secret_value() if password is not None else ""
