from __future__ import annotations

from collections.abc import Sequence

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

from .i18n import t

__all__ = ["CipherError", "SecretCipher"]

_VERSION = "v1"


class CipherError(RuntimeError):
    pass


class SecretCipher:
    def __init__(self, master_keys: Sequence[str]) -> None:
        keys = [k.strip() for k in master_keys if k and k.strip()]
        self._master = MultiFernet([Fernet(k.encode()) for k in keys]) if keys else None

    @property
    def configured(self) -> bool:
        return self._master is not None

    @staticmethod
    def generate_key() -> str:
        return Fernet.generate_key().decode()

    def encrypt(self, secret: str) -> str:
        if self._master is None:
            raise CipherError(t("cipher.cannotSave"))
        dek = Fernet.generate_key()
        wrapped = self._master.encrypt(dek).decode()
        body = Fernet(dek).encrypt(secret.encode()).decode()
        return f"{_VERSION}:{wrapped}:{body}"

    def decrypt(self, token: str) -> str:
        if self._master is None:
            raise CipherError(t("cipher.cannotRead"))
        version, _, rest = token.partition(":")
        wrapped, _, body = rest.partition(":")
        if version != _VERSION or not wrapped or not body:
            raise CipherError(t("cipher.badFormat"))
        try:
            dek = self._master.decrypt(wrapped.encode())
            return Fernet(dek).decrypt(body.encode()).decode()
        except InvalidToken as exc:
            raise CipherError(t("cipher.wrongKey")) from exc

    def rotate(self, token: str) -> str:
        return self.encrypt(self.decrypt(token))
