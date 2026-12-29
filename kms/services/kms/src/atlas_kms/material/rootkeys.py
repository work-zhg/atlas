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

from ..i18n import t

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
    status_code = 500

    def __init__(self, message: str) -> None:
        super().__init__("ROOT_KEYRING", message)


class RootKey:
    def __init__(self, root_id: str, secret: bytes) -> None:
        if len(secret) != 32:
            raise RootKeyringError(t("root.wrongLength", root_id=root_id))
        self.root_id = root_id
        self._aead = AESGCM(secret)

    def __repr__(self) -> str:
        return f"RootKey({self.root_id!r})"

    def wrap(self, plain: bytes, aad: bytes) -> bytes:
        nonce = os.urandom(12)
        return nonce + self._aead.encrypt(nonce, plain, aad)

    def unwrap(self, blob: bytes, aad: bytes) -> bytes:
        try:
            return self._aead.decrypt(blob[:12], blob[12:], aad)
        except (InvalidTag, ValueError) as exc:
            raise RootKeyringError(t("root.cannotUnwrap", root_id=self.root_id)) from exc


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
            raise RootKeyringError(t("root.unreadable", path=self.path, exc=exc)) from exc
        self._keys = parse_root_keys(text, where=str(self.path))

    def current(self) -> RootKey:
        return next(iter(self._keys.values()))

    def get(self, root_id: str) -> RootKey | None:
        return self._keys.get(root_id)

    def ids(self) -> list[str]:
        return list(self._keys)


class StaticRootKeyring(FileRootKeyring):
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
            raise RootKeyringError(t("root.lineFormat", where=where, n=n))
        if root_id in keys:
            raise RootKeyringError(t("root.duplicate", where=where, root_id=root_id))
        try:
            secret = base64.b64decode(value.strip(), validate=True)
        except (binascii.Error, ValueError) as exc:
            raise RootKeyringError(t("root.lineNotBase64", where=where, n=n)) from exc
        keys[root_id] = RootKey(root_id, secret)
    if not keys:
        raise RootKeyringError(t("root.none", where=where))
    return keys


def new_root_line(root_id: str) -> str:
    if not _ROOT_ID.match(root_id):
        raise RootKeyringError(t("root.idFormat"))
    return f"{root_id}={base64.b64encode(os.urandom(32)).decode()}"
