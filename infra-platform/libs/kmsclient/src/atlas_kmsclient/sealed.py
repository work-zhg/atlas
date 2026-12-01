"""SealedBlob：超过 32 KB 的数据在应用本地加密后的样子（c4-model/kms/design-kms.html 原理 8）。

    KMS1 | 2 字节长度 | 数据密钥的密文（kms:v1:… 一行）| 随机数 12 字节 | 数据密文 | 校验码 16 字节

本地加密的附加数据是「KMS1 + 数据密钥的密文」：把数据和它的那把数据密钥绑在一起，换一把就解不开。
数据密钥的明文用完就丢，不出现在这里。
"""

from __future__ import annotations

from dataclasses import dataclass

__all__ = ["SealedBlob"]

_MAGIC = b"KMS1"


@dataclass(frozen=True)
class SealedBlob:
    key_ciphertext: str
    nonce: bytes
    #: 数据密文 + 校验码
    body: bytes

    def aad(self) -> bytes:
        return _MAGIC + self.key_ciphertext.encode("ascii")

    def to_bytes(self) -> bytes:
        kc = self.key_ciphertext.encode("ascii")
        return _MAGIC + len(kc).to_bytes(2, "big") + kc + self.nonce + self.body

    @classmethod
    def from_bytes(cls, raw: bytes) -> SealedBlob:
        if raw[:4] != _MAGIC or len(raw) < 6:
            raise ValueError("不是 seal 出来的数据")
        n = int.from_bytes(raw[4:6], "big")
        kc = raw[6 : 6 + n]
        rest = raw[6 + n :]
        if len(kc) != n or len(rest) < 12 + 16:
            raise ValueError("seal 出来的数据不完整")
        return cls(kc.decode("ascii"), rest[:12], rest[12:])
