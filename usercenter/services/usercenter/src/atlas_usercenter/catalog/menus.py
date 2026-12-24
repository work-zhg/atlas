"""可见菜单：公共菜单 ∪ 角色绑定的菜单，再补上级目录。"""

from __future__ import annotations

from collections.abc import Iterable
from typing import NotRequired, TypedDict
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ..db.models import Menu, RoleMenu
from ..states import MenuType

__all__ = ["MenuNode", "visible_menus"]


class MenuNode(TypedDict):
    """可见菜单树上的一项：目录带 children；菜单带 code、path。"""

    name: str
    icon: str | None
    children: NotRequired[list[MenuNode]]
    code: NotRequired[str]
    path: NotRequired[str | None]


async def visible_menus(
    session: AsyncSession, app_uuids: Iterable[UUID], role_uuids: Iterable[UUID]
) -> dict[UUID, tuple[list[MenuNode], set[UUID]]]:
    """每个应用的可见菜单 → {应用: (菜单树, 可见的菜单 id)}。"""
    apps = list(app_uuids)
    rids = list(role_uuids)
    by_app: dict[UUID, list[Menu]] = {a: [] for a in apps}
    if apps:
        for m in await session.scalars(
            select(Menu).where(Menu.app_uuid.in_(apps)).order_by(Menu.sort, Menu.id)
        ):
            by_app[m.app_uuid].append(m)
    bound = (
        set(await session.scalars(select(RoleMenu.menu_uuid).where(RoleMenu.role_uuid.in_(rids))))
        if rids
        else set()
    )
    return {a: _menu_tree(menus, bound) for a, menus in by_app.items()}


def _menu_tree(menus: list[Menu], bound: set[UUID]) -> tuple[list[MenuNode], set[UUID]]:
    """可见菜单 = 公共菜单 ∪ 角色绑定的菜单，再补上级目录（目录只在有可见子菜单时出现）。"""
    by_uuid = {m.uuid: m for m in menus}
    visible: set[UUID] = set()
    for m in menus:
        if m.type == MenuType.MENU and (m.is_public or m.uuid in bound):
            visible.add(m.uuid)
            parent = by_uuid.get(m.parent_uuid) if m.parent_uuid else None
            while parent is not None:
                visible.add(parent.uuid)
                parent = by_uuid.get(parent.parent_uuid) if parent.parent_uuid else None

    def build(parent: UUID | None) -> list[MenuNode]:
        out: list[MenuNode] = []
        for m in menus:
            if m.parent_uuid == parent and m.uuid in visible:
                if m.type == MenuType.DIR:
                    out.append({"name": m.name, "icon": m.icon, "children": build(m.uuid)})
                else:
                    out.append({"code": m.code, "name": m.name, "icon": m.icon, "path": m.path})
        return out

    return build(None), visible
