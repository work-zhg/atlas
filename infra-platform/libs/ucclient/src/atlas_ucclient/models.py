from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import IntEnum
from typing import Any, Literal, NotRequired, TypedDict, cast
from uuid import UUID

from .i18n import t

__all__ = [
    "Accessible",
    "AuthzSnapshot",
    "CreatedDigital",
    "DeptInfo",
    "DigitalEmployeeInfo",
    "DigitalGrants",
    "Grant",
    "GrantInfo",
    "GrantLevel",
    "GrantOrigin",
    "GrantScope",
    "GrantSource",
    "GrantSubject",
    "HeldData",
    "HolderInfo",
    "HolderUser",
    "Level",
    "LevelName",
    "ManagerInfo",
    "ManagerSource",
    "SubjectType",
    "TenantInfo",
    "TenantStatus",
    "UserDept",
    "UserDetail",
    "UserInfo",
    "UserStatus",
    "UserType",
]

type UserType = Literal["human", "digital"]
type UserStatus = Literal["active", "disabled"]
type TenantStatus = Literal["active", "suspended", "closed"]
type ManagerSource = Literal["own_dept", "ancestor"]
type SubjectType = Literal["USER", "DEPT"]
type GrantScope = Literal["data", "data_type"]
type GrantOrigin = Literal["api", "manual"]
type GrantLevel = Literal["READ", "WRITE", "OWNER"]
type LevelName = Literal["NONE", "READ", "WRITE", "OWNER"]


class UserInfo(TypedDict):
    id: str
    user_type: UserType
    account: str
    name: str
    email: str | None
    status: UserStatus
    dept_id: str | None
    owner_id: str | None
    locale: str
    timezone: str


class UserDept(TypedDict):
    id: str
    path: str


class ManagerInfo(TypedDict):
    id: str
    name: str
    account: str
    source: ManagerSource | None


class UserDetail(TypedDict):
    id: str
    tenant_id: str
    user_type: UserType
    account: str
    name: str
    email: str | None
    status: UserStatus
    dept: UserDept | None
    owner_id: str | None
    source_app: str | None
    external_ref: str | None
    manager: ManagerInfo | None
    locale: str
    timezone: str


class DeptInfo(TypedDict):
    id: str
    parent_id: str | None
    name: str
    leader_id: str | None


class TenantInfo(TypedDict):
    id: str
    code: str
    name: str
    status: TenantStatus
    is_system: bool
    admin_id: str | None


class DigitalEmployeeInfo(TypedDict):
    id: str
    user_type: UserType
    account: str
    name: str
    description: str | None
    owner_id: str | None
    source_app: str | None
    external_ref: str | None
    status: UserStatus


class CreatedDigital(TypedDict):
    """本应用建过的一个数字员工，不管哪家企业、停没停用。"""

    id: str
    tenant_id: str
    external_ref: str | None
    name: str
    status: UserStatus


class HeldData(TypedDict):
    app: str
    data_code: str
    data_id: str
    data_name: str | None
    permission: GrantLevel


class DigitalGrants(TypedDict):
    """直接授给一个数字员工的全部权限，别的应用授的也在里面。"""

    data: list[HeldData]
    roles: list[str]


class GrantSource(TypedDict):
    """有效级别从哪来。"""

    type: SubjectType
    level: GrantLevel
    scope: GrantScope
    dept: NotRequired[str | None]
    include_sub: NotRequired[bool]


class HolderUser(TypedDict):
    id: str
    account: str
    name: str


class HolderInfo(TypedDict):
    """实际有权限的一个人（部门授权已经展开到人）。"""

    user: HolderUser
    permission: GrantLevel
    sources: list[GrantSource]


class Level(IntEnum):
    NONE = 0
    READ = 1
    WRITE = 2
    OWNER = 3

    @classmethod
    def of(cls, raw: Any) -> Level:
        return cls.__members__.get(str(raw or "").upper(), cls.NONE)

    @property
    def code(self) -> LevelName:
        return cast(LevelName, self.name)

    @property
    def text(self) -> str:
        return _LEVEL_TEXT[self]


_LEVEL_TEXT = {
    Level.NONE: t("level.none"),
    Level.READ: t("level.read"),
    Level.WRITE: t("level.write"),
    Level.OWNER: "Owner",
}


class GrantSubject(TypedDict):
    """授给谁：人（含数字员工）或部门。"""

    type: SubjectType
    id: str
    name: str
    account: NotRequired[str]
    status: NotRequired[UserStatus]
    user_type: NotRequired[UserType]


class GrantInfo(TypedDict):
    """一条数据上已有的一条授权。"""

    id: str
    permission: GrantLevel
    subject: GrantSubject
    include_sub: bool
    source: GrantOrigin
    granted_at: str


@dataclass(frozen=True)
class AuthzSnapshot:
    uid: str
    name: str = ""
    account: str = ""
    status: str = "active"
    tenant: UUID | None = None
    can_access: bool = False
    operations: frozenset[str] = frozenset()
    roles: tuple[str, ...] = ()
    menus: tuple[Any, ...] = ()

    @property
    def disabled(self) -> bool:
        return self.status == "disabled"

    @classmethod
    def of(cls, body: Mapping[str, Any]) -> AuthzSnapshot:
        user = body.get("user") or {}
        return cls(
            uid=str(user.get("id") or ""),
            name=str(user.get("name") or ""),
            account=str(user.get("account") or ""),
            status=str(user.get("status") or "active"),
            tenant=_uuid(user.get("tenant_id")),
            can_access=bool(body.get("can_access")),
            operations=frozenset(str(p) for p in body.get("permissions") or ()),
            roles=tuple(str(r) for r in body.get("roles") or ()),
            menus=tuple(body.get("menus") or ()),
        )


@dataclass(frozen=True)
class Accessible:
    items: Mapping[str, str] = field(default_factory=dict)
    type_level: str = Level.NONE.name


@dataclass(frozen=True)
class Grant:
    level: str
    subject_type: str
    subject_id: str
    include_sub: bool = False

    @classmethod
    def user(cls, level: str, uid: str) -> Grant:
        return cls(level, "user", uid)

    def as_json(self) -> dict[str, Any]:
        return {
            "permission": self.level,
            "subject_type": self.subject_type.upper(),
            "subject_id": self.subject_id,
            "include_sub": self.include_sub,
        }


def _uuid(raw: Any) -> UUID | None:
    try:
        return UUID(str(raw)) if raw else None
    except ValueError:
        return None
