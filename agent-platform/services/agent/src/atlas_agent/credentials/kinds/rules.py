from __future__ import annotations

import posixpath
import re
from typing import Any, Protocol

from atlas_base import localize
from pydantic import SecretStr

from ...errors import AppError
from ...i18n import t
from ..sites.values import Site
from .openssh import OpenSshPrivateKey
from .values import CredentialKind, Current, DeliveryRoute, Draft, Slot, Validated

__all__ = [
    "RULES",
    "EnvRule",
    "FileRule",
    "InvalidCredential",
    "KindRule",
    "PasswordRule",
    "SshKeyRule",
    "TokenRule",
    "guess_secret",
    "normalize_path",
]

_NAME_MAX = 128


class InvalidCredential(AppError):
    status_code = 400
    code = "INVALID_CREDENTIAL"


class KindRule(Protocol):
    route: DeliveryRoute

    def validate(self, draft: Draft, current: Current | None) -> Validated: ...


def _name(raw: str | None, current: Current | None, *, default: str = "") -> str:
    name = " ".join((raw if raw is not None else (current.name if current else default)).split())
    if not name:
        raise InvalidCredential(t("credential.nameRequired"))
    if len(name) > _NAME_MAX:
        raise InvalidCredential(t("credential.nameTooLong", name_max=_NAME_MAX))
    return name


def _sites(draft: Draft, current: Current | None) -> tuple[Site, ...] | None:
    if draft.sites is None:
        if current is None:
            raise InvalidCredential(t("credential.siteRequired"))
        return None
    if not draft.sites:
        raise InvalidCredential(t("credential.siteRequired"))
    return tuple({s.ref: s for s in draft.sites}.values())


def _secret(draft: Draft, current: Current | None, what: str) -> SecretStr | None:
    if draft.secret is not None and draft.secret.get_secret_value().strip():
        return draft.secret
    if current is None:
        raise InvalidCredential(t("credential.required", what=what))
    return None


def _tail(secret: SecretStr) -> str:
    value = secret.get_secret_value().strip()
    return value[-4:] if len(value) >= 12 else ""


def _single_line(secret: SecretStr, what: str) -> SecretStr:
    value = secret.get_secret_value().strip()
    if any(ch in value for ch in "\r\n\x00"):
        raise InvalidCredential(t("credential.oneLine", what=what))
    return SecretStr(value)


def _http_slots(sites: tuple[Site, ...]) -> tuple[Slot, ...]:
    slots: dict[str, Slot] = {}
    for site in sites:
        if not site.http_hosts:
            raise InvalidCredential(t("credential.siteNoUrl", site_name=site.name))
        for host in site.http_hosts:
            slots.setdefault(host, Slot.http(host))
    return tuple(slots.values())


class SshKeyRule:
    route = DeliveryRoute.HOME_FILE

    def validate(self, draft: Draft, current: Current | None) -> Validated:
        sites = _sites(draft, current)
        if current is not None:
            if draft.secret is not None:
                raise InvalidCredential(t("credential.cantChangeKey"))
            return Validated(
                name=_name(draft.name, current),
                public={},
                slots=self.slots(sites) if sites is not None else None,
                sites=tuple(s.ref for s in sites) if sites is not None else None,
            )
        if draft.secret is None:
            raise InvalidCredential(t("key.paste"))
        key = OpenSshPrivateKey.parse(draft.secret.get_secret_value(), draft.passphrase)
        assert sites is not None
        return self.of_key(key, sites, name=draft.name, source="import")

    def of_key(
        self, key: OpenSshPrivateKey, sites: tuple[Site, ...], *, name: str | None, source: str
    ) -> Validated:
        default = key.comment or localize(t("credential.keyName", key_type=key.key_type))
        return Validated(
            name=_name(name or None, None, default=default),
            public={
                "key_type": key.key_type,
                "fingerprint": key.fingerprint,
                "public_key": key.public_key,
                "source": source,
            },
            slots=self.slots(sites),
            sites=tuple(s.ref for s in sites),
            secret=key.unlocked(),
        )

    @staticmethod
    def slots(sites: tuple[Site, ...]) -> tuple[Slot, ...]:
        slots: dict[str, Slot] = {}
        for site in sites:
            if site.ssh is None:
                raise InvalidCredential(t("credential.siteNoSsh", site_name=site.name))
            slot = Slot.ssh(site.ssh)
            slots.setdefault(slot.text, slot)
        return tuple(slots.values())


