from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from functools import cache
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy import and_, event, or_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria
from sqlalchemy.sql import visitors

from ..db.models import AuditEvent, Base, Role, Tenant, TenantOwned

__all__ = [
    "MissingTenant",
    "catalog_scope",
    "current_tenant",
    "platform_scope",
    "set_catalog",
    "set_tenant",
    "tenant_scope",
]

_KEY = "uc_tenant"
_PLATFORM = "platform"
_CATALOG = "catalog"


class MissingTenant(RuntimeError):
    pass


def set_tenant(session: AsyncSession | Session, tenant_uuid: UUID) -> None:
    session.info[_KEY] = tenant_uuid


def set_catalog(session: AsyncSession | Session) -> None:
    session.info[_KEY] = _CATALOG


def current_tenant(session: AsyncSession | Session) -> UUID | None:
    value = session.info.get(_KEY)
    return value if isinstance(value, UUID) else None


def _swap(session: AsyncSession | Session, value: Any) -> Any:
    prev = session.info.get(_KEY)
    session.info[_KEY] = value
    return prev


def _restore(session: AsyncSession | Session, prev: Any) -> None:
    if prev is None:
        session.info.pop(_KEY, None)
    else:
        session.info[_KEY] = prev


@contextmanager
def platform_scope(session: AsyncSession | Session) -> Iterator[None]:
    prev = _swap(session, _PLATFORM)
    try:
        yield
    finally:
        _restore(session, prev)


@contextmanager
def catalog_scope(session: AsyncSession | Session) -> Iterator[None]:
    prev = _swap(session, _CATALOG)
    try:
        yield
    finally:
        _restore(session, prev)


@contextmanager
def tenant_scope(session: AsyncSession | Session, tenant_uuid: UUID) -> Iterator[None]:
    prev = _swap(session, tenant_uuid)
    try:
        yield
    finally:
        _restore(session, prev)


def _is_tenant_entity(cls: type) -> bool:
    return issubclass(cls, (TenantOwned, Role))


@cache
def _tenant_tables() -> frozenset[str]:
    return frozenset(
        m.class_.table().name for m in Base.registry.mappers if _is_tenant_entity(m.class_)
    )


def _tables_in(statement: Any, names: frozenset[str]) -> set[str]:
    keep = set(getattr(statement, "_with_options", ()))
    return {
        elem.name
        for elem in visitors.iterate(statement, {"stop_on": keep})
        if isinstance(elem, sa.Table) and elem.name in names
    }


def _condition(table: Any, name: str, scope: Any) -> Any:
    col = table.c.tenant_uuid
    if name != Role.__tablename__:
        return col == scope
    if scope == _CATALOG:
        return col.is_(None)
    return _role_seen_by(table.c, scope)


def _role_seen_by(role: Any, tenant_uuid: UUID) -> Any:
    tenant = Tenant.table()
    is_system = sa.exists().where(tenant.c.uuid == tenant_uuid, tenant.c.is_system.is_(True))
    return and_(
        or_(role.tenant_uuid.is_(None), role.tenant_uuid == tenant_uuid),
        or_(role.system_only.is_(False), is_system),
    )


def _tenant_from(fc: Any, names: frozenset[str]) -> tuple[Any, str] | None:
    base = fc
    while not isinstance(base, sa.Table):
        inner = getattr(base, "element", None)
        if inner is None or isinstance(inner, sa.Select):
            return None
        base = inner
    return (fc, base.name) if base.name in names else None


def _leading_tables(select: Any) -> Sequence[Any]:
    joined: set[Any] = set()
    parts = [*select._from_obj]
    for target, _, left, _ in select._setup_joins:
        if not isinstance(target, sa.FromClause):
            return _compiled_leading_tables(select)
        joined.add(target._deannotate())
        if left is not None:
            parts.append(left)
    found: dict[Any, None] = {}
    for part in (*parts, *select._raw_columns, *select._where_criteria):
        for source in part._from_objects:
            table = source._deannotate()
            if table in joined:
                continue
            if not isinstance(table, sa.Table):
                return _compiled_leading_tables(select)
            found[table] = None
    return list(found)


def _compiled_leading_tables(select: Any) -> Sequence[Any]:
    return [_leftmost(fc) for fc in select.get_final_froms()]


def _leftmost(fc: Any) -> Any:
    while isinstance(fc, sa.Join):
        fc = fc.left
    return fc


def _scope_every_from(statement: Any, scope: Any, names: frozenset[str]) -> Any:
    def visit_select(select: Any) -> None:
        for table in _leading_tables(select):
            hit = _tenant_from(table, names)
            if hit is not None:
                select._where_criteria += (_condition(*hit, scope),)

    def visit_join(join: Any) -> None:
        hit = _tenant_from(join.right, names)
        if hit is not None:
            join.onclause = sa.and_(join.onclause, _condition(*hit, scope))

    keep = set(getattr(statement, "_with_options", ()))
    return visitors.cloned_traverse(
        statement, {"stop_on": keep}, {"select": visit_select, "join": visit_join}
    )


@event.listens_for(Session, "do_orm_execute")
def _filter_by_tenant(state: ORMExecuteState) -> None:
    if not (state.is_select or state.is_update or state.is_delete):
        return
    if state.is_column_load or state.is_relationship_load:
        return
    scope = state.session.info.get(_KEY)
    if scope == _PLATFORM:
        return
    names = _tenant_tables()
    touched = {
        m.class_.__tablename__ for m in state.all_mappers if _is_tenant_entity(m.class_)
    } | _tables_in(state.statement, names)
    if not touched:
        return
    if scope == _CATALOG:
        owned = sorted(touched - {Role.__tablename__})
        if owned:
            raise MissingTenant(f"应用目录里不能查租户表 {owned}")
    elif not isinstance(scope, UUID):
        raise MissingTenant(f"查询租户表 {sorted(touched)} 时没有租户上下文")
    statement = state.statement
    if state.is_select:
        statement = _scope_every_from(statement, scope, names)
    if scope == _CATALOG:
        options = [
            with_loader_criteria(Role, lambda cls: cls.tenant_uuid.is_(None), include_aliases=True)
        ]
    else:
        options = [with_loader_criteria(Role, _role_seen_by(Role, scope), include_aliases=True)]
        options.append(
            with_loader_criteria(
                TenantOwned, lambda cls: cls.tenant_uuid == scope, include_aliases=True
            )
        )
    state.statement = statement.options(*options)


@event.listens_for(Session, "before_flush")
def _fill_tenant(session: Session, _ctx: Any, _instances: Any) -> None:
    scope = session.info.get(_KEY)
    for obj in session.new:
        if scope == _CATALOG and (
            isinstance(obj, TenantOwned) or (isinstance(obj, Role) and obj.tenant_uuid is not None)
        ):
            raise MissingTenant(f"应用目录里不能写租户数据 {type(obj).__name__}")
        if isinstance(obj, TenantOwned):
            if obj.tenant_uuid is None:
                if not isinstance(scope, UUID):
                    raise MissingTenant(f"写入 {type(obj).__name__} 时没有租户上下文")
                obj.tenant_uuid = scope
            elif isinstance(scope, UUID) and obj.tenant_uuid != scope:
                raise MissingTenant(f"在租户 {scope} 的上下文里写入别的租户的 {type(obj).__name__}")
        elif isinstance(obj, AuditEvent) and obj.tenant_uuid is None and isinstance(scope, UUID):
            obj.tenant_uuid = scope
