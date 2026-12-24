"""一个应用目录的声明：应用自己的资料、操作（带模块）、菜单、数据编码、内置角色。"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["CatalogSpec", "DataTypeSpec", "MenuSpec", "OperationSpec", "RoleSpec"]


@dataclass(frozen=True)
class OperationSpec:
    module: str
    code: str
    name: str


@dataclass(frozen=True)
class MenuSpec:
    code: str
    name: str
    icon: str
    path: str
    is_public: bool = False


@dataclass(frozen=True)
class DataTypeSpec:
    code: str
    name: str
    description: str | None = None


@dataclass(frozen=True)
class RoleSpec:
    code: str
    name: str
    description: str | None = None
    #: 操作码
    operations: tuple[str, ...] = ()
    #: 菜单编码
    menus: tuple[str, ...] = ()


@dataclass(frozen=True)
class CatalogSpec:
    """★ builtin：用户中心自己的目录（随版本发布，界面只读）。声明里没有的操作、菜单删掉，
    次序照声明，角色锁定。别的应用（运营中心推来的）只增、只改，不删没声明的 ——
    删数据编码会连带删掉授权，删角色会连带删掉授给人的角色，这类事要人在运营中心里确认着做。
    """

    name: str
    #: 内置应用没有编码
    code: str | None = None
    description: str | None = None
    icon: str | None = None
    home_url: str | None = None
    system_only: bool = False
    operations: tuple[OperationSpec, ...] = ()
    menus: tuple[MenuSpec, ...] = ()
    data_types: tuple[DataTypeSpec, ...] = ()
    roles: tuple[RoleSpec, ...] = ()
    builtin: bool = False
