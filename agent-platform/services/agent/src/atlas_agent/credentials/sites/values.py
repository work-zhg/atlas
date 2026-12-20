"""网站领域的值对象和错误（c4-model/agent/credentials/code-credentials-sites.html）。

    SiteRef       凭据上记的「用于哪个网站」：来源 + 来源里的编号（存库、接口都是这两个字段）
    Site          一个网站：常见站点、coderepo 实例、用户填的其他地址（SiteRef 解析出来的）
    SshEndpoint   主机 + 端口（主机名小写、只收主机名或 IPv4，不收 ssh 的模式字符）
    HostKeys      一台主机的公钥：known_hosts 的几行和各自的指纹
    RepoInstance  coderepo 接入的一个实例（RepoInstanceSource 交出来的）

SiteRef.ref 的含义按来源：常见站点是 github / gitlab / gitee；coderepo 实例是实例 id；其他地址是
「主机」或「主机:端口」（端口只对 SSH 有意义）。★ 按 source 分发，不按 ref 的样子猜来源。
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from urllib.parse import urlsplit

from ...errors import AppError, NotFound

__all__ = [
    "CodeHost",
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
    kind = "invalid_site"


class SiteNotFound(NotFound):
    kind = "site_not_found"


class HostUnreachable(AppError):
    """连不上、超时、对方不是 SSH、地址不让连：取不到主机公钥，不当成「主机没有公钥」。"""

    status_code = 400
    kind = "ssh_host_unreachable"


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
            raise InvalidSite(f"不认识的网站来源：{source!r}") from exc
        ref = ref.strip()
        if not ref:
            raise InvalidSite("网站没有填")
        return cls(kind, ref)

    @classmethod
    def from_json(cls, raw: Mapping[str, object]) -> SiteRef:
        return cls.of(str(raw.get("source") or ""), str(raw.get("ref") or ""))

    def to_json(self) -> dict[str, str]:
        return {"source": self.source.value, "ref": self.ref}


class CodeHost(StrEnum):
    """令牌按网站的规矩带（下发领域的 EgressBindings）：git 和接口一份令牌都能用。"""

    GITHUB = "github"
    GITLAB = "gitlab"


#: 主机名（RFC 1123 标签，小写）或 IPv4。★ 不收 * ? ! 空格这类字符：主机名会写进 ssh 的
#: config（Match host）、known_hosts 和 egress 的绑定，带模式字符就成了「匹配一批主机」
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"^(?=.{{1,253}}$){_LABEL}(?:\.{_LABEL})*$")


def _host(raw: str) -> str:
    name = raw.strip().lower().rstrip(".")
    if not _HOST.match(name):
        raise InvalidSite(f"主机名不合法：{raw!r}（只填主机名，如 gitlab.example.com）")
    return name


@dataclass(frozen=True)
class SshEndpoint:
    host: str
    port: int = 22

    @classmethod
    def parse(cls, host: str, port: int = 22) -> SshEndpoint:
        name = _host(host)
        if not 1 <= int(port) <= 65535:
            raise InvalidSite(f"端口不合法：{port}")
        return cls(name, int(port))

    @classmethod
    def of_text(cls, text: str) -> SshEndpoint:
        """「主机」或「主机:端口」。"""
        host, sep, port = text.strip().rpartition(":")
        if not sep:
            return cls.parse(text)
        try:
            return cls.parse(host, int(port))
        except ValueError as exc:
            raise InvalidSite(f"端口不合法：{port!r}") from exc

    @property
    def known_hosts_name(self) -> str:
        """known_hosts 里这台主机的写法：22 端口只写主机名，别的写成 [主机]:端口。"""
        return self.host if self.port == 22 else f"[{self.host}]:{self.port}"

    def __str__(self) -> str:
        return self.host if self.port == 22 else f"{self.host}:{self.port}"


#: 主机公钥只收这几种（ssh-keyscan -t ed25519,ecdsa,rsa 取回来的）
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
    """OpenSSH 的 SHA256 指纹：公钥数据的 sha256，base64 去掉末尾的 =。"""
    digest = hashlib.sha256(base64.b64decode(blob_b64)).digest()
    return "SHA256:" + base64.b64encode(digest).decode().rstrip("=")


@dataclass(frozen=True)
class HostKeys:
    """一台主机的公钥：known_hosts 格式的几行（主机名 类型 公钥），每行一个指纹。"""

    lines: tuple[str, ...]

    @classmethod
    def of(cls, endpoint: SshEndpoint, keys: Iterable[str]) -> HostKeys:
        """「类型 公钥」或 known_hosts 行（第一列不管是什么）→ 这台主机的 known_hosts 行。

        校验类型认识、公钥是 base64；重复的去掉，按类型排好。
        """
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
        """[(类型, 指纹)]：页面「技术细节」里显示。"""
        return [(line.split()[1], fingerprint_of(line.split()[2])) for line in self.lines]

    @property
    def fingerprints(self) -> tuple[str, ...]:
        return tuple(fp for _, fp in self.entries())

    def same_as(self, other: HostKeys) -> bool:
        """同一组主机公钥（不看主机名那一列）。"""
        return {x.split(maxsplit=1)[1] for x in self.lines} == {
            x.split(maxsplit=1)[1] for x in other.lines
        }

    def empty(self) -> bool:
        return not self.lines


@dataclass(frozen=True)
class RepoInstance:
    """coderepo 接入的一个实例：名称、地址、SSH 地址、能不能建账号和代管公钥、连接是否正常。"""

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
        """SSH 地址「主机:端口」→ SshEndpoint；认不出来为空。SSH 密钥按它对上实例。"""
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
    """一个网站。

    ssh：SSH 连它的主机和端口（没有 SSH 地址的为空，SSH 密钥用不了它）；http_hosts：令牌、账号密码
    注入到哪几台主机（GitHub 的接口在 api.github.com）；code_host：令牌按代码托管的规矩带，为空就按
    用户选的方式带；add_key_url：页面上「去添加公钥」的地址。
    """

    ref: SiteRef
    name: str
    ssh: SshEndpoint | None
    http_hosts: tuple[str, ...]
    code_host: CodeHost | None = None
    add_key_url: str | None = None
    #: coderepo 实例：实例 id、能不能代管公钥、连接是否正常
    instance_id: str | None = None
    can_manage_keys: bool = False
    healthy: bool = True

    @property
    def source(self) -> SiteSource:
        return self.ref.source

    @classmethod
    def custom(cls, endpoint: SshEndpoint) -> Site:
        """用户填的其他地址。"""
        return cls(
            ref=SiteRef(SiteSource.CUSTOM, str(endpoint)),
            name=str(endpoint),
            ssh=endpoint,
            http_hosts=(endpoint.host,),
        )

    @classmethod
    def unknown(cls, ref: SiteRef) -> Site:
        """认不出来的（coderepo 连不上、实例断开了）：只显示编号，页面上标连不上。"""
        name = f"代码仓库实例 {ref.ref}" if ref.source is SiteSource.CODEREPO else ref.ref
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
