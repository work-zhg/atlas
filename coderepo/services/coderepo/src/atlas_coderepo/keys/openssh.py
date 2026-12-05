"""OpenSshPublicKey：解析贴进来的文字（c4-model/coderepo/code-keys.html）。

认出类型、正文、备注，算 SHA256 指纹（和 ssh-keygen -lf 一样）；私钥、残缺的、不认识的类型都拒收。
★ 用户常把私钥当公钥贴：一旦传出去就算泄露，认出 PRIVATE KEY 直接拒并说明。
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import struct
from dataclasses import dataclass

from ..errors import Invalid

__all__ = ["OpenSshPublicKey"]

_TYPES = {
    "ssh-ed25519": "ED25519",
    "ssh-rsa": "RSA",
    "ecdsa-sha2-nistp256": "ECDSA 256",
    "ecdsa-sha2-nistp384": "ECDSA 384",
    "ecdsa-sha2-nistp521": "ECDSA 521",
    "sk-ssh-ed25519@openssh.com": "ED25519-SK",
    "sk-ecdsa-sha2-nistp256@openssh.com": "ECDSA-SK",
}
_PRIVATE_MARKERS = ("PRIVATE KEY", "PuTTY-User-Key-File")


def _ssh_strings(blob: bytes) -> list[bytes]:
    """SSH 线格式：一串「4 字节长度 + 内容」。"""
    out: list[bytes] = []
    i = 0
    while i < len(blob):
        if i + 4 > len(blob):
            raise ValueError("截断了")
        (n,) = struct.unpack(">I", blob[i : i + 4])
        i += 4
        if i + n > len(blob):
            raise ValueError("截断了")
        out.append(blob[i : i + n])
        i += n
    return out


@dataclass(frozen=True)
class OpenSshPublicKey:
    type: str
    body: str
    comment: str
    blob: bytes

    @classmethod
    def parse(cls, text: str) -> OpenSshPublicKey:
        raw = (text or "").strip()
        if any(marker in raw for marker in _PRIVATE_MARKERS):
            raise Invalid(
                "PRIVATE_KEY_REJECTED",
                "这是私钥，不是公钥：私钥不能交给任何人。"
                "请贴 .pub 文件里的那一行（ssh-ed25519 AAAA… 开头）",
            )
        if not raw:
            raise Invalid("INVALID_PUBLIC_KEY", "没有贴公钥")
        parts = raw.split()
        if len(parts) < 2:
            raise Invalid("INVALID_PUBLIC_KEY", "公钥格式不对：应该是「类型 正文 备注」一行")
        kind, body, comment = parts[0], parts[1], " ".join(parts[2:])
        if kind not in _TYPES:
            raise Invalid("UNSUPPORTED_KEY_TYPE", f"不认识的公钥类型：{kind}", type=kind)
        try:
            blob = base64.b64decode(body, validate=True)
            fields = _ssh_strings(blob)
        except (binascii.Error, ValueError) as exc:
            raise Invalid("INVALID_PUBLIC_KEY", "公钥正文残缺或被改过") from exc
        if not fields or fields[0].decode(errors="replace") != kind:
            raise Invalid("INVALID_PUBLIC_KEY", "公钥正文和类型对不上")
        return cls(type=kind, body=body, comment=comment, blob=blob)

    @classmethod
    def try_parse(cls, text: str) -> OpenSshPublicKey | None:
        try:
            return cls.parse(text)
        except Invalid:
            return None

    def fingerprint(self) -> str:
        digest = hashlib.sha256(self.blob).digest()
        return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")

    def label(self) -> str:
        """给界面看的类型：ED25519、RSA 4096……"""
        name = _TYPES[self.type]
        if self.type == "ssh-rsa":
            fields = _ssh_strings(self.blob)
            if len(fields) >= 3:
                n = int.from_bytes(fields[2], "big")
                return f"RSA {n.bit_length()}"
        return name

    def line(self) -> str:
        """交给实例的那一行（备注不带：标题另给）。"""
        return f"{self.type} {self.body}"
