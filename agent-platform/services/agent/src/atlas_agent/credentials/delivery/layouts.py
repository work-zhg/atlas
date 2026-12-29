from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from urllib.parse import urlsplit

from pydantic import SecretStr

from ...sandbox.base.execution.values import ACCOUNT_HOME, SandboxEnv, SecretFile
from ...sandbox.base.network.vault import CredentialBinding
from ..kinds import Slot
from ..sites.values import CodeHost, GitToken, HostKeys, SshEndpoint
from ..store.values import OpenCredential

__all__ = [
    "CREDENTIAL_FILES",
    "PLATFORM_SSH_DIR",
    "EgressBindings",
    "EnvLayout",
    "FileLayout",
    "Opened",
    "SshHomeLayout",
]

PLATFORM_SSH_DIR = ".ssh/atlas"
SSH_CONFIG = ".ssh/config"
CREDENTIAL_FILES = ".atlas/credential-files"
_CONFIG_HEADER = (
    "# 由 Atlas 平台生成，每轮整份覆盖，改了会被冲掉。自己的主机请配在 ~/.ssh/config 里"
)


@dataclass(frozen=True)
class Opened:
    credential: OpenCredential
    slots: tuple[str, ...]

    @property
    def secret(self) -> SecretStr | None:
        return self.credential.secret


class SshHomeLayout:
    @staticmethod
    def build(
        items: Sequence[Opened],
        known: dict[SshEndpoint, HostKeys],
        *,
        home: str = ACCOUNT_HOME,
    ) -> tuple[tuple[SecretFile, ...], tuple[str, str] | None]:
        base = f"{home.rstrip('/')}/{PLATFORM_SSH_DIR}"
        files: list[SecretFile] = []
        config = [_CONFIG_HEADER]
        lines: dict[str, None] = {}
        for item in items:
            endpoints = [Slot(s).endpoint() for s in item.slots if Slot(s).kind == "ssh"]
            endpoints = [e for e in endpoints if e in known]
            if not endpoints or item.secret is None:
                continue
            name = f"key-{item.credential.credential_uuid.hex}"
            private = item.secret.get_secret_value()
            if not private.endswith("\n"):
                private += "\n"
            files.append(SecretFile(name, SecretStr(private), 600))
            for e in endpoints:
                config.append(
                    f'Match host {e.host} exec "test %p = {e.port}"\n'
                    f"  IdentityFile {base}/{name}\n"
                    "  IdentitiesOnly yes\n"
                    f"  UserKnownHostsFile {base}/known_hosts\n"
                    "  StrictHostKeyChecking yes"
                )
                lines.update(dict.fromkeys(known[e].lines))
        if not files:
            return (), None
        files.append(SecretFile("config", SecretStr("\n\n".join(config) + "\n"), 600))
        files.append(SecretFile("known_hosts", SecretStr("\n".join(lines) + "\n"), 644))
        return tuple(files), (SSH_CONFIG, f"Include {base}/config")


class FileLayout:
    @staticmethod
    def build(items: Sequence[Opened]) -> tuple[SecretFile, ...]:
        out = []
        for item in items:
            if item.secret is None:
                continue
            path = item.credential.name.removeprefix("~/")
            out.append(SecretFile(path, item.secret, 600))
        return tuple(out)


class EnvLayout:
    @staticmethod
    def build(items: Sequence[Opened]) -> SandboxEnv:
        out: dict[str, SecretStr] = {}
        for item in items:
            value = item.secret
            if value is None:
                plain = item.credential.public.get("value")
                if plain is None:
                    continue
                value = SecretStr(str(plain))
            out[item.credential.name] = value
        return SandboxEnv(out)


_GITHUB_API = "api.github.com"


class EgressBindings:
    @staticmethod
    def build(items: Sequence[Opened]) -> list[CredentialBinding]:
        out: list[CredentialBinding] = []
        for item in items:
            secret = item.secret
            hosts = [Slot(s).target for s in item.slots if Slot(s).kind == "http"]
            if secret is None or not hosts:
                continue
            c = item.credential
            prefix = f"c-{c.credential_uuid.hex}"
            if c.kind == "password":
                username = str(c.public.get("username") or "")
                out.append(CredentialBinding.basic(prefix, hosts, username, secret))
                continue
            groups = _token_groups(c, hosts)
            for i, (auth, group) in enumerate(groups.items()):
                out.append(_token_binding(f"{prefix}-{i}", auth, group, c, secret))
        return out

    @staticmethod
    def platform_git(
        tokens: Sequence[GitToken], taken: Collection[str]
    ) -> list[tuple[CredentialBinding, str]]:
        out: list[tuple[CredentialBinding, str]] = []
        for t in tokens:
            url = urlsplit(t.base_url)
            host = url.hostname
            if url.scheme != "https" or not host or host in taken:
                continue
            binding = CredentialBinding.basic(f"git-{t.instance_id}", [host], t.username, t.token)
            out.append((binding.only(f"{t.path_prefix}*"), f"https://{host}{t.path_prefix}"))
        return out


def _token_groups(c: OpenCredential, hosts: list[str]) -> dict[str, list[str]]:
    code_hosts: dict[str, str] = dict(c.public.get("code_hosts") or {})
    groups: dict[str, list[str]] = {}
    for host in hosts:
        code = code_hosts.get(host)
        if code == CodeHost.GITHUB:
            auth = "bearer" if host == _GITHUB_API else "github-git"
        elif code == CodeHost.GITLAB:
            auth = "gitlab"
        else:
            auth = str(c.public.get("how") or "bearer")
        groups.setdefault(auth, []).append(host)
    return groups


def _token_binding(
    name: str, auth: str, hosts: list[str], c: OpenCredential, secret: SecretStr
) -> CredentialBinding:
    token = SecretStr(secret.get_secret_value().strip())
    if auth == "github-git":
        return CredentialBinding.basic(name, hosts, "x-access-token", token)
    if auth == "gitlab":
        return CredentialBinding.custom_headers(
            name,
            hosts,
            [
                ("Authorization", CredentialBinding.basic_value("oauth2", token)),
                ("PRIVATE-TOKEN", token),
            ],
        )
    if auth == "basic":
        return CredentialBinding.basic(name, hosts, str(c.public.get("username") or ""), token)
    if auth == "header":
        return CredentialBinding.api_key(name, hosts, token, header=str(c.public.get("header")))
    return CredentialBinding.bearer(name, hosts, token)
