"""ConnectionService：管理分析库连接的唯一入口（c4-model/report/code-connections.html）。

    添加    测试通过才保存（服务端自己测，不信界面上的结果）；密码交 KMS 加密，只存密文
    改      地址、库、账号、密码任何一项变了要重新测试；版本号 + 1，旧连接池作废
    删      还有数据集建在上面就拒绝（扩展点 ConnectionUsage 由数据集领域实现）
    看表    列表和字段带库里的注释；进程里缓存 1 分钟。指标库没有表，能试一句 PromQL（sample）
    登记    平台提供的连接（register_provided）：同一个提供方只有一条，再登记一次就是覆盖
    撤销    清掉密码、标成已撤销（revoke_provided），行留着

前几样只有报表管理员能做，入口先判；登记、撤销只有平台自己的系统能做（运营接口，api/provided.py）。
平台提供的，企业来改、来删一律拒绝。
"""

from __future__ import annotations

import builtins
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass, field, replace
from typing import Any, Protocol
from uuid import UUID

from atlas_base import utcnow
from atlas_kmsclient import KmsClient, KmsError
from pydantic import SecretStr
from sqlalchemy import update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import Conflict, Forbidden, Invalid, NotFound, SourceUnreachable, Unavailable
from ..params import Params
from .dialects import ColumnInfo, DbError, PromSession, Series, TableInfo
from .model import (
    DEFAULT_PORT,
    Connection,
    ConnectionSpec,
    ConnSource,
    ConnStatus,
    DbKind,
    QueryLimits,
    SslMode,
)
from .repository import ConnectionRepository
from .runner import QueryRunner
from .tester import ConnectionTester, TestFailure, TestReport

__all__ = ["ConnectionDraft", "ConnectionService", "ConnectionUsage"]


class ConnectionUsage(Protocol):
    """删除前问「还有几个数据集建在这个库上」。本领域定义、数据集领域实现，装配时登记。"""

    async def datasets_on(self, session: AsyncSession, conn_uuid: UUID) -> int: ...


