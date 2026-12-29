from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import httpx
from atlas_servicekit import ErrorBody, internal_client

from ..i18n import t

__all__ = ["CodeRepoClient", "CodeRepoFailed", "GitSubject", "GitTenant", "PlatformGitOff"]

_CALLER = "usercenter"
_TIMEOUT_S = 60.0


class CodeRepoFailed(Exception):
    pass


class PlatformGitOff(CodeRepoFailed):
    pass


@dataclass(frozen=True)
class GitTenant:
    uuid: UUID
    code: str
    name: str


@dataclass(frozen=True)
class GitSubject:
    uuid: UUID
    account: str
    name: str
    active: bool


class CodeRepoClient:
    def __init__(self, base_url: str, *, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._base_url = base_url.rstrip("/")
        self._transport = transport

    async def sync(self, tenant: GitTenant, subjects: Sequence[GitSubject]) -> dict[UUID, str]:
        body: dict[str, Any] = {
            "tenant_code": tenant.code,
            "tenant_name": tenant.name,
            "subjects": [
                {"uid": str(s.uuid), "account": s.account, "name": s.name, "active": s.active}
                for s in subjects
            ],
        }
        headers = {"X-Caller-App": _CALLER, "X-Tenant-Id": str(tenant.uuid)}
        try:
            async with internal_client(
                "coderepo", timeout=_TIMEOUT_S, transport=self._transport
            ) as client:
                r = await client.post(
                    f"{self._base_url}/internal/v1/git-accounts/sync", json=body, headers=headers
                )
        except httpx.HTTPError as exc:
            raise CodeRepoFailed(t("git.unreachable", name=type(exc).__name__)) from exc
        if r.status_code >= 400:
            said = ErrorBody.read(r)
            if said.code == "PLATFORM_GIT_OFF":
                raise PlatformGitOff(said.message)
            raise CodeRepoFailed(
                t(
                    "git.returned",
                    status_code=r.status_code,
                    said_code=said.code,
                    message=said.message,
                )
            )
        return {
            UUID(x["uid"]): (x.get("reason") or t("git.noReason"))
            if x["outcome"] == "failed"
            else ""
            for x in r.json()
        }
