from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from .access import AccessControl
from .audit import AuditLog
from .crypto import CryptoService
from .db.session import get_sessionmaker
from .keys import KeyLifecycle, KeyRepository, RotationPolicy
from .material import FileRootKeyring, MaterialCache, MaterialVault, RootKeyring
from .settings import KmsSettings

__all__ = ["Kms"]


@dataclass
class Kms:
    settings: KmsSettings
    keyring: RootKeyring
    materials: MaterialCache
    sessions: async_sessionmaker[AsyncSession]

    @classmethod
    def build(
        cls,
        settings: KmsSettings,
        *,
        keyring: RootKeyring | None = None,
        sessions: async_sessionmaker[AsyncSession] | None = None,
    ) -> Kms:
        return cls(
            settings=settings,
            keyring=keyring or FileRootKeyring(settings.root_keys_file),
            materials=MaterialCache(),
            sessions=sessions or get_sessionmaker(),
        )

    @property
    def policy(self) -> RotationPolicy:
        return RotationPolicy(self.settings.rotation_days)

    def vault(self, session: AsyncSession) -> MaterialVault:
        return MaterialVault(session, self.keyring, self.materials)

    def keys(self, session: AsyncSession) -> KeyRepository:
        return KeyRepository(session)

    def lifecycle(self, session: AsyncSession) -> KeyLifecycle:
        s = self.settings
        return KeyLifecycle(
            session,
            self.vault(session),
            self.policy,
            destroy_days=(s.destroy_min_days, s.destroy_max_days),
        )

    def crypto(self, session: AsyncSession) -> CryptoService:
        return CryptoService(self.vault(session), max_plaintext=self.settings.max_plaintext)

    def access(self, session: AsyncSession) -> AccessControl:
        return AccessControl(session)

    def audit(self, session: AsyncSession) -> AuditLog:
        return AuditLog(session)
