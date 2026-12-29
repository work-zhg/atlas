from __future__ import annotations

import os
from dataclasses import dataclass

from ..i18n import t
from ..keys import Key, KeyVersion
from ..material import MaterialVault
from .ciphertext import AeadCipher, Ciphertext, OpenFailed

__all__ = ["CryptoFailure", "CryptoService", "DataKey", "Sealed"]


class CryptoFailure(Exception):
    def __init__(
        self,
        code: str,
        reason: str,
        message: str,
        *,
        version: int | None = None,
        state: str | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.reason = reason
        self.message = message
        self.version = version
        self.state = state


_DECRYPT_FAILED = t("crypto.decryptFailed")


@dataclass(frozen=True)
class Sealed:
    ciphertext: Ciphertext
    version: int


@dataclass(frozen=True)
class DataKey:
    plaintext: bytes
    ciphertext: Ciphertext


class CryptoService:
    def __init__(self, vault: MaterialVault, *, max_plaintext: int) -> None:
        self.vault = vault
        self.max_plaintext = max_plaintext

    def _usable_key(self, key: Key) -> None:
        if not key.enabled:
            raise CryptoFailure(
                "KEY_DISABLED", "key_disabled", t("crypto.keyDisabled", key_code=key.code)
            )

    async def _seal(self, key: Key, plain: bytes) -> Sealed:
        primary = key.primary()
        material = await self.vault.material(key.key_uuid, primary.version)
        head = Ciphertext(key.code, primary.version, b"")
        body = AeadCipher.seal(material, plain, head.header())
        return Sealed(Ciphertext(key.code, primary.version, body), primary.version)

    def _readable(self, key: Key, ct: Ciphertext) -> KeyVersion:
        v = key.version(ct.version)
        if v is None:
            raise CryptoFailure(
                "DECRYPT_FAILED", "version_not_found", _DECRYPT_FAILED, version=ct.version
            )
        if not v.can_decrypt():
            raise CryptoFailure(
                "VERSION_UNUSABLE",
                f"version_{v.state}",
                t(
                    "crypto.versionUnusable",
                    key_code=key.code,
                    version=v.version,
                    state_text=_STATE_TEXT[v.state],
                ),
                version=v.version,
                state=v.state,
            )
        return v

    async def _open(self, key: Key, ct: Ciphertext) -> bytes:
        v = self._readable(key, ct)
        material = await self.vault.material(key.key_uuid, v.version)
        try:
            return AeadCipher.open(material, ct.body, ct.header())
        except OpenFailed as exc:
            raise CryptoFailure(
                "DECRYPT_FAILED", "tag_mismatch", _DECRYPT_FAILED, version=ct.version
            ) from exc

    async def encrypt(self, key: Key, plaintext: bytes) -> Sealed:
        self._usable_key(key)
        if len(plaintext) > self.max_plaintext:
            raise CryptoFailure(
                "TOO_LARGE",
                "too_large",
                t("crypto.tooLarge", max_plaintext=self.max_plaintext // 1024),
            )
        return await self._seal(key, plaintext)

    async def decrypt(self, key: Key, ct: Ciphertext) -> bytes:
        self._usable_key(key)
        return await self._open(key, ct)

    async def rewrap(self, key: Key, ct: Ciphertext) -> tuple[Sealed, bool]:
        self._usable_key(key)
        if ct.version == key.primary_version:
            await self._open(key, ct)
            return Sealed(ct, ct.version), False
        plain = await self._open(key, ct)
        return await self._seal(key, plain), True

    async def data_key(self, key: Key) -> DataKey:
        self._usable_key(key)
        plain = os.urandom(32)
        sealed = await self._seal(key, plain)
        return DataKey(plain, sealed.ciphertext)


_STATE_TEXT = {
    "disabled": t("version.disabled"),
    "pending_destroy": t("version.pendingDestroy"),
    "destroyed": t("version.destroyed"),
}
