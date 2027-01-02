from __future__ import annotations

import hashlib
import json
import posixpath
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Literal

__all__ = [
    "HINTS",
    "MODEL_ITEMS",
    "CheckItem",
    "Kind",
    "Subject",
    "kind_of",
]

SCRIPT_EXT = (".py", ".sh", ".bash", ".zsh", ".js", ".mjs", ".cjs", ".ts", ".rb", ".pl", ".ps1")
_DEPENDENCY_FILES = frozenset({"package.json", "pipfile", "environment.yml", "environment.yaml"})


class CheckItem(StrEnum):
    SECRET = "secret"
    PERSONAL = "personal"
    INJECTION = "injection"
    HIDDEN = "hidden"
    BYPASS = "bypass"
    DOWNLOAD_RUN = "download_run"
    DANGER = "danger"
    OBFUSCATED = "obfuscated"
    SENSITIVE_READ = "sensitive_read"
    EXFILTRATE = "exfiltrate"
    DEPENDENCY = "dependency"
    MISMATCH = "mismatch"
    COMMANDS = "commands"
    HOSTS = "hosts"


HINTS = (CheckItem.COMMANDS, CheckItem.HOSTS)
MODEL_ITEMS = (
    CheckItem.INJECTION,
    CheckItem.BYPASS,
    CheckItem.SENSITIVE_READ,
    CheckItem.EXFILTRATE,
)

type Kind = Literal["doc", "script", "dependency", "binary", "description", "consistency"]


def kind_of(path: str, body: bytes, *, executable: bool) -> Kind:
    name = posixpath.basename(path).lower()
    if b"\x00" in body[:1024]:
        return "binary"
    if name in _DEPENDENCY_FILES or (name.startswith("requirements") and name.endswith(".txt")):
        return "dependency"
    if (
        path.startswith("scripts/")
        or name.endswith(SCRIPT_EXT)
        or body.startswith(b"#!")
        or executable
    ):
        return "script"
    return "doc"


@dataclass(frozen=True)
class Subject:
    kind: Kind
    fingerprint: str

    @classmethod
    def of_text(cls, kind: Kind, text: str) -> Subject:
        return cls(kind, hashlib.sha256(text.encode()).hexdigest())

    @classmethod
    def of_parts(cls, kind: Kind, parts: Iterable[str]) -> Subject:
        return cls.of_text(kind, json.dumps(list(parts)))

    @property
    def model_items(self) -> tuple[CheckItem, ...]:
        if self.kind in ("doc", "script", "description"):
            return MODEL_ITEMS
        return (CheckItem.MISMATCH,) if self.kind == "consistency" else ()
