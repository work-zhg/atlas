"""沙箱令牌、智能体凭据交 KMS 加解密（c4-model/kms/design-kms.html 接入 4）。

    密钥                  存什么                                   调用方
    atlas.sandbox-token   沙箱的 execd 令牌、bridge 这类服务的令牌    atlas：加密、解密、换新
    atlas.credential      智能体凭据的原文（credentials/store）       atlas：加密、解密、换新
    atlas.setup-secret    新租户初始化里替企业登记的 MCP 服务的        atlas：加密、解密、换新
                          上游密钥（ops/setup.py，存在系统参数里的是密文）
    atlas.ssh-key         旧：凭据第一版的 SSH 私钥。只解密，维护任务换成 atlas.credential 的，
                          下个版本删掉

    get_kms()   进程里一份 KmsClient：明文按密文缓存 5 分钟，KMS 不可用时用旧值。各处装配的组件
                （一段 run、一次维护、一个请求各装一份）共用它，缓存才不白建
    migrate_sandbox_tokens   命令行 kms-migrate：存量沙箱的令牌从旧列（明文）搬到新列
    rewrap_sandbox_tokens    维护者每天跑：KMS 轮换后把旧版本的密文换新
    rewrap_credentials       同上，智能体凭据；顺带把旧密钥 atlas.ssh-key 的密文换成
                             atlas.credential 的

★ 透传出站身份（X-Tenant-Id、X-Uid）：只进 KMS 的审计，不影响授权。
★ 测试里换成客户端库的 LocalKms（conftest 替换 get_kms），不连 KMS。
"""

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

#: KMS 里的密钥编码：一个用途一把
SANDBOX_TOKEN_KEY = "atlas.sandbox-token"
CREDENTIAL_KEY = "atlas.credential"
SETUP_SECRET_KEY = "atlas.setup-secret"
#: 凭据第一版的 SSH 私钥用的密钥：只解密
_LEGACY_SSH_KEY = "atlas.ssh-key"


@lru_cache
def get_kms() -> KmsClient:
    settings = get_settings()
    return KmsClient.http(settings.kms_url, caller=settings.uc_app_code, headers=outbound_headers)


async def migrate_sandbox_tokens(
    kms: KmsClient, sessionmaker: async_sessionmaker[AsyncSession]
) -> tuple[int, int]:
    """旧列 → 新列：存量沙箱的两个令牌逐行交 KMS 加密，写进 KMS 密文的新列。→ (成功, 失败)

    只做新列还空着的行，可以重复跑、中途停了接着跑；旧列先留着，下个版本删。
    """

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
    """KMS 轮换以后，把旧版本加密的令牌换成主版本的（明文不出 KMS）。→ 换了几条。"""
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
    """KMS 轮换以后，把旧版本加密的凭据原文换成主版本的（明文不出 KMS）；旧密钥 atlas.ssh-key 的
    密文解开后用 atlas.credential 重新加密。→ 换了几条。"""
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
    """旧密钥 atlas.ssh-key 的密文改用 atlas.credential 加密。解不开的抛：换新整个重来。"""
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
    """密文 kms:v1:<编码>:<版本>:<正文> 里的密钥编码。"""
    parts = ciphertext.split(":")
    return parts[2] if len(parts) == 5 else ""
