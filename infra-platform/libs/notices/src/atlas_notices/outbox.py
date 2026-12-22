"""等事务提交再发。

登记的通知按事务一层层记：保存点（begin_nested）里登记的，保存点释放时并到外面一层，回滚时只丢自己
那一层；最外层提交了才真的发。

★ 不能直接在 after_commit 里全发出去、在 after_rollback 里全清掉：SQLAlchemy 在保存点释放、回滚时
  也触发这两个事件 —— 前者会在外层还没提交时就发，后者会把外层登记的一起丢掉。
★ 收尾用 after_transaction_end：提交、回滚、会话直接关掉都会走到，会话对象接着用时不会带着上一个
  事务登记的通知。
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from uuid import UUID

from atlas_redis import Notice, NoticeBus
from sqlalchemy import event
from sqlalchemy.orm import Session, SessionTransaction

__all__ = ["hold"]

_KEY = "atlas_notices"

#: 发到哪、哪种、哪个企业 → 编号（用 dict 去重并保持先后）；None 表示「全部」，盖过具体的编号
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
