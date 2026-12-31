from __future__ import annotations

from dataclasses import dataclass

from .codes import Names

__all__ = ["CatalogSpec", "DataTypeSpec", "MenuSpec", "OperationSpec", "RoleSpec"]


@dataclass(frozen=True)
class OperationSpec:
    module: str
    code: str
    name: str
    translations: Names | None = None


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
    translations: Names | None = None
    readers: tuple[str, ...] | None = None


@dataclass(frozen=True)
class RoleSpec:
    code: str
    name: str
    description: str | None = None
    operations: tuple[str, ...] = ()
    menus: tuple[str, ...] = ()
    translations: Names | None = None
    system_only: bool = False


@dataclass(frozen=True)
class CatalogSpec:
    name: str
    code: str | None = None
    description: str | None = None
    icon: str | None = None
    home_url: str | None = None
    system_only: bool = False
    operations: tuple[OperationSpec, ...] = ()
    menus: tuple[MenuSpec, ...] = ()
    data_types: tuple[DataTypeSpec, ...] = ()
    roles: tuple[RoleSpec, ...] = ()
    translations: Names | None = None
    builtin: bool = False
