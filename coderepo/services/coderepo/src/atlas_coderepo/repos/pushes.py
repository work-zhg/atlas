from __future__ import annotations

import hashlib
import hmac
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from uuid import UUID

import httpx
from atlas_lifecycle import Background
from atlas_servicekit import internal_client
from atlas_tenancy import TenantScope, tenant_headers
from pydantic import SecretStr
from sqlalchemy.ext.asyncio import AsyncSession

from ..errors import CodeRepoError
from ..instances import FileHost
from .model import ManagedRepo
from .repository import RepoRepository

__all__ = ["PushHook", "Pushes"]

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class PushHook:
    url: str
    secret: str


class Pushes:
    def __init__(
        self,
        *,
        callback_url: str,
        key: SecretStr | None,
        targets: Mapping[str, str],
        caller: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._callback = callback_url.strip().rstrip("/")
        self._key = key.get_secret_value().encode() if key else b""
        self._targets = targets
        self._caller = caller
        self._http = internal_client("push-target", timeout=5.0, transport=transport)
        self._background = Background()

    async def aclose(self) -> None:
        await self._background.settle()
        await self._http.aclose()

    async def settle(self) -> None:
        await self._background.settle()

    def _secret(self, tenant: UUID, repo_uuid: UUID) -> str:
        return hmac.new(self._key, f"{tenant}/{repo_uuid}".encode(), hashlib.sha256).hexdigest()

    def hook(self, row: ManagedRepo) -> PushHook | None:
        if not self._callback or not self._key or row.app not in self._targets:
            return None
        tenant = TenantScope.require()
        return PushHook(
            f"{self._callback}/hooks/v1/{tenant}/{row.repo_uuid}",
            self._secret(tenant, row.repo_uuid),
        )

    async def subscribe(self, host: FileHost, row: ManagedRepo) -> None:
        hook = self.hook(row)
        if hook is None:
            return
        try:
            await host.notify_pushes(row.path, hook.url, hook.secret)
        except CodeRepoError as exc:
            logger.warning("%s 没登记上推送通知，对方要自己来问：%s", row.path, exc.message)

    def signed(self, tenant: UUID, repo_uuid: UUID, body: bytes, signature: str) -> bool:
        if not self._key:
            return False
        secret = self._secret(tenant, repo_uuid).encode()
        want = hmac.new(secret, body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(want.encode(), signature.encode())

    async def forward(self, session: AsyncSession, repo_uuid: UUID, commit: str) -> None:
        row = await RepoRepository(session).by_uuid(repo_uuid)
        target = self._targets.get(row.app) if row is not None else None
        if row is not None and target is not None:
            work = self._tell(target, row.app_key, commit)
            self._background.spawn(work, name="转发推送通知")

    async def _tell(self, target: str, key: str, commit: str) -> None:
        headers = {"X-Caller-App": self._caller, **tenant_headers()}
        try:
            r = await self._http.post(target, json={"key": key, "commit": commit}, headers=headers)
            r.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("推送通知没有转到 %s，等它自己来问：%r", target, exc)