_RESERVED_HEADERS = frozenset(
    {
        "host",
        "content-length",
        "content-type",
        "transfer-encoding",
        "connection",
        "upgrade",
        "te",
        "trailer",
        "proxy-authorization",
        "proxy-authenticate",
        "forwarded",
        "x-forwarded-for",
    }
)
_HEADER = re.compile(r"^[A-Za-z0-9!#$%&'*+\-.^_`|~]{1,64}$")
_HOWS = ("bearer", "basic", "header")


class TokenRule:
    route = DeliveryRoute.EGRESS

    def validate(self, draft: Draft, current: Current | None) -> Validated:
        sites = _sites(draft, current)
        secret = _secret(draft, current, t("credential.token"))
        public: dict[str, Any] = {}
        if secret is not None:
            secret = _single_line(secret, t("credential.token"))
            public["tail"] = _tail(secret)
        if sites is not None:
            public["code_hosts"] = {
                host: site.code_host.value
                for site in sites
                if site.code_host is not None
                for host in site.http_hosts
            }
            if any(site.code_host is None for site in sites):
                public |= self._how(draft, current)
            else:
                public |= {"how": None, "username": None, "header": None}
        elif draft.how is not None or draft.username is not None or draft.header is not None:
            public |= self._how(draft, current)
        return Validated(
            name=_name(draft.name, current),
            public=public,
            slots=_http_slots(sites) if sites is not None else None,
            sites=tuple(s.ref for s in sites) if sites is not None else None,
            secret=secret,
        )

    @staticmethod
    def _how(draft: Draft, current: Current | None) -> dict[str, Any]:
        old = current.public if current else {}
        how = draft.how or old.get("how") or "bearer"
        if how not in _HOWS:
            raise InvalidCredential(t("credential.badHow"))
        out: dict[str, Any] = {"how": how, "username": None, "header": None}
        if how == "basic":
            username = (draft.username if draft.username is not None else old.get("username")) or ""
            if not username.strip() or ":" in username:
                raise InvalidCredential(t("credential.tokenUsername"))
            out["username"] = username.strip()
        if how == "header":
            header = (draft.header if draft.header is not None else old.get("header")) or ""
            header = header.strip()
            if not _HEADER.match(header) or header.lower() in _RESERVED_HEADERS:
                raise InvalidCredential(t("credential.badHeader", header=repr(header)))
            out["header"] = header
        return out


class PasswordRule:
    route = DeliveryRoute.EGRESS

    def validate(self, draft: Draft, current: Current | None) -> Validated:
        sites = _sites(draft, current)
        if sites is not None and len(sites) != 1:
            raise InvalidCredential(t("credential.passwordOneSite"))
        secret = _secret(draft, current, t("credential.password"))
        if secret is not None:
            secret = _single_line(secret, t("credential.password"))
        old = current.public if current else {}
        username = (draft.username if draft.username is not None else old.get("username")) or ""
        username = username.strip()
        if not username or ":" in username:
            raise InvalidCredential(t("credential.usernameRequired"))
        return Validated(
            name=_name(draft.name, current),
            public={"username": username},
            slots=_http_slots(sites) if sites is not None else None,
            sites=tuple(s.ref for s in sites) if sites is not None else None,
            secret=secret,
        )


_ENV_NAME = re.compile(r"^[A-Z_][A-Z0-9_]{0,127}$")
_RESERVED_ENV = frozenset(
    {
        "PATH",
        "HOME",
        "USER",
        "LOGNAME",
        "SHELL",
        "PWD",
        "OLDPWD",
        "LANG",
        "LC_ALL",
        "TERM",
        "HOSTNAME",
        "TMPDIR",
        "TZ",
        "LD_PRELOAD",
        "LD_LIBRARY_PATH",
        "SSL_CERT_FILE",
        "REQUESTS_CA_BUNDLE",
        "NODE_EXTRA_CA_CERTS",
        "GIT_SSL_CAINFO",
        "CURL_CA_BUNDLE",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
        "CLAUDE_CONFIG_DIR",
    }
)
_RESERVED_ENV_PREFIXES = ("EXECD_", "OPENSANDBOX_", "ATLAS_", "ANTHROPIC_")
_SECRET_NAME = re.compile(r"TOKEN|SECRET|PASSWORD|PASSWD|APIKEY|API_KEY|_KEY$|CREDENTIAL")
_ENV_VALUE_MAX = 32 * 1024


