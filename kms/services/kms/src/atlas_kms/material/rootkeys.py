"""根密钥：包各版本材料用的钥匙（c4-model/kms/code-material.html 的 RootKeyring）。

放在 K8s Secret 里，以只读文件挂进 KMS 的 Pod（别的服务都不挂）。文件一行一把：

    # 第一把是当前的：包新材料用；其余只用来解旧材料
    r2=<32 字节的 base64>
    r1=<32 字节的 base64>

★ 文件里一把都没有、格式不对：KMS 启动失败，不带病运行。
★ 根密钥来源是唯一的扩展点：以后放进云 KMS 或硬件，只加一个 RootKeyring 的实现，再换一次根。
"""

from __future__ import annotations

import base64
import binascii
import os
import re
from pathlib import Path
from typing import Protocol

from atlas_base import AppError
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

__all__ = [
    "FileRootKeyring",
    "RootKey",
    "RootKeyring",
    "RootKeyringError",
    "StaticRootKeyring",
    "new_root_line",
    "parse_root_keys",
]

_ROOT_ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,15}$")


class RootKeyringError(AppError):
    """根密钥文件读不到、格式不对，或者里面没有要用的那一把。要运维处理。"""

    status_code = 500

    def __init__(self, message: str) -> None:
        super().__init__("ROOT_KEYRING", message)


class RootKey:
    """一把根密钥。repr 里没有密钥本身。"""

    def __init__(self, root_id: str, secret: bytes) -> None:
        if len(secret) != 32:
            raise RootKeyringError(f"根密钥 {root_id} 不是 32 字节")
        self.root_id = root_id
        self._aead = AESGCM(secret)

    def __repr__(self) -> str:
        return f"RootKey({self.root_id!r})"

    def wrap(self, plain: bytes, aad: bytes) -> bytes:
        """随机数 12 字节 | 密文 | 校验码 16 字节。"""
        nonce = os.urandom(12)
        return nonce + self._aead.encrypt(nonce, plain, aad)

    def unwrap(self, blob: bytes, aad: bytes) -> bytes:
        try:
            return self._aead.decrypt(blob[:12], blob[12:], aad)
        except (InvalidTag, ValueError) as exc:
            raise RootKeyringError(f"根密钥 {self.root_id} 解不开这份材料") from exc


class RootKeyring(Protocol):
    def current(self) -> RootKey: ...

    def get(self, root_id: str) -> RootKey | None: ...

    def ids(self) -> list[str]: ...


class FileRootKeyring:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self._keys: dict[str, RootKey] = {}
        self.reload()

    def reload(self) -> None:
        try:
            text = self.path.read_text()
        except OSError as exc:
            raise RootKeyringError(f"读不到根密钥文件 {self.path}：{exc}") from exc
        self._keys = parse_root_keys(text, where=str(self.path))

    def current(self) -> RootKey:
        return next(iter(self._keys.values()))

    def get(self, root_id: str) -> RootKey | None:
        return self._keys.get(root_id)

    def ids(self) -> list[str]:
        return list(self._keys)


class StaticRootKeyring(FileRootKeyring):
    """测试、运维命令用：直接给文本，不读文件。"""

    def __init__(self, text: str) -> None:
        self.path = Path("<memory>")
        self._keys = parse_root_keys(text, where="<memory>")

    def reload(self) -> None:
        pass


def parse_root_keys(text: str, *, where: str) -> dict[str, RootKey]:
    keys: dict[str, RootKey] = {}
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        root_id, sep, value = line.partition("=")
        root_id = root_id.strip()
        if not sep or not _ROOT_ID.match(root_id):
            raise RootKeyringError(
                f"{where} 第 {n} 行格式不对：要 <编号>=<base64>，编号小写字母数字"
            )
        if root_id in keys:
            raise RootKeyringError(f"{where} 里根密钥 {root_id} 出现了两次")
        try:
            secret = base64.b64decode(value.strip(), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise RootKeyringError(f"{where} 第 {n} 行不是 base64") from exc
        keys[root_id] = RootKey(root_id, secret)
    if not keys:
        raise RootKeyringError(f"{where} 里一把根密钥都没有")
    return keys


def new_root_line(root_id: str) -> str:
    """生成一把新根密钥（运维加到 Secret 文件最前面）。"""
    if not _ROOT_ID.match(root_id):
        raise RootKeyringError("编号只能用小写字母、数字、连字符，最长 16")
    return f"{root_id}={base64.b64encode(os.urandom(32)).decode()}"
