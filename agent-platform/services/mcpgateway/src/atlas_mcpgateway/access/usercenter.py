from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from typing import Protocol
from uuid import UUID

import httpx
from atlas_ucclient import (
    AuthzSnapshot,
    CreatedDigital,
    DigitalGrants,
    Fault,
    Grant,
    GrantInfo,
    Snapshots,
    UserCenterClient,
    UserCenterFault,
    UserDetail,
    UserInfo,
)

from ..db.models import ALL_TOOLS, DATA_SERVER, DATA_TOOL
from ..errors import Conflict, Forbidden, Invalid, NotFound, Unauthorized, Unavailable
from ..i18n import t
from .identity import outbound_headers
from .key_access import KeyAccess

__all__ = [
    "DATA_SERVER",
    "DATA_TOOL",
    "AclEntry",
    "NewObject",
    "UserCenter",
    "UserCenterGateway",
    "tool_data_id",
    "tools_by_service",
]


def tool_data_id(service: str, tool: str) -> str:
    return f"{service}/{tool}"


def tools_by_service(servers: Iterable[str], tool_ids: Iterable[str]) -> dict[str, set[str]]:
    held: dict[str, set[str]] = defaultdict(set)
    for service in servers:
        held[service].add(ALL_TOOLS)
    for data_id in tool_ids:
        service, _, tool = data_id.partition("/")
        if tool:
            held[service].add(tool)
    return dict(held)


@dataclass(frozen=True)
class AclEntry:
    id: str
    level: str
    subject_type: str
    subject_id: str
    subject_name: str = ""


@dataclass(frozen=True)
class NewObject:
    data_id: str
    name: str
    owners: tuple[str, ...]
    readers: tuple[str, ...] = ()


class UserCenter(Protocol):
    async def key_access(self, subjects: Collection[str]) -> dict[str, KeyAccess]: ...

    async def owned(self, user: str) -> tuple[frozenset[str], bool]: ...

    async def authz(self, uid: str, tenant: UUID) -> AuthzSnapshot: ...

    async def register(self, data_code: str, objects: Sequence[NewObject]) -> None: ...

    async def rename(self, data_code: str, data_id: str, name: str) -> None: ...

    async def drop(self, data_code: str, data_ids: Collection[str]) -> None: ...

    async def acl(self, data_code: str, data_ids: Collection[str]) -> dict[str, list[AclEntry]]: ...

    async def grant(
        self,
        data_code: str,
        data_ids: Collection[str],
        operator: str,
        *,
        level: str,
        users: Sequence[str],
    ) -> None: ...

    async def revoke(self, acl_ids: Collection[str], operator: str) -> None: ...

    async def user(self, uid: str) -> UserDetail | None: ...

    async def search_users(self, q: str) -> list[UserInfo]: ...

    async def user_by_account(self, account: str) -> UserDetail | None: ...

    async def users(self, uids: Collection[str]) -> dict[str, UserInfo]: ...

    async def stand_ins(self) -> list[CreatedDigital]: ...

    async def stand_in_grants(self, uids: Collection[str]) -> dict[str, DigitalGrants]: ...

    async def retire_stand_in(self, uid: str) -> bool: ...


def _acl_entry(row: GrantInfo) -> AclEntry:
    subject = row["subject"]
    return AclEntry(
        id=row["id"],
        level=row["permission"],
        subject_type=subject["type"],
        subject_id=subject["id"],
        subject_name=subject["name"],
    )


_ERRORS = {
    Fault.APP_NOT_ENABLED: Forbidden,
    Fault.NOT_OWNER: Forbidden,
    Fault.LAST_OWNER: Conflict,
    Fault.NOT_FOUND: NotFound,
}


def _error(fault: UserCenterFault) -> Exception:
    if fault.kind is Fault.UNAVAILABLE:
        return Unavailable(fault.message, code="AUTHZ_UNAVAILABLE")
    return _ERRORS.get(fault.kind, Invalid)(fault.message, code=fault.code or None)


class UserCenterGateway:
    def __init__(
        self,
        base_url: str,
        *,
        snapshot_ttl_s: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = UserCenterClient(
            base_url,
            app_name="MCP 网关",
            identity=outbound_headers,
            to_error=_error,
            transport=transport,
        )
        self._snapshots = Snapshots(snapshot_ttl_s)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def key_access(self, subjects: Collection[str]) -> dict[str, KeyAccess]:
        found = await self._client.accessible((DATA_SERVER, DATA_TOOL), subjects)
        return {
            uid: KeyAccess.of(tools_by_service(codes[DATA_SERVER].items, codes[DATA_TOOL].items))
            for uid, codes in found.items()
        }

    async def owned(self, user: str) -> tuple[frozenset[str], bool]:
        mine = await self._client.accessible_by(DATA_SERVER, user, min_level="OWNER")
        return frozenset(mine.items), mine.type_level == "OWNER"

    async def authz(self, uid: str, tenant: UUID) -> AuthzSnapshot:
        try:
            snap = await self._snapshots.of(self._client, uid, tenant)
        except NotFound as exc:
            raise Unauthorized(t("common.signInFirst")) from exc
        if snap.disabled:
            raise Unauthorized(t("common.accountDisabled"))
        return snap

    async def register(self, data_code: str, objects: Sequence[NewObject]) -> None:
        try:
            await self._client.write(
                data_code,
                {
                    o.data_id: [
                        *(Grant.user("OWNER", u) for u in o.owners),
                        *(Grant.user("READ", u) for u in o.readers),
                    ]
                    for o in objects
                },
                names={o.data_id: o.name or o.data_id for o in objects},
            )
        except Forbidden as exc:
            if exc.code != "OWNER_REQUIRED":
                raise
            raise Conflict(
                t(
                    "userCenter.registered",
                    data_code=data_code,
                    data_id=[o.data_id for o in objects],
                ),
                code="UC_REGISTERED",
            ) from exc

    async def rename(self, data_code: str, data_id: str, name: str) -> None:
        await self._client.rename(data_code, data_id, name)

    async def drop(self, data_code: str, data_ids: Collection[str]) -> None:
        await self._client.drop(data_code, data_ids)

    async def acl(self, data_code: str, data_ids: Collection[str]) -> dict[str, list[AclEntry]]:
        found = await self._client.acl(data_code, data_ids)
        return {i: [_acl_entry(row) for row in rows] for i, rows in found.items()}

    async def grant(
        self,
        data_code: str,
        data_ids: Collection[str],
        operator: str,
        *,
        level: str,
        users: Sequence[str],
    ) -> None:
        if users:
            grants = [Grant.user(level, u) for u in users]
            await self._client.write(data_code, dict.fromkeys(data_ids, grants), operator=operator)

    async def revoke(self, acl_ids: Collection[str], operator: str) -> None:
        await self._client.revoke_many(acl_ids, operator)

    async def user(self, uid: str) -> UserDetail | None:
        return await self._client.user(uid)

    async def search_users(self, q: str) -> list[UserInfo]:
        return await self._client.search_users(q)

    async def user_by_account(self, account: str) -> UserDetail | None:
        return await self._client.user_by_account(account)

    async def users(self, uids: Collection[str]) -> dict[str, UserInfo]:
        return await self._client.users(uids)

    async def stand_ins(self) -> list[CreatedDigital]:
        return await self._client.created_digital_employees()

    async def stand_in_grants(self, uids: Collection[str]) -> dict[str, DigitalGrants]:
        return await self._client.granted_to_digital_employees(uids)

    async def retire_stand_in(self, uid: str) -> bool:
        return await self._client.retire_digital_employee(uid)
