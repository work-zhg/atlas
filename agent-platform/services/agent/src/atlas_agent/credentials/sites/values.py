from __future__ import annotations

import base64
import binascii
import hashlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from urllib.parse import urlsplit

from pydantic import SecretStr

from ...errors import AppError, NotFound
from ...i18n import t

__all__ = [
    "CodeHost",
    "GitToken",
    "HostKeys",
    "HostUnreachable",
    "InvalidSite",
    "RepoInstance",
    "Site",
    "SiteNotFound",
    "SiteRef",
    "SiteSource",
    "SshEndpoint",
    "fingerprint_of",
]


class InvalidSite(AppError):
    status_code = 400
    code = "INVALID_SITE"


class SiteNotFound(NotFound):
    code = "SITE_NOT_FOUND"


class HostUnreachable(AppError):
    status_code = 400
    code = "SSH_HOST_UNREACHABLE"


class SiteSource(StrEnum):
    BUILTIN = "builtin"
    CODEREPO = "coderepo"
    CUSTOM = "custom"


@dataclass(frozen=True)
class SiteRef:
    source: SiteSource
    ref: str

    @classmethod
    def of(cls, source: str, ref: str) -> SiteRef:
        try:
            kind = SiteSource(source)
        except ValueError as exc:
            raise InvalidSite(t("site.unknownSource", source=repr(source))) from exc
        ref = ref.strip()
        if not ref:
            raise InvalidSite(t("site.required"))
        return cls(kind, ref)

    @classmethod
    def from_json(cls, raw: Mapping[str, object]) -> SiteRef:
        return cls.of(str(raw.get("source") or ""), str(raw.get("ref") or ""))

    def to_json(self) -> dict[str, str]:
        return {"source": self.source.value, "ref": self.ref}


class CodeHost(StrEnum):
    GITHUB = "github"
    GITLAB = "gitlab"


_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"^(?=.{{1,253}}$){_LABEL}(?:\.{_LABEL})*$")


def _host(raw: str) -> str:
    name = raw.strip().lower().rstrip(".")
    if not _HOST.match(name):
        raise InvalidSite(t("site.badHost", raw=repr(raw)))
    return name


@dataclass(frozen=True)
class SshEndpoint:
    host: str
    port: int = 22

    @classmethod
    def parse(cls, host: str, port: int = 22) -> SshEndpoint:
        name = _host(host)
        if not 1 <= int(port) <= 65535:
            raise InvalidSite(t("site.badPort", port=port))
        return cls(name, int(port))

    @classmethod
    def of_text(cls, text: str) -> SshEndpoint:
        host, sep, port = text.strip().rpartition(":")
        if not sep:
            return cls.parse(text)
        try:
            return cls.parse(host, int(port))
        except ValueError as exc:
            raise InvalidSite(t("site.badPort", port=repr(port))) from exc

    @property
    def known_hosts_name(self) -> str:
        return self.host if self.port == 22 else f"[{self.host}]:{self.port}"

    def __str__(self) -> str:
        return self.host if self.port == 22 else f"{self.host}:{self.port}"


_HOST_KEY_TYPES = frozenset(
    {
        "ssh-ed25519",
        "ecdsa-sha2-nistp256",
        "ecdsa-sha2-nistp384",
        "ecdsa-sha2-nistp521",
        "ssh-rsa",
    }
)


def fingerprint_of(blob_b64: str) -> str:
    digest = hashlib.sha256(base64.b64decode(blob_b64)).digest()
    return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


