"""三条路的排布器：SshHomeLayout、FileLayout（写进 HOME）、EnvLayout（命令环境）、
EgressBindings（出站注入）。

都是纯计算：输入是解开的凭据（OpenCredential）和它这一轮实际占的槽，输出是沙箱基座的值对象。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import SecretStr

from ...sandbox.base.execution.values import ACCOUNT_HOME, SandboxEnv, SecretFile
from ...sandbox.base.network.vault import CredentialBinding
from ..kinds import Slot
from ..sites.values import CodeHost, HostKeys, SshEndpoint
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

#: 平台在家目录里独占的目录、ssh 的用户配置（都相对家目录）
PLATFORM_SSH_DIR = ".ssh/atlas"
SSH_CONFIG = ".ssh/config"
#: 散放文件的清单（相对 HOME）：下一轮先删掉清单里这一轮不再下发的
CREDENTIAL_FILES = ".atlas/credential-files"
_CONFIG_HEADER = (
    "# 由 Atlas 平台生成，每轮整份覆盖，改了会被冲掉。自己的主机请配在 ~/.ssh/config 里"
)


@dataclass(frozen=True)
class Opened:
    """一条解开的凭据和它这一轮实际占的槽。"""

    credential: OpenCredential
    slots: tuple[str, ...]

    @property
    def secret(self) -> SecretStr | None:
        return self.credential.secret


class SshHomeLayout:
    """把 SSH 密钥排成 ~/.ssh/atlas/ 下的私钥、config、known_hosts。

    config 里每个网站一段（按主机 + 端口匹配）：用哪把私钥、只用这一把、用平台的 known_hosts、严格
    校验主机。没有可信主机公钥的网站（身份变了、从没记过）不写，这一轮它的 SSH 不可用。别的主机按
    ssh 的默认行为走，智能体自己在 ~/.ssh 里放的东西也不动。

    ★ 按端口匹配用 Match exec "test %p = 端口"：ssh 的 Host 只看主机名，同一台主机两个端口各一把时
      会把两把都拿出来试（第一把登录成功但没有项目权限时不会换第二把）。exec 只在主机名对上时才跑。
    ★ Include、IdentityFile、UserKnownHostsFile 一律写绝对路径（home = 沙箱用户在 passwd 里的
      家目录）：OpenSSH 10 读 ~/.ssh/config 用 passwd 里的家目录，相对路径的 Include 却按 $HOME 找；
      会话 Pod 的 HOME 是 /tmp/home，写相对路径时平台的配置整段不生效。
    """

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
            # ★ 用整个 uuid：uuid7 的前 12 位是毫秒时间戳，同一毫秒建的两条会撞名
            name = f"key-{item.credential.credential_uuid.hex}"
            private = item.secret.get_secret_value()
            if not private.endswith("\n"):
                private += "\n"  # ssh 读私钥要求以换行结尾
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
    """把文件凭据排到各自的 ~/ 路径，只给沙箱用户读写。路径相对 HOME（~/.npmrc → .npmrc）。"""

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
    """把环境变量排成沙箱的命令环境：同名的以生效集合为准（生效领域已按槽去重）；值原样写。"""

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


#: GitHub 的接口主机：要 Bearer；github.com 上 git over HTTPS 要 Basic（用户名 x-access-token）
_GITHUB_API = "api.github.com"


class EgressBindings:
    """把令牌、账号密码排成 egress 的凭据绑定（一台主机一个绑定）。

    代码托管网站的令牌按它的规矩带，git 和接口一份令牌都能用：GitHub 的 git 用 Basic（用户名
    x-access-token）、接口（api.github.com）用 Bearer；GitLab 同一台主机上 git 要 Basic（用户名
    oauth2）、接口认 PRIVATE-TOKEN，两个请求头一起带。其他网站按用户选的 Bearer、用户名加令牌或
    自定义请求头；账号密码按 Basic。
    """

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


def _token_groups(c: OpenCredential, hosts: list[str]) -> dict[str, list[str]]:
    """按带法给主机分组：同一种带法的主机放进一个绑定。"""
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
