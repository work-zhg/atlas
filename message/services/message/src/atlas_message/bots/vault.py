from __future__ import annotations

import json
from collections.abc import Iterable

from atlas_kmsclient import KmsClient, KmsError

from ..channels import Credential
from ..errors import Unavailable
from ..i18n import t
from .model import Bot

__all__ = ["CredentialVault"]


class CredentialVault:
    def __init__(self, kms: KmsClient, key: str) -> None:
        self._kms = kms
        self._key = key

    async def seal(self, credential: Credential) -> str:
        try:
            return await self._kms.encrypt(self._key, json.dumps(dict(credential)))
        except KmsError as exc:
            raise Unavailable("KMS_UNAVAILABLE", t("bot.kmsUnavailable")) from exc

    async def open_many(self, ciphertexts: Iterable[str]) -> dict[str, Credential]:
        found = await self._kms.decrypt_many(ciphertexts)
        return {
            sealed: json.loads(plain.get_secret_value())
            for sealed, plain in found.items()
            if not isinstance(plain, KmsError)
        }

    async def open(self, bot: Bot) -> Credential | None:
        return (await self.open_many([bot.credential_kms])).get(bot.credential_kms)
