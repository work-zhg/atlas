"""OpenSshPrivateKey（值对象）、KeyPairGenerator（领域服务）。

    OpenSshPrivateKey.parse(text, passphrase)  认出私钥：OpenSSH、PEM 两种格式；设了口令要给口令
                                               才能解开；解开后算出公钥、SHA256 指纹和备注
    KeyPairGenerator.generate(comment)         一对 ed25519，不设口令

★ 只保管解开的原文：智能体用的时候没人能输口令（统一转成 OpenSSH 格式、不带口令）。
★ 误贴公钥、残缺内容、口令不对、不支持的类型（DSA）都给出说得清的原因。
★ 备注：OpenSSH 格式的私钥里带着（ssh-keygen -C 写的那个），PEM 格式的没有。设了口令的 OpenSSH
  私钥，备注也是加密的：用 aes*-ctr 加密的（ssh-keygen 的默认）这里自己解开读出来，别的加密方式
  读不到就空着。
"""

from __future__ import annotations

import base64
import binascii
import re
import struct
from dataclasses import dataclass, field

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from pydantic import SecretStr

from ...errors import AppError
from ..sites.values import fingerprint_of

__all__ = [
    "KeyPairGenerator",
    "OpenSshPrivateKey",
    "PassphraseRequired",
    "PrivateKeyRejected",
]


class PrivateKeyRejected(AppError):
    """不是一把能用的私钥。message 直接给用户看。"""

    status_code = 400
    code = "INVALID_PRIVATE_KEY"


class PassphraseRequired(PrivateKeyRejected):
    """设了口令、没给口令：页面据此让用户输一次。"""

    code = "PRIVATE_KEY_PASSPHRASE_REQUIRED"


_PUBLIC_PREFIXES = ("ssh-", "ecdsa-sha2-", "sk-ssh-", "sk-ecdsa-")
_BLOCK = re.compile(
    r"-----BEGIN ([A-Z0-9 ]*)PRIVATE KEY-----(.*?)-----END \1PRIVATE KEY-----", re.DOTALL
)
_OPENSSH_MAGIC = b"openssh-key-v1\x00"


@dataclass(frozen=True)
class OpenSshPrivateKey:
    #: 页面上显示的类型：ED25519、RSA 4096、ECDSA P-256
    key_type: str
    #: 公钥一行（带备注）：ssh-ed25519 AAAA… 备注
    public_key: str
    fingerprint: str
    comment: str
    _private: SecretStr = field(repr=False)

    def unlocked(self) -> SecretStr:
        """解开的私钥原文（OpenSSH 格式、不带口令、以换行结尾）。"""
        return self._private

    @classmethod
    def parse(cls, text: str, passphrase: SecretStr | None = None) -> OpenSshPrivateKey:
        raw = (text or "").strip()
        if not raw:
            raise PrivateKeyRejected("请粘贴私钥")
        if raw.split(maxsplit=1)[0].startswith(_PUBLIC_PREFIXES):
            raise PrivateKeyRejected("这是公钥。请粘贴私钥：同名但不带 .pub 的那个文件")
        m = _BLOCK.search(raw)
        if m is None:
            raise PrivateKeyRejected("没认出私钥，请粘贴完整内容（从 -----BEGIN 到 -----END）")
        label = m.group(1).strip()
        body = "\n".join(x.strip() for x in m.group(2).strip().splitlines())
        tag = f"{m.group(1)}PRIVATE KEY-----"
        pem = f"-----BEGIN {tag}\n{body}\n-----END {tag}\n"
        password = passphrase.get_secret_value().encode() if passphrase else None
        comment = ""
        key: object
        if label == "OPENSSH":
            blob = _b64(body)
            encrypted = _openssh_encrypted(blob)
            if encrypted and not password:
                raise PassphraseRequired("这把私钥设了密码，请输入一次")
            try:
                key = serialization.load_ssh_private_key(
                    pem.encode(), password=password if encrypted else None
                )
            except (ValueError, TypeError) as exc:
                if encrypted:
                    raise PrivateKeyRejected("私钥密码不对") from exc
                raise PrivateKeyRejected("私钥内容不完整，请重新复制整个文件") from exc
            except UnsupportedAlgorithm as exc:
                raise PrivateKeyRejected("不支持这种私钥（只支持 ED25519、RSA、ECDSA）") from exc
            comment = _openssh_comment(blob, password)
        else:
            encrypted = label == "ENCRYPTED" or "ENCRYPTED" in body.split("\n\n", 1)[0]
            if encrypted and not password:
                raise PassphraseRequired("这把私钥设了密码，请输入一次")
            try:
                key = serialization.load_pem_private_key(
                    pem.encode(), password=password if encrypted else None
                )
            except TypeError as exc:  # 带了口令却不需要，或者反过来
                raise PassphraseRequired("这把私钥设了密码，请输入一次") from exc
            except ValueError as exc:
                if encrypted:
                    raise PrivateKeyRejected("私钥密码不对") from exc
                raise PrivateKeyRejected("私钥内容不完整，请重新复制整个文件") from exc
            except UnsupportedAlgorithm as exc:
                raise PrivateKeyRejected("不支持这种私钥（只支持 ED25519、RSA、ECDSA）") from exc
        return cls.of_key(key, comment)

    @classmethod
    def of_key(cls, key: object, comment: str) -> OpenSshPrivateKey:
        if isinstance(key, ed25519.Ed25519PrivateKey):
            key_type = "ED25519"
        elif isinstance(key, rsa.RSAPrivateKey):
            if key.key_size < 2048:
                raise PrivateKeyRejected("RSA 密钥太短（不到 2048 位），代码托管网站会拒绝")
            key_type = f"RSA {key.key_size}"
        elif isinstance(key, ec.EllipticCurvePrivateKey):
            key_type = f"ECDSA {key.curve.name.replace('secp', 'P-').replace('r1', '')}"
        else:
            raise PrivateKeyRejected("不支持这种私钥（只支持 ED25519、RSA、ECDSA）")
        private = key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.OpenSSH,
            serialization.NoEncryption(),
        ).decode()
        public = (
            key.public_key()
            .public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
            .decode()
        )
        comment = " ".join(comment.split())[:128]
        return cls(
            key_type=key_type,
            public_key=f"{public} {comment}".strip(),
            fingerprint=fingerprint_of(public.split()[1]),
            comment=comment,
            _private=SecretStr(private if private.endswith("\n") else private + "\n"),
        )


