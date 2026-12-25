from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pydantic import SecretStr

from ..sites.values import Site, SiteRef, SshEndpoint

__all__ = [
    "CredentialKind",
    "Current",
    "DeliveryRoute",
    "Draft",
    "Slot",
    "Validated",
]


class CredentialKind(StrEnum):
    SSH = "ssh"
    TOKEN = "token"
    PASSWORD = "password"
    ENV = "env"
    FILE = "file"


class DeliveryRoute(StrEnum):
    HOME_FILE = "home_file"
    ENV = "env"
    EGRESS = "egress"


@dataclass(frozen=True, order=True)
class Slot:
    text: str

    @classmethod
    def env(cls, name: str) -> Slot:
        return cls(f"env:{name}")

    @classmethod
    def file(cls, path: str) -> Slot:
        return cls(f"file:{path}")

    @classmethod
    def ssh(cls, endpoint: SshEndpoint) -> Slot:
        return cls(f"ssh:{endpoint.host}:{endpoint.port}")

    @classmethod
    def http(cls, host: str) -> Slot:
        return cls(f"http:{host}")

    @property
    def kind(self) -> str:
        return self.text.split(":", 1)[0]

    @property
    def target(self) -> str:
        return self.text.split(":", 1)[1]

    def endpoint(self) -> SshEndpoint:
        host, port = self.target.rsplit(":", 1)
        return SshEndpoint(host, int(port))

    def __str__(self) -> str:
        return self.text


@dataclass(frozen=True)
class Draft:
    name: str | None = None
    sites: tuple[Site, ...] | None = None
    secret: SecretStr | None = field(default=None, repr=False)
    passphrase: SecretStr | None = field(default=None, repr=False)
    username: str | None = None
    how: str | None = None
    header: str | None = None
    secret_flag: bool | None = None
    note: str | None = None


@dataclass(frozen=True)
class Current:
    name: str
    public: dict[str, Any]
    sites: tuple[SiteRef, ...]
    has_secret: bool


@dataclass(frozen=True)
class Validated:
    name: str
    public: dict[str, Any]
    slots: tuple[Slot, ...] | None
    sites: tuple[SiteRef, ...] | None = ()
    secret: SecretStr | None = field(default=None, repr=False)
    clear_secret: bool = False
