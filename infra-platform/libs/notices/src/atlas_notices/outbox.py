from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from uuid import UUID

from atlas_redis import Notice, NoticeBus
from sqlalchemy import event
from sqlalchemy.orm import Session, SessionTransaction

__all__ = ["hold"]

_KEY = "atlas_notices"

type _Target = tuple[NoticeBus, Notice, UUID | None]
type _Held = dict[_Target, dict[str, None] | None]


def hold(
    session: Session,
    bus: NoticeBus,
    notice: Notice,
    tenant: UUID | None,
    ids: Iterable[UUID | str],
) -> None:
    level = session.get_nested_transaction() or session.get_transaction()
    if level is None:
        bus.publish_soon(notice, ids, tenant=tenant)
        return
    layers: dict[SessionTransaction, _Held] = session.info.setdefault(_KEY, defaultdict(dict))
    _merge(layers[level], (bus, notice, tenant), dict.fromkeys(str(i) for i in ids) or None)


def _merge(held: _Held, target: _Target, ids: dict[str, None] | None) -> None:
    if target not in held:
        held[target] = ids
        return
    known = held[target]
    held[target] = None if known is None or ids is None else known | ids


@event.listens_for(Session, "after_commit")
def _committed(session: Session) -> None:
    layers = session.info.get(_KEY)
    if not layers:
        return
    savepoint = session.get_nested_transaction()
    if savepoint is None:
        for held in layers.values():
            for (bus, notice, tenant), ids in held.items():
                bus.publish_soon(notice, ids or (), tenant=tenant)
        layers.clear()
        return
    outer = savepoint.parent
    if outer is not None:
        for target, ids in layers.pop(savepoint, {}).items():
            _merge(layers[outer], target, ids)


@event.listens_for(Session, "after_transaction_end")
def _ended(session: Session, transaction: SessionTransaction) -> None:
    layers = session.info.get(_KEY)
    if layers:
        layers.pop(transaction, None)
