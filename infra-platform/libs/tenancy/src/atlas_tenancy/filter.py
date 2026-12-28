from __future__ import annotations

from collections.abc import Sequence
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy import event
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria
from sqlalchemy.orm.attributes import get_history
from sqlalchemy.sql import visitors

from .context import SystemReason, TenantViolation, raw_scope
from .model import TenantOwned

__all__: list[str] = []


def _tenant_entities(state: ORMExecuteState) -> list[str]:
    return [m.class_.__name__ for m in state.all_mappers if issubclass(m.class_, TenantOwned)]


def _tenant_table_names() -> frozenset[str]:
    names: set[str] = set()
    stack = list(TenantOwned.__subclasses__())
    while stack:
        cls = stack.pop()
        stack.extend(cls.__subclasses__())
        table = getattr(cls, "__table__", None)
        if table is not None:
            names.add(table.fullname)
    return frozenset(names)


def _tenant_tables_in(statement: Any, names: frozenset[str]) -> set[str]:
    keep = set(getattr(statement, "_with_options", ()))
    found: set[str] = set()
    for elem in visitors.iterate(statement, {"stop_on": keep}):
        if isinstance(elem, sa.Table) and elem.fullname in names:
            found.add(elem.fullname)
    return found


def _tenant_from(fc: Any, names: frozenset[str]) -> Any | None:
    base = fc
    while not isinstance(base, sa.Table):
        inner = getattr(base, "element", None)
        if inner is None or isinstance(inner, sa.Select):
            return None
        base = inner
    return fc if base.fullname in names else None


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


def _scope_every_from(statement: Any, scope: UUID, names: frozenset[str]) -> Any:
    def visit_select(select: Any) -> None:
        for table in _leading_tables(select):
            hit = _tenant_from(table, names)
            if hit is not None:
                select._where_criteria += (hit.c.tenant_uuid == scope,)

    def visit_join(join: Any) -> None:
        hit = _tenant_from(join.right, names)
        if hit is not None:
            join.onclause = sa.and_(join.onclause, hit.c.tenant_uuid == scope)

    keep = set(getattr(statement, "_with_options", ()))
    return visitors.cloned_traverse(
        statement, {"stop_on": keep}, {"select": visit_select, "join": visit_join}
    )


class TenantFilter:
    @staticmethod
    def on_orm_execute(state: ORMExecuteState) -> None:
        if not (state.is_select or state.is_update or state.is_delete):
            return
        if state.is_column_load or state.is_relationship_load:
            return
        scope = raw_scope()
        if isinstance(scope, SystemReason):
            return
        names = _tenant_table_names()
        if not names:
            return
        touched = sorted(set(_tenant_entities(state)) | _tenant_tables_in(state.statement, names))
        if not touched:
            return
        if not isinstance(scope, UUID):
            raise TenantViolation(TenantViolation.MISSING, f"查询租户表 {touched} 时没有租户上下文")
        statement = state.statement
        if state.is_select:
            statement = _scope_every_from(statement, scope, names)
        state.statement = statement.options(
            with_loader_criteria(
                TenantOwned,
                lambda cls: cls.tenant_uuid == scope,
                include_aliases=True,
            )
        )

    @staticmethod
    def before_flush(session: Session, _ctx: Any, _instances: Any) -> None:
        scope = raw_scope()
        for obj in session.new:
            if not isinstance(obj, TenantOwned):
                continue
            if obj.tenant_uuid is None:
                if not isinstance(scope, UUID):
                    raise TenantViolation(
                        TenantViolation.MISSING, f"写入 {type(obj).__name__} 时没有租户上下文"
                    )
                obj.tenant_uuid = scope
            elif isinstance(scope, UUID) and obj.tenant_uuid != scope:
                raise TenantViolation(
                    TenantViolation.CROSS_TENANT,
                    f"在租户 {scope} 的上下文里写入别的租户的 {type(obj).__name__}",
                )
        for obj in session.dirty:
            if isinstance(obj, TenantOwned) and get_history(obj, "tenant_uuid").has_changes():
                raise TenantViolation(
                    TenantViolation.CROSS_TENANT, f"{type(obj).__name__} 的租户建好后不能改"
                )


event.listen(Session, "do_orm_execute", TenantFilter.on_orm_execute)
event.listen(Session, "before_flush", TenantFilter.before_flush)
