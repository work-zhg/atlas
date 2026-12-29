from __future__ import annotations

import logging
from dataclasses import dataclass, field

from atlas_base import said
from atlas_kmsclient import KmsClient, KmsError, KmsErrorKind

from .auth import outbound_headers
from .crypto import SecretCipher
from .db.models import GwAccount, GwApiKey
from .errors import Unavailable
from .i18n import t
from .settings import GatewaySettings
from .shared.kernel import PlainSecret, Secret, SecretUnavailable

__all__ = ["ACCOUNT_KEY", "CLIENT_KEY", "KmsSecret", "ModelSecrets", "kms_client"]

logger = logging.getLogger(__name__)

ACCOUNT_KEY = "model.account"
CLIENT_KEY = "model.client-key"


def kms_client(settings: GatewaySettings, *, caller: str) -> KmsClient:
    return KmsClient.http(settings.kms_url, caller=caller, headers=outbound_headers)


@dataclass(frozen=True, eq=False)
class KmsSecret:
    kms: KmsClient = field(repr=False)
    ciphertext: str = field(repr=False)

    async def reveal(self) -> str:
        try:
            return (await self.kms.decrypt(self.ciphertext)).get_secret_value()
        except KmsError as exc:
            raise SecretUnavailable(t("secret.unreadable", reason=said(exc))) from exc


class ModelSecrets:
    def __init__(self, kms: KmsClient, legacy: SecretCipher | None = None) -> None:
        self.kms = kms
        self.legacy = legacy or SecretCipher([])

    @classmethod
    def connect(cls, settings: GatewaySettings, *, caller: str) -> ModelSecrets:
        return cls(kms_client(settings, caller=caller), SecretCipher(settings.master_keys()))

    async def aclose(self) -> None:
        await self.kms.aclose()

    async def seal_account(self, secret: str) -> str:
        return await self._encrypt(ACCOUNT_KEY, secret)

    def account(self, row: GwAccount) -> Secret:
        if row.secret_kms:
            return KmsSecret(self.kms, row.secret_kms)
        if row.secret_cipher:
            return PlainSecret(self.legacy.decrypt(row.secret_cipher))
        return PlainSecret("")

    async def seal_client_key(self, secret: str) -> str:
        return await self._encrypt(CLIENT_KEY, secret)

    async def client_key(self, key: GwApiKey) -> str | None:
        if key.secret_kms:
            try:
                return (await self.kms.decrypt(key.secret_kms)).get_secret_value()
            except KmsError as exc:
                if exc.kind is KmsErrorKind.UNAVAILABLE:
                    raise Unavailable(t("secret.unavailable"), code="KMS_UNAVAILABLE") from exc
                logger.error("客户端 Key %s 的原文解不开：%s", key.uuid, exc)
                return None
        if key.secret:
            return self.legacy_client_key(key.secret)
        return None

    def legacy_client_key(self, stored: str) -> str:
        return self.legacy.decrypt(stored) if stored.startswith("v1:") else stored

    async def _encrypt(self, code: str, secret: str) -> str:
        try:
            return await self.kms.encrypt(code, secret)
        except KmsError as exc:
            if exc.kind is KmsErrorKind.UNAVAILABLE:
                raise Unavailable(t("secret.saveLater"), code="KMS_UNAVAILABLE") from exc
            raise Unavailable(
                t("secret.notEncrypted", reason=said(exc)), code="KMS_REJECTED"
            ) from exc
