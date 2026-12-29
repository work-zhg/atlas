from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

import httpx
from atlas_servicekit import ErrorBody, internal_client
from pydantic import SecretStr

from ...errors import AppError, DependencyUnavailable
from ...i18n import t
from ...outbound import outbound_headers
from ..sites.values import GitToken, RepoInstance

__all__ = [
    "CodeRepoClient",
    "CodeRepoRejected",
    "CodeRepoUnavailable",
    "RemoteKey",
    "RepoAccount",
    "RepoInstance",
]

logger = logging.getLogger(__name__)


class CodeRepoUnavailable(DependencyUnavailable):
    code = "CODEREPO_UNAVAILABLE"


class CodeRepoRejected(AppError):
    code = "CODEREPO_REJECTED"

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message, code=code)
        self.status_code = 400 if status == 422 else status


type RepoAccountState = Literal["linked", "invited"]


@dataclass(frozen=True)
class RepoAccount:
    account_uuid: str
    instance_id: str
    instance_name: str
    username: str
    state: RepoAccountState
    created_by_platform: bool
    external: bool | None


@dataclass(frozen=True)
class RemoteKey:
    remote_key_id: str
    title: str
    fingerprint: str | None


def _account(a: dict[str, Any]) -> RepoAccount:
    return RepoAccount(
        account_uuid=str(a["account_uuid"]),
        instance_id=str(a["instance_id"]),
        instance_name=str(a.get("instance_name") or ""),
        username=str(a.get("username") or ""),
        state=a["state"],
        created_by_platform=bool(a.get("created_by_platform")),
        external=a.get("external"),
    )


class CodeRepoClient:
    default_transport: httpx.AsyncBaseTransport | None = None

    def __init__(
        self,
        base_url: str,
        *,
        timeout_s: float = 15.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._timeout = timeout_s
        self._transport = transport or CodeRepoClient.default_transport

    async def _call(
        self, method: str, path: str, *, json: Any = None, params: dict[str, Any] | None = None
    ) -> Any:
        try:
            async with internal_client(
                "coderepo", timeout=self._timeout, transport=self._transport
            ) as client:
                r = await client.request(
                    method,
                    f"{self.base_url}/internal/v1{path}",
                    json=json,
                    params=params,
                    headers=outbound_headers(),
                )
        except httpx.HTTPError as exc:
            logger.warning("代码仓库不可达：%s %s：%s", method, path, exc)
            raise CodeRepoUnavailable(t("repo.unreachable")) from exc
        if r.status_code >= 500:
            raise CodeRepoUnavailable(t("repo.unavailable"))
        if r.status_code >= 400:
            said = ErrorBody.read(r)
            raise CodeRepoRejected(r.status_code, said.code, said.message)
        if r.status_code == 204 or not r.content:
            return None
        return r.json()

    async def instances(self) -> list[RepoInstance]:
        rows = await self._call("GET", "/instances")
        return [
            RepoInstance(
                instance_id=str(i["instance_id"]),
                name=str(i.get("name") or ""),
                kind=str(i.get("kind") or ""),
                base_url=str(i.get("base_url") or ""),
                ssh_endpoint=i.get("ssh_endpoint"),
                can_create=bool(i.get("can_create")),
                can_manage_keys=bool(i.get("can_manage_keys")),
                healthy=bool(i.get("healthy")),
            )
            for i in rows or []
        ]

    async def accounts(self, subject: UUID) -> list[RepoAccount]:
        return [_account(a) for a in await self._call("GET", f"/subjects/{subject}/accounts") or []]

    async def create_account(
        self, subject: UUID, instance_id: str, username: str | None = None
    ) -> RepoAccount:
        body = await self._call(
            "POST",
            f"/subjects/{subject}/accounts",
            json={"instance_id": instance_id, "username": username or None},
        )
        return _account(body)

    async def git_tokens(self, subject: UUID) -> list[GitToken]:
        return [
            GitToken(
                instance_id=str(t["instance_id"]),
                base_url=str(t["base_url"]),
                path_prefix=str(t["path_prefix"]),
                username=str(t["username"]),
                token=SecretStr(str(t["token"])),
            )
            for t in await self._call("GET", f"/subjects/{subject}/git-tokens") or []
        ]

    async def add_key(
        self, subject: UUID, instance_id: str, public_key: str, title: str
    ) -> RemoteKey:
        body = await self._call(
            "POST",
            f"/subjects/{subject}/keys",
            json={"instance_id": instance_id, "public_key": public_key, "title": title},
        )
        return RemoteKey(
            remote_key_id=str(body["remote_key_id"]),
            title=str(body.get("title") or title),
            fingerprint=body.get("fingerprint"),
        )

    async def delete_key(self, subject: UUID, instance_id: str, remote_key_id: str) -> None:
        await self._call(
            "DELETE",
            f"/subjects/{subject}/keys/{remote_key_id}",
            params={"instance_id": instance_id},
        )
