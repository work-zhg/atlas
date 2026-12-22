"""LocalKms：进程内的 KMS，给应用的测试用（c4-model/kms/code-client.html）。

和 KMS 同样的密文格式（kms:v1:<编码>:<版本>:<正文>）、同样的失败种类，不连网络；
材料是进程内的随机数，
进程退出就没了。第一次用到某个编码时自动建密钥，不用先登记。

    kms = KmsClient(LocalKms())
    ct = await kms.encrypt("mcp.upstream", "token")

测试里要显式换成它：不该依赖一个在跑的 KMS，也不该因为读到 .env 里的地址去连真服务。
"""

from __future__ import annotations

import base64
import os
import re
from collections.abc import Callable, Sequence

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .errors import KmsError, KmsErrorKind

__all__ = ["LocalKms"]

_PREFIX = "kms:v1"
_CODE = re.compile(r"^[a-z][a-z0-9]*([.-][a-z0-9]+)*$")
#: KMS 直接加解密的明文上限；超过的用 seal / open
MAX_PLAINTEXT = 32 * 1024


class LocalKms:
    def __init__(self) -> None:
        #: 编码 → 各版本的材料（下标 0 是 v1）；最后一个是主版本
        self._keys: dict[str, list[bytes]] = {}
        self._disabled: set[tuple[str, int]] = set()
        #: 每次调用记一条（操作，编码；批量的记条数）：测试用它断言缓存命中时没有再问 KMS、
        #: 多条只问一次
        self.calls: list[tuple[str, str]] = []

    # ── 测试控制

    def rotate(self, code: str) -> int:
        """生成新版本当主版本，返回新版本号。旧版本照样能解（换新用）。"""
        versions = self._keys.setdefault(_check_code(code), [])
        versions.append(AESGCM.generate_key(bit_length=256))
        return len(versions)

    def disable(self, code: str, version: int) -> None:
        """停用一个版本：之后用它的解密、换新都被拒（DENIED）。"""
        self._disabled.add((code, version))

    def enable(self, code: str, version: int) -> None:
        self._disabled.discard((code, version))

    # ── KmsApi

    async def encrypt(self, code: str, plaintext: bytes) -> str:
        self.calls.append(("encrypt", code))
        if len(plaintext) > MAX_PLAINTEXT:
            raise KmsError(
                KmsErrorKind.INVALID, "明文超过 32 KB，改用 seal / open", code="TOO_LARGE"
            )
        return self._seal(code, plaintext)

    async def decrypt(self, ciphertext: str) -> bytes:
        code, version, body = _parse(ciphertext)
        self.calls.append(("decrypt", code))
        return self._open(code, version, body)

    async def rewrap(self, ciphertext: str) -> str:
        self.calls.append(("rewrap", _parse(ciphertext)[0]))
        return self._rewrap(ciphertext)

    async def decrypt_many(self, ciphertexts: Sequence[str]) -> list[bytes | KmsError]:
        self.calls.append(("decrypt_many", f"{len(ciphertexts)} 条"))
        return [_attempt(lambda ct: self._open(*_parse(ct)), ct) for ct in ciphertexts]

    async def rewrap_many(self, ciphertexts: Sequence[str]) -> list[str | KmsError]:
        self.calls.append(("rewrap_many", f"{len(ciphertexts)} 条"))
        return [_attempt(self._rewrap, ct) for ct in ciphertexts]

    async def encrypt_many(self, code: str, plaintexts: Sequence[bytes]) -> list[str | KmsError]:
        self.calls.append(("encrypt_many", f"{len(plaintexts)} 条"))
        return [self._seal(code, p) for p in plaintexts]

    async def data_key(self, code: str) -> tuple[bytes, str]:
        self.calls.append(("data_key", code))
        plain = AESGCM.generate_key(bit_length=256)
        return plain, self._seal(code, plain)

    # ── 内部

    def _rewrap(self, ciphertext: str) -> str:
        code, version, body = _parse(ciphertext)
        plain = self._open(code, version, body)
        return ciphertext if version == len(self._keys[code]) else self._seal(code, plain)

    def _seal(self, code: str, plaintext: bytes) -> str:
        versions = self._keys.get(_check_code(code))
        if not versions:
            self.rotate(code)
            versions = self._keys[code]
        version = len(versions)
        header = f"{_PREFIX}:{code}:{version}"
        nonce = os.urandom(12)
        body = nonce + AESGCM(versions[-1]).encrypt(nonce, plaintext, header.encode())
        return f"{header}:{base64.urlsafe_b64encode(body).decode().rstrip('=')}"

    def _open(self, code: str, version: int, body: bytes) -> bytes:
        versions = self._keys.get(code)
        if not versions or not 1 <= version <= len(versions):
            raise KmsError(KmsErrorKind.DECRYPT_FAILED, "解不开", code="DECRYPT_FAILED")
        if (code, version) in self._disabled:
            raise KmsError(
                KmsErrorKind.DENIED, f"{code} 的 v{version} 已停用", code="VERSION_UNUSABLE"
            )
        header = f"{_PREFIX}:{code}:{version}".encode()
        try:
            return AESGCM(versions[version - 1]).decrypt(body[:12], body[12:], header)
        except (InvalidTag, ValueError) as exc:
            raise KmsError(KmsErrorKind.DECRYPT_FAILED, "解不开", code="DECRYPT_FAILED") from exc


def _attempt[T](fn: Callable[[str], T], ciphertext: str) -> T | KmsError:
    try:
        return fn(ciphertext)
    except KmsError as exc:
        return exc


def _check_code(code: str) -> str:
    if not _CODE.match(code or "") or len(code) > 64:
        raise KmsError(KmsErrorKind.INVALID, f"密钥编码格式不对：{code!r}", code="INVALID_KEY_CODE")
    return code


def _parse(ciphertext: str) -> tuple[str, int, bytes]:
    parts = (ciphertext or "").split(":")
    try:
        if len(parts) != 5 or f"{parts[0]}:{parts[1]}" != _PREFIX:
            raise ValueError
        body = base64.urlsafe_b64decode(parts[4] + "=" * (-len(parts[4]) % 4))
        if len(body) < 12 + 16:
            raise ValueError
        return parts[2], int(parts[3]), body
    except ValueError as exc:
        raise KmsError(KmsErrorKind.DECRYPT_FAILED, "解不开", code="DECRYPT_FAILED") from exc
