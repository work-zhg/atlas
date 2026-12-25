from __future__ import annotations

from collections.abc import Sequence
from functools import lru_cache
from typing import TYPE_CHECKING
from uuid import UUID

from atlas_kmsclient import KmsClient, KmsError, RewrapJob
from atlas_tenancy import TenantSweep
from pydantic import SecretStr
from sqlalchemy import select

from .db.models import Credential, SandboxInstance
from .outbound import outbound_headers
from .settings import get_settings

if TYPE_CHECKING:
    from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

__all__ = [
    "CREDENTIAL_KEY",
    "SANDBOX_TOKEN_KEY",
    "SETUP_SECRET_KEY",
    "get_kms",
    "migrate_sandbox_tokens",
    "rewrap_credentials",
    "rewrap_sandbox_tokens",
]

SANDBOX_TOKEN_KEY = "atlas.sandbox-token"
CREDENTIAL_KEY = "atlas.credential"
SETUP_SECRET_KEY = "atlas.setup-secret"
_LEGACY_SSH_KEY = "atlas.ssh-key"


@lru_cache
def get_kms() -> KmsClient:
    settings = get_settings()
    return KmsClient.http(settings.kms_url, caller=settings.uc_app_code, headers=outbound_headers)


async def migrate_sandbox_tokens(
    kms: KmsClient, sessionmaker: async_sessionmaker[AsyncSession]
) -> tuple[int, int]:
    async def fetch() -> list[tuple[UUID, UUID]]:
        async with sessionmaker() as session:
            rows = await session.execute(
                select(SandboxInstance.sandbox_uuid, SandboxInstance.tenant_uuid).where(
                    SandboxInstance.access_token_kms.is_(None)
                )
            )
            return list(rows.tuples())

    async def move(sandbox_uuid: UUID) -> None:
        async with sessionmaker() as session:
            row = await session.scalar(
                select(SandboxInstance)
                .where(SandboxInstance.sandbox_uuid == sandbox_uuid)
                .with_for_update()
            )
            if row is None or row.access_token_kms:
                return
            if (access := row.legacy_access_token) is not None:
                row.access_token_kms = await kms.encrypt(SANDBOX_TOKEN_KEY, access)
            if not row.service_token_kms and (service := row.legacy_service_token) is not None:
                row.service_token_kms = await kms.encrypt(SANDBOX_TOKEN_KEY, service)
            await session.commit()

    return await TenantSweep.each(fetch, move)


async def rewrap_sandbox_tokens(
    kms: KmsClient, sessionmaker: async_sessionmaker[AsyncSession]
) -> int:
    job = RewrapJob(kms)
    changed = 0

    async def fetch() -> list[tuple[UUID, UUID]]:
        async with sessionmaker() as session:
            stmt = select(SandboxInstance.tenant_uuid).distinct()
            return [(t, t) for t in await session.scalars(stmt)]

    async def handle(_: UUID) -> None:
        nonlocal changed
        async with sessionmaker() as session:
            rows = {r.sandbox_uuid: r for r in await session.scalars(select(SandboxInstance))}

            def save_access(uuid: UUID, ciphertext: str) -> None:
                rows[uuid].access_token_kms = ciphertext

            def save_service(uuid: UUID, ciphertext: str) -> None:
                rows[uuid].service_token_kms = ciphertext

            changed += await job.run(
                [(u, r.access_token_kms or "") for u, r in rows.items()], save_access
            )
            changed += await job.run(
                [(u, r.service_token_kms or "") for u, r in rows.items()], save_service
            )
            await session.commit()

    await TenantSweep.each(fetch, handle)
    return changed


async def rewrap_credentials(kms: KmsClient, sessionmaker: async_sessionmaker[AsyncSession]) -> int:
    job = RewrapJob(kms)
    changed = 0

    async def fetch() -> list[tuple[UUID, UUID]]:
        async with sessionmaker() as session:
            stmt = select(Credential.tenant_uuid).distinct()
            return [(t, t) for t in await session.scalars(stmt)]

    async def handle(_: UUID) -> None:
        nonlocal changed
        async with sessionmaker() as session:
            rows = {
                r.credential_uuid: r
                for r in await session.scalars(
                    select(Credential).where(Credential.sealed.is_not(None))
                )
            }
            changed += await _off_legacy_key(kms, list(rows.values()))

            def save(uuid: UUID, ciphertext: str) -> None:
                rows[uuid].sealed = ciphertext

            changed += await job.run([(u, r.sealed or "") for u, r in rows.items()], save)
            await session.commit()

    await TenantSweep.each(fetch, handle)
    return changed


async def _off_legacy_key(kms: KmsClient, rows: Sequence[Credential]) -> int:
    legacy = [r for r in rows if r.sealed and _code_of(r.sealed) == _LEGACY_SSH_KEY]
    opened = await kms.decrypt_many([r.sealed for r in legacy if r.sealed])
    plain: list[SecretStr] = []
    for row in legacy:
        secret = opened[row.sealed or ""]
        if isinstance(secret, KmsError):
            raise secret
        plain.append(secret)
    for row, sealed in zip(legacy, await kms.encrypt_many(CREDENTIAL_KEY, plain), strict=True):
        row.sealed = sealed
    return len(legacy)


def _code_of(ciphertext: str) -> str:
    parts = ciphertext.split(":")
    return parts[2] if len(parts) == 5 else ""