@dataclass(frozen=True)
class HostKeys:
    lines: tuple[str, ...]

    @classmethod
    def of(cls, endpoint: SshEndpoint, keys: Iterable[str]) -> HostKeys:
        out: dict[str, str] = {}
        for raw in keys:
            parts = raw.split()
            if len(parts) >= 3 and parts[1] in _HOST_KEY_TYPES:
                parts = parts[1:]
            if len(parts) < 2 or parts[0] not in _HOST_KEY_TYPES:
                continue
            kind, blob = parts[0], parts[1]
            try:
                base64.b64decode(blob, validate=True)
            except (binascii.Error, ValueError):
                continue
            out[f"{kind} {blob}"] = f"{endpoint.known_hosts_name} {kind} {blob}"
        return cls(tuple(out[k] for k in sorted(out)))

    @classmethod
    def from_text(cls, text: str) -> HostKeys:
        return cls(tuple(x for x in text.splitlines() if x.strip()))

    def text(self) -> str:
        return "\n".join(self.lines)

    def entries(self) -> list[tuple[str, str]]:
        return [(line.split()[1], fingerprint_of(line.split()[2])) for line in self.lines]

    @property
    def fingerprints(self) -> tuple[str, ...]:
        return tuple(fp for _, fp in self.entries())

    def same_as(self, other: HostKeys) -> bool:
        return {x.split(maxsplit=1)[1] for x in self.lines} == {
            x.split(maxsplit=1)[1] for x in other.lines
        }

    def empty(self) -> bool:
        return not self.lines


@dataclass(frozen=True)
class GitToken:
    instance_id: str
    base_url: str
    path_prefix: str
    username: str
    token: SecretStr = field(repr=False)


@dataclass(frozen=True)
class RepoInstance:
    instance_id: str
    name: str
    kind: str
    base_url: str
    ssh_endpoint: str | None
    can_create: bool
    can_manage_keys: bool
    healthy: bool

    @property
    def endpoint(self) -> SshEndpoint | None:
        if not self.ssh_endpoint:
            return None
        try:
            return SshEndpoint.of_text(self.ssh_endpoint)
        except InvalidSite:
            return None

    @property
    def http_host(self) -> str | None:
        host = urlsplit(self.base_url).hostname if self.base_url else None
        try:
            return _host(host) if host else None
        except InvalidSite:
            return None


@dataclass(frozen=True)
class Site:
    ref: SiteRef
    name: str
    ssh: SshEndpoint | None
    http_hosts: tuple[str, ...]
    code_host: CodeHost | None = None
    add_key_url: str | None = None
    instance_id: str | None = None
    can_manage_keys: bool = False
    healthy: bool = True

    @property
    def source(self) -> SiteSource:
        return self.ref.source

    @classmethod
    def custom(cls, endpoint: SshEndpoint) -> Site:
        return cls(
            ref=SiteRef(SiteSource.CUSTOM, str(endpoint)),
            name=str(endpoint),
            ssh=endpoint,
            http_hosts=(endpoint.host,),
        )

    @classmethod
    def unknown(cls, ref: SiteRef) -> Site:
        name = t("site.repoInstance", ref=ref.ref) if ref.source is SiteSource.CODEREPO else ref.ref
        return cls(ref=ref, name=name, ssh=None, http_hosts=(), healthy=False)

    @classmethod
    def of_instance(cls, inst: RepoInstance) -> Site:
        code_host = {"gitlab": CodeHost.GITLAB, "github": CodeHost.GITHUB}.get(inst.kind)
        http = inst.http_host
        hosts: tuple[str, ...] = (http,) if http else ()
        if code_host is CodeHost.GITHUB and http == "github.com":
            hosts = ("github.com", "api.github.com")
        add_url = None
        if inst.base_url and inst.kind == "gitlab":
            add_url = f"{inst.base_url.rstrip('/')}/-/user_settings/ssh_keys"
        return cls(
            ref=SiteRef(SiteSource.CODEREPO, inst.instance_id),
            name=inst.name,
            ssh=inst.endpoint,
            http_hosts=hosts,
            code_host=code_host,
            add_key_url=add_url,
            instance_id=inst.instance_id,
            can_manage_keys=inst.can_manage_keys,
            healthy=inst.healthy,
        )