@dataclass
class ConnectionDraft:
    """界面上填的一个分析库。改的时候 password 为空 = 不改密码。"""

    name: str
    kind: DbKind
    host: str
    #: 指标库没有库，可以不登录：这两样留空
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
        """要存的密码；不用登录的是 None。该填没填抛 Invalid。"""
        if not self.needs_password:
            return None
        if self.password is None:
            raise Invalid("PASSWORD_REQUIRED", "要填密码")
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
        usage: ConnectionUsage | None = None,
    ) -> None:
        self.session = session
        self.repo = ConnectionRepository(session)
        self.runner = runner
        self._tester = tester
        self._kms = kms
        self._kms_key = kms_key
        self._params = params
        self._usage = usage

    # ── 查

    async def list(self) -> list[Connection]:
        return await self.repo.list()

    async def names(self, uuids: Iterable[UUID]) -> dict[UUID, str]:
        """一批分析库的名字，给数据集列表显示用；已删的不在结果里。"""
        return await self.repo.names(uuids)

    async def get(self, conn_uuid: UUID, *, lock: str | None = None) -> Connection:
        conn = await self.repo.get(conn_uuid, lock=lock)
        if conn is None:
            raise NotFound("CONNECTION_NOT_FOUND", "分析库不存在或已被删除")
        return conn

    async def tables(self, conn_uuid: UUID) -> builtins.list[TableInfo]:
        conn = await self.get(conn_uuid)
        self._require_sql(conn)
        system = await self._params()
        try:
            return await self.runner.metadata(
                conn, lambda d, s: d.tables(s, conn.spec()), system=system, cache_key="tables"
            )
        except DbError as exc:
            raise SourceUnreachable(conn.name, exc.message) from exc

    async def describe(
        self, conn_uuid: UUID, table: str, *, fresh: bool = False, lock: str | None = None
    ) -> builtins.list[ColumnInfo]:
        """表的字段（带注释）。lock="share"：建数据集时和删除分析库互斥。"""
        conn = await self.get(conn_uuid, lock=lock)
        return await self.describe_conn(conn, table, fresh=fresh)

    async def describe_conn(
        self, conn: Connection, table: str, *, fresh: bool = False
    ) -> builtins.list[ColumnInfo]:
        """抛 DbError：调用方决定连不上时怎么办（核对表结构时连不上不改状态）。"""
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

    @staticmethod
    def _require_sql(conn: Connection) -> None:
        if not conn.sql:
            raise Invalid(
                "CONNECTION_KIND_MISMATCH", f"「{conn.name}」是指标库，没有表；数据集从 PromQL 建"
            )

    async def sample(self, conn: Connection, promql: str) -> builtins.list[Series]:
        """一句 PromQL 现在的结果。抛 DbError：写得不对是 BAD_QUERY，带着 Prometheus 的原话。"""
        if conn.sql:
            raise Invalid(
                "CONNECTION_KIND_MISMATCH", f"「{conn.name}」不是指标库，数据集从它的表建"
            )

        async def fetch(session: PromSession, timeout_s: int) -> builtins.list[Series]:
            return await session.instant(promql, at=utcnow().timestamp(), timeout_s=timeout_s)

        return await self.runner.query(conn, fetch, system=await self._params())

    # ── 测试

    async def test_draft(self, draft: ConnectionDraft) -> TestReport:
        return await self._test(draft.spec(), _plain(draft.secret()))

    async def test_saved(self, conn_uuid: UUID, draft: ConnectionDraft | None = None) -> TestReport:
        """测试已保存的连接；draft 给了就按改过的地址测（密码没填用原来的）。"""
        conn = await self.get(conn_uuid)
        if draft is not None:
            self._editable(conn)
        if conn.revoked:
            raise Conflict("CONNECTION_REVOKED", f"平台停用了「{conn.name}」，不能测试")
        spec = draft.spec() if draft else conn.spec()
        if conn.password_kms is None or (
            draft is not None and (draft.password is not None or not draft.needs_password)
        ):
            password = _plain(draft.secret()) if draft else ""
        else:
            password = await self._decrypt(conn.password_kms)
        report = await self._test(spec, password, trusted=conn.provided)
        if conn.provided and not report.ok:
            report = replace(report, message="暂时连不上，平台恢复后会自动好")
        if draft is None:
            await self._record(conn, report)
        return report

    async def _test(
        self, spec: ConnectionSpec, password: str, *, trusted: bool = False
    ) -> TestReport:
        system = await self._params()
        return await self._tester.test(
            self.runner.driver(spec.kind),
            spec,
            password,
            denied=system.denied_networks,
            allowed=system.allowed_networks,
            trusted=trusted,
        )

    # ── 改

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
        self._editable(conn)
        if conn.row_version != expected_version:
            raise Conflict("VERSION_CONFLICT", "这个分析库刚被别人改过，请刷新后再改")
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
        self._editable(conn)
        used = await self._usage.datasets_on(self.session, conn_uuid) if self._usage else 0
        if used:
            raise Conflict(
                "CONNECTION_IN_USE",
                f"还有 {used} 个数据集建在「{conn.name}」上，先删掉这些数据集才能删分析库",
                datasets=used,
            )
        await self.repo.delete(conn)
        await self.runner.drop(conn_uuid)

    # ── 平台提供的

    async def register_provided(self, provider: str, draft: ConnectionDraft) -> Connection:
        """平台给当前企业登记一个连接。连得上才存；再登记一次就是覆盖（换密码、换地址、撤销之后
        重新开通都走这里），连接编号不变，建在上面的数据集接着用。"""
        password = draft.secret()
        spec = draft.spec()
        report = await self._test(spec, _plain(password), trusted=True)
        if not report.ok:
            raise Invalid("CONNECTION_TEST_FAILED", report.message, report=report.view())
        limits = draft.limits(await self._params())
        conn = await self.repo.by_provider(provider)
        if conn is None:
            conn = Connection(
                source=ConnSource.PROVIDED.value, provider=provider, created_by=provider
            )
            self.repo.add(conn)
        conn.revise(name=draft.name, description=draft.description, spec=spec)
        conn.password_kms = await self._encrypt(password)
        conn.timeout_s, conn.max_concurrent = limits.timeout_s, limits.max_concurrent
        self._mark(conn, report)
        try:
            await self.repo.save()
        except IntegrityError as exc:
            raise Conflict(
                "CONNECTION_REGISTERING", "同一个连接正在登记，或者名字和别的平台连接重了"
            ) from exc
        self.runner.forget_schema(conn.conn_uuid)
        return conn

    async def revoke_provided(self, provider: str) -> None:
        """清掉密码、标成已撤销，立刻取不到数。没登记过、撤过了都算成功。"""
        conn = await self.repo.by_provider(provider)
        if conn is None or conn.revoked:
            return
        conn.revoke()
        await self.repo.save()
        await self.runner.drop(conn.conn_uuid)

    @staticmethod
    def _editable(conn: Connection) -> None:
        if conn.provided:
            raise Forbidden(
                "CONNECTION_PROVIDED", f"「{conn.name}」由平台提供，不能修改，也不能删除"
            )

    async def mark_failure(self, conn: Connection, status: ConnStatus, reason: str) -> None:
        """取数时连不上、认证失败：记在连接上，分析库页能看到。不动版本号。"""
        await self.session.execute(
            update(Connection)
            # 撤销了的不改回「连不上」
            .where(
                Connection.conn_uuid == conn.conn_uuid,
                Connection.status != ConnStatus.REVOKED.value,
            )
            .values(status=status.value, status_reason=reason[:500])
            .execution_options(synchronize_session=False)
        )

    async def _record(self, conn: Connection, report: TestReport) -> None:
        """测试结果写回连接：只是一次观测，不动版本号（不让前端手里的版本过期，也不换连接池）。"""
        probe = Connection()
        self._mark(probe, report)
        values: dict[str, Any] = {
            "status": probe.status,
            "status_reason": probe.status_reason,
            "checked_at": probe.checked_at,
        }
        if report.ok:
            values |= {"server_version": probe.server_version, "writable": probe.writable}
        await self.session.execute(
            update(Connection)
            .where(
                Connection.conn_uuid == conn.conn_uuid,
                Connection.status != ConnStatus.REVOKED.value,
            )
            .values(**values)
            .execution_options(synchronize_session=False)
        )

    # ── 内部

    async def _unique_name(self, name: str) -> None:
        if not name.strip():
            raise Invalid("NAME_REQUIRED", "要填名称")
        if await self.repo.by_name(name.strip()) is not None:
            raise Conflict("NAME_TAKEN", f"已经有叫「{name.strip()}」的分析库了")

    def _mark(self, conn: Connection, report: TestReport) -> None:
        if report.ok:
            conn.status, conn.status_reason = ConnStatus.OK.value, None
            conn.server_version = report.version
            conn.writable = report.writable
        else:
            conn.status = (
                ConnStatus.AUTH_FAILED.value
                if report.failure is TestFailure.AUTH_FAILED
                else ConnStatus.UNREACHABLE.value
            )
            conn.status_reason = report.message[:500]
        conn.checked_at = utcnow()

    async def _encrypt(self, password: SecretStr | None) -> str | None:
        if password is None:
            return None
        try:
            return await self._kms.encrypt(self._kms_key, password)
        except KmsError as exc:
            raise Unavailable("KMS_UNAVAILABLE", "密钥管理暂时不可用，请稍后再保存") from exc

    async def _decrypt(self, ciphertext: str) -> str:
        try:
            return (await self._kms.decrypt(ciphertext)).get_secret_value()
        except KmsError as exc:
            raise Unavailable("KMS_UNAVAILABLE", "密钥管理暂时不可用，请稍后再试") from exc


def _plain(password: SecretStr | None) -> str:
    return password.get_secret_value() if password is not None else ""