class KeyPairGenerator:
    def generate(self, comment: str) -> OpenSshPrivateKey:
        """一对 ed25519，不设口令。公钥备注写「Atlas · 主体名」：登记到代码仓库后一眼认得出。"""
        return OpenSshPrivateKey.of_key(ed25519.Ed25519PrivateKey.generate(), comment)


# ---------------------------------------------------------------------- OpenSSH 格式


def _b64(body: str) -> bytes:
    try:
        return base64.b64decode("".join(body.split()), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise PrivateKeyRejected("私钥内容不完整，请重新复制整个文件") from exc


class _Reader:
    def __init__(self, data: bytes) -> None:
        self._data, self._pos = data, 0

    def u32(self) -> int:
        (value,) = struct.unpack(">I", self._data[self._pos : self._pos + 4])
        self._pos += 4
        return int(value)

    def string(self) -> bytes:
        n = self.u32()
        if self._pos + n > len(self._data):
            raise ValueError("越界")
        value = self._data[self._pos : self._pos + n]
        self._pos += n
        return value


def _header(blob: bytes) -> tuple[str, str, bytes, _Reader]:
    if not blob.startswith(_OPENSSH_MAGIC):
        raise PrivateKeyRejected("私钥内容不完整，请重新复制整个文件")
    r = _Reader(blob[len(_OPENSSH_MAGIC) :])
    try:
        cipher = r.string().decode()
        kdf = r.string().decode()
        kdf_options = r.string()
    except (ValueError, UnicodeDecodeError, struct.error) as exc:
        raise PrivateKeyRejected("私钥内容不完整，请重新复制整个文件") from exc
    return cipher, kdf, kdf_options, r


def _openssh_encrypted(blob: bytes) -> bool:
    return _header(blob)[0] != "none"


#: OpenSSH 私钥里各类型私有部分的字段数（keytype 之后、备注之前）
_FIELDS = {"ssh-ed25519": 2, "ssh-rsa": 6, "ssh-dss": 5}


def _openssh_comment(blob: bytes, password: bytes | None) -> str:
    """读备注（尽力而为，读不到返回空）。"""
    try:
        cipher, kdf, kdf_options, r = _header(blob)
        if r.u32() != 1:
            return ""
        r.string()  # 公钥
        section = r.string()
        if cipher != "none":
            plain = _decrypt(section, cipher, kdf, kdf_options, password)
            if plain is None:
                return ""
            section = plain
        s = _Reader(section)
        if s.u32() != s.u32():
            return ""
        key_type = s.string().decode()
        count = _FIELDS.get(key_type, 3 if key_type.startswith("ecdsa-sha2-") else -1)
        if count < 0:
            return ""
        for _ in range(count):
            s.string()
        return s.string().decode("utf-8", errors="replace")
    except (ValueError, UnicodeDecodeError, struct.error, PrivateKeyRejected):
        return ""


def _decrypt(
    data: bytes, cipher: str, kdf: str, kdf_options: bytes, password: bytes | None
) -> bytes | None:
    sizes = {"aes128-ctr": 16, "aes192-ctr": 24, "aes256-ctr": 32}
    if cipher not in sizes or kdf != "bcrypt" or not password:
        return None
    import bcrypt  # cryptography 解带口令的 OpenSSH 私钥也靠它

    opts = _Reader(kdf_options)
    salt, rounds = opts.string(), opts.u32()
    key_len = sizes[cipher]
    material = bcrypt.kdf(password, salt, key_len + 16, rounds, ignore_few_rounds=True)
    decryptor = Cipher(
        algorithms.AES(material[:key_len]), modes.CTR(material[key_len:])
    ).decryptor()
    return decryptor.update(data) + decryptor.finalize()