def guess_secret(name: str) -> bool:
    return bool(_SECRET_NAME.search(name))


class EnvRule:
    route = DeliveryRoute.ENV

    def validate(self, draft: Draft, current: Current | None) -> Validated:
        name = (draft.name if draft.name is not None else (current.name if current else "")).strip()
        if not _ENV_NAME.match(name):
            raise InvalidCredential(t("credential.badVariable"))
        if name in _RESERVED_ENV or name.startswith(_RESERVED_ENV_PREFIXES):
            raise InvalidCredential(t("credential.reservedVariable", name=name))
        old = current.public if current else {}
        was_secret = bool(old.get("secret"))
        secret_flag = draft.secret_flag
        if secret_flag is None:
            secret_flag = was_secret if current else guess_secret(name)
        value = draft.secret.get_secret_value() if draft.secret is not None else None
        if value is None and current is None:
            raise InvalidCredential(t("credential.valueRequired"))
        if value is None and not secret_flag and was_secret:
            raise InvalidCredential(t("credential.reenterValue"))
        if value is None and secret_flag and not was_secret:
            value = str(old.get("value") or "")
        if value is not None:
            if len(value.encode()) > _ENV_VALUE_MAX:
                raise InvalidCredential(t("credential.valueTooLong"))
            if "\x00" in value:
                raise InvalidCredential(t("credential.valueNul"))
            if "'" in value and "$" in value:
                raise InvalidCredential(t("credential.valueQuotes"))
        public: dict[str, Any] = {"secret": secret_flag}
        if secret_flag:
            public["value"] = None
            if value is not None:
                public["tail"] = _tail(SecretStr(value))
        else:
            public |= {"value": value, "tail": None}
        return Validated(
            name=name,
            public=public,
            slots=(Slot.env(name),),
            secret=SecretStr(value) if secret_flag and value is not None else None,
            clear_secret=not secret_flag,
        )


_PLATFORM_PATHS = ("~/.ssh/atlas", "~/.atlas")
_FILE_MAX = 64 * 1024


def normalize_path(raw: str) -> str:
    path = (raw or "").strip()
    if not path.startswith("~/"):
        raise InvalidCredential(t("credential.pathHome"))
    rest = path[2:]
    if not rest or rest.endswith("/") or "\x00" in rest or "\n" in rest:
        raise InvalidCredential(t("credential.badPath"))
    parts = rest.split("/")
    if any(p in ("", ".", "..") for p in parts):
        raise InvalidCredential(t("credential.pathDots"))
    normal = "~/" + posixpath.normpath(rest)
    if len(normal) > 256:
        raise InvalidCredential(t("credential.pathTooLong"))
    for reserved in _PLATFORM_PATHS:
        if normal == reserved or normal.startswith(reserved + "/"):
            raise InvalidCredential(t("credential.reservedFolder", reserved=reserved))
    return normal


class FileRule:
    route = DeliveryRoute.HOME_FILE

    def validate(self, draft: Draft, current: Current | None) -> Validated:
        path = normalize_path(
            draft.name if draft.name is not None else (current.name if current else "")
        )
        secret = _secret(draft, current, t("credential.fileContent"))
        old = current.public if current else {}
        public: dict[str, Any] = {"path": path}
        if secret is not None:
            content = secret.get_secret_value()
            if len(content.encode()) > _FILE_MAX:
                raise InvalidCredential(t("credential.fileTooLarge"))
            public["lines"] = len(content.splitlines())
        note = draft.note if draft.note is not None else old.get("note")
        public["note"] = " ".join((note or "").split())[:128] or None
        return Validated(name=path, public=public, slots=(Slot.file(path),), secret=secret)


RULES: dict[CredentialKind, KindRule] = {
    CredentialKind.SSH: SshKeyRule(),
    CredentialKind.TOKEN: TokenRule(),
    CredentialKind.PASSWORD: PasswordRule(),
    CredentialKind.ENV: EnvRule(),
    CredentialKind.FILE: FileRule(),
}
