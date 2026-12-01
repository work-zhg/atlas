"""CryptoService：加密、解密、换新、数据密钥（c4-model/kms/code-crypto.html）。

调用前入口已经认过调用方、查过授权（授权按 key_uuid，所以入口先按编码取到密钥再交进来）。
加解密只读密钥、不改：「这把密钥能不能用、主版本是几、这个版本还能不能解」每次查库，停用、待销毁、
已销毁立刻在所有副本生效。明文只在一次请求的内存里。

失败一律抛 CryptoFailure：对外的错误码 + 进审计的内部原因（解不开不分原因，免得试探的人一点点猜）。
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from ..keys import Key, KeyVersion
from ..material import MaterialVault
from .ciphertext import AeadCipher, Ciphertext, OpenFailed

__all__ = ["CryptoFailure", "CryptoService", "DataKey", "Sealed"]


class CryptoFailure(Exception):
    """code：对外的错误码（errors.py）；reason：进审计的内部原因。"""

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


_DECRYPT_FAILED = "解不开：密文不对（被改过、截断了，或不是 KMS 的密文）"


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
            raise CryptoFailure("KEY_DISABLED", "key_disabled", f"密钥 {key.code} 已停用")

    async def _seal(self, key: Key, plain: bytes) -> Sealed:
        primary = key.primary()
        material = await self.vault.material(key.key_uuid, primary.version)
        head = Ciphertext(key.code, primary.version, b"")
        body = AeadCipher.seal(material, plain, head.header())
        return Sealed(Ciphertext(key.code, primary.version, body), primary.version)

    def _readable(self, key: Key, ct: Ciphertext) -> KeyVersion:
        v = key.version(ct.version)
        if v is None:
            # 版本号比任何版本都大：密文头被改过
            raise CryptoFailure(
                "DECRYPT_FAILED", "version_not_found", _DECRYPT_FAILED, version=ct.version
            )
        if not v.can_decrypt():
            raise CryptoFailure(
                "VERSION_UNUSABLE",
                f"version_{v.state}",
                f"{key.code} 的 v{v.version} {_STATE_TEXT[v.state]}，不能再用",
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
                f"明文超过 {self.max_plaintext // 1024} KB：改用数据密钥（seal / open）",
            )
        return await self._seal(key, plaintext)

    async def decrypt(self, key: Key, ct: Ciphertext) -> bytes:
        self._usable_key(key)
        return await self._open(key, ct)

    async def rewrap(self, key: Key, ct: Ciphertext) -> tuple[Sealed, bool]:
        """旧版本的密文改用主版本重新加密；明文只在这个方法里。已是主版本的原样返回（False）。"""
        self._usable_key(key)
        if ct.version == key.primary_version:
            await self._open(key, ct)  # 也要校验：换新接口不能拿来「原样回显」一条被改过的密文
            return Sealed(ct, ct.version), False
        plain = await self._open(key, ct)
        return await self._seal(key, plain), True

    async def data_key(self, key: Key) -> DataKey:
        """一次性 32 字节数据密钥：明文和用主版本加密后的密文一起返回，KMS 不存它。"""
        self._usable_key(key)
        plain = os.urandom(32)
        sealed = await self._seal(key, plain)
        return DataKey(plain, sealed.ciphertext)


_STATE_TEXT = {
    "disabled": "已停用",
    "pending_destroy": "待销毁",
    "destroyed": "已销毁",
}
