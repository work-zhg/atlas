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
from ...i18n import t
from ..sites.values import fingerprint_of

__all__ = [
    "KeyPairGenerator",
    "OpenSshPrivateKey",
    "PassphraseRequired",
    "PrivateKeyRejected",
]


class PrivateKeyRejected(AppError):
    status_code = 400
    code = "INVALID_PRIVATE_KEY"


class PassphraseRequired(PrivateKeyRejected):
    code = "PRIVATE_KEY_PASSPHRASE_REQUIRED"


_PUBLIC_PREFIXES = ("ssh-", "ecdsa-sha2-", "sk-ssh-", "sk-ecdsa-")
_BLOCK = re.compile(
    r"-----BEGIN ([A-Z0-9 ]*)PRIVATE KEY-----(.*?)-----END \1PRIVATE KEY-----", re.DOTALL
)
_OPENSSH_MAGIC = b"openssh-key-v1\x00"


@dataclass(frozen=True)
class OpenSshPrivateKey:
    key_type: str
    public_key: str
    fingerprint: str
    comment: str
    _private: SecretStr = field(repr=False)

    def unlocked(self) -> SecretStr:
        return self._private

    @classmethod
    def parse(cls, text: str, passphrase: SecretStr | None = None) -> OpenSshPrivateKey:
        raw = (text or "").strip()
        if not raw:
            raise PrivateKeyRejected(t("key.paste"))
        if raw.split(maxsplit=1)[0].startswith(_PUBLIC_PREFIXES):
            raise PrivateKeyRejected(t("key.isPublic"))
        m = _BLOCK.search(raw)
        if m is None:
            raise PrivateKeyRejected(t("key.unrecognized"))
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
                raise PassphraseRequired(t("key.needsPassphrase"))
            try:
                key = serialization.load_ssh_private_key(
                    pem.encode(), password=password if encrypted else None
                )
            except (ValueError, TypeError) as exc:
                if encrypted:
                    raise PrivateKeyRejected(t("key.wrongPassphrase")) from exc
                raise PrivateKeyRejected(t("key.incomplete")) from exc
            except UnsupportedAlgorithm as exc:
                raise PrivateKeyRejected(t("key.unsupported")) from exc
            comment = _openssh_comment(blob, password)
        else:
            encrypted = label == "ENCRYPTED" or "ENCRYPTED" in body.split("\n\n", 1)[0]
            if encrypted and not password:
                raise PassphraseRequired(t("key.needsPassphrase"))
            try:
                key = serialization.load_pem_private_key(
                    pem.encode(), password=password if encrypted else None
                )
            except TypeError as exc:
                raise PassphraseRequired(t("key.needsPassphrase")) from exc
            except ValueError as exc:
                if encrypted:
                    raise PrivateKeyRejected(t("key.wrongPassphrase")) from exc
                raise PrivateKeyRejected(t("key.incomplete")) from exc
            except UnsupportedAlgorithm as exc:
                raise PrivateKeyRejected(t("key.unsupported")) from exc
        return cls.of_key(key, comment)

    @classmethod
    def of_key(cls, key: object, comment: str) -> OpenSshPrivateKey:
        if isinstance(key, ed25519.Ed25519PrivateKey):
            key_type = "ED25519"
        elif isinstance(key, rsa.RSAPrivateKey):
            if key.key_size < 2048:
                raise PrivateKeyRejected(t("key.rsaTooShort"))
            key_type = f"RSA {key.key_size}"
        elif isinstance(key, ec.EllipticCurvePrivateKey):
            key_type = f"ECDSA {key.curve.name.replace('secp', 'P-').replace('r1', '')}"
        else:
            raise PrivateKeyRejected(t("key.unsupported"))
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
        return OpenSshPrivateKey.of_key(ed25519.Ed25519PrivateKey.generate(), comment)


def _b64(body: str) -> bytes:
    try:
        return base64.b64decode("".join(body.split()), validate=True)
    except (binascii.Error, ValueError) as exc:
        raise PrivateKeyRejected(t("key.incomplete")) from exc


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
        raise PrivateKeyRejected(t("key.incomplete"))
    r = _Reader(blob[len(_OPENSSH_MAGIC) :])
    try:
        cipher = r.string().decode()
        kdf = r.string().decode()
        kdf_options = r.string()
    except (ValueError, UnicodeDecodeError, struct.error) as exc:
        raise PrivateKeyRejected(t("key.incomplete")) from exc
    return cipher, kdf, kdf_options, r


def _openssh_encrypted(blob: bytes) -> bool:
    return _header(blob)[0] != "none"


_FIELDS = {"ssh-ed25519": 2, "ssh-rsa": 6, "ssh-dss": 5}


def _openssh_comment(blob: bytes, password: bytes | None) -> str:
    try:
        cipher, kdf, kdf_options, r = _header(blob)
        if r.u32() != 1:
            return ""
        r.string()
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
    import bcrypt

    opts = _Reader(kdf_options)
    salt, rounds = opts.string(), opts.u32()
    key_len = sizes[cipher]
    material = bcrypt.kdf(password, salt, key_len + 16, rounds, ignore_few_rounds=True)
    decryptor = Cipher(
        algorithms.AES(material[:key_len]), modes.CTR(material[key_len:])
    ).decryptor()
    return decryptor.update(data) + decryptor.finalize()
