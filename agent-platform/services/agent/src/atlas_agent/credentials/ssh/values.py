"""SSH 密钥领域的值对象和错误（c4-model/agent/credentials/code-credentials-ssh-key.html）。

CredentialOwner   凭据归谁：和会话的文件主体是同一个（以人为权限是本人，以数字员工为权限是
                  数字员工）
SshEndpoint       主机 + 端口（主机名小写、只收主机名或 IPv4，不收 ssh 的模式字符）
HostKeys          一台主机核对过的公钥：known_hosts 的几行和各自的指纹
KeyPair           新生成的一对密钥：公钥一行、私钥（SecretStr）、公钥指纹
SshMaterial       交给下发领域的一把：编号、版本、主机、核对过的主机公钥、私钥原文
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import re
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any
from uuid import UUID

from pydantic import SecretStr

from ...errors import AppError, Conflict, NotFound

__all__ = [
    "CredentialOwner",
    "HostKeyMismatch",
    "HostKeys",
    "HostUnreachable",
    "InvalidEndpoint",
    "KeyPair",
    "OwnerKind",
    "SshEndpoint",
    "SshKeyExists",
    "SshKeyNotFound",
    "SshMaterial",
    "fingerprint_of",
]


class SshKeyNotFound(NotFound):
    kind = "ssh_key_not_found"


class SshKeyExists(Conflict):
    """同一个主体在同一台主机上已经有一把。"""

    kind = "ssh_key_exists"


class InvalidEndpoint(AppError):
    status_code = 400
    kind = "invalid_ssh_host"


class HostUnreachable(AppError):
    """连不上、超时、对方不是 SSH：核对不了，不当成「主机没有公钥」。"""

    status_code = 400
    kind = "ssh_host_unreachable"


class HostKeyMismatch(AppError):
    """重取到的主机公钥和用户核对过的指纹对不上：可能有人冒充，也可能主机刚换了钥匙。"""

    status_code = 409
    kind = "ssh_host_key_mismatch"


class OwnerKind(StrEnum):
    PERSON = "person"
    DIGITAL_EMPLOYEE = "digital_employee"


@dataclass(frozen=True)
class CredentialOwner:
    """凭据归谁。管理页面按它查；下发时由会话算出（of）。

    agent_uuid：数字员工所属的智能体（判谁能管）；下发时用不到，of 不填。
    """

    subject_uuid: UUID
    kind: OwnerKind
    agent_uuid: UUID | None = None

    @classmethod
    def person(cls, uid: UUID) -> CredentialOwner:
        return cls(uid, OwnerKind.PERSON)

    @classmethod
    def employee(cls, agent: Any) -> CredentialOwner:
        """agent：智能体行（db.models.Agent），digital_employee_uid 不能为空。"""
        assert agent.digital_employee_uid is not None
        return cls(agent.digital_employee_uid, OwnerKind.DIGITAL_EMPLOYEE, agent.agent_uuid)

    @classmethod
    def of(cls, thread: Any) -> CredentialOwner:
        """会话的文件主体（thread.owner_uuid / owner_kind，建会话时定、子会话照搬根会话）。"""
        kind = OwnerKind.DIGITAL_EMPLOYEE if thread.owned_by_agent else OwnerKind.PERSON
        return cls(thread.owner_uuid, kind)


#: 主机名（RFC 1123 标签，小写）或 IPv4。★ 不收 * ? ! 空格这类字符：主机名会写进 ssh 的
#: config（Match host）和 known_hosts，带模式字符就成了「匹配一批主机」
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_HOST = re.compile(rf"^(?=.{{1,253}}$){_LABEL}(?:\.{_LABEL})*$")


@dataclass(frozen=True)
class SshEndpoint:
    host: str
    port: int = 22

    @classmethod
    def parse(cls, host: str, port: int = 22) -> SshEndpoint:
        name = host.strip().lower().rstrip(".")
        if not _HOST.match(name):
            raise InvalidEndpoint(f"主机名不合法：{host!r}（只填主机名，如 gitlab.example.com）")
        if not 1 <= int(port) <= 65535:
            raise InvalidEndpoint(f"端口不合法：{port}")
        return cls(name, int(port))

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
    def parse(cls, endpoint: SshEndpoint, lines: Iterable[str]) -> HostKeys:
        """校验每一行：主机名对得上、类型认识、公钥是 base64。重复的去掉，按类型排好。"""
        out: dict[str, str] = {}
        for raw in lines:
            parts = raw.split()
            if len(parts) < 3:
                continue
            name, kind, blob = parts[:3]
            if name != endpoint.known_hosts_name or kind not in _HOST_KEY_TYPES:
                continue
            try:
                base64.b64decode(blob, validate=True)
            except (binascii.Error, ValueError):
                continue
            out[f"{kind} {blob}"] = f"{name} {kind} {blob}"
        return cls(tuple(out[k] for k in sorted(out)))

    @classmethod
    def from_text(cls, text: str) -> HostKeys:
        return cls(tuple(x for x in text.splitlines() if x.strip()))

    def text(self) -> str:
        return "\n".join(self.lines)

    def entries(self) -> list[tuple[str, str]]:
        """[(类型, 指纹)]：给用户核对。"""
        return [(line.split()[1], fingerprint_of(line.split()[2])) for line in self.lines]

    @property
    def fingerprints(self) -> tuple[str, ...]:
        return tuple(fp for _, fp in self.entries())

    def matches(self, confirmed: Iterable[str]) -> bool:
        """用户核对过的指纹（至少一个）都在里面。"""
        wanted = set(confirmed)
        return bool(wanted) and wanted <= set(self.fingerprints)

    def only(self, confirmed: Iterable[str]) -> HostKeys:
        """只留用户核对过的那几把：没核对的类型不写进 known_hosts（不给冒充者留一种算法的口子）。"""
        wanted = set(confirmed)
        return HostKeys(tuple(x for x in self.lines if fingerprint_of(x.split()[2]) in wanted))


@dataclass(frozen=True)
class KeyPair:
    public_key: str
    private: SecretStr
    fingerprint: str


@dataclass(frozen=True)
class SshMaterial:
    """交给下发领域的一把密钥。私钥包在 SecretStr 里：打印、记日志都不会露出来。"""

    key_uuid: UUID
    version: int
    endpoint: SshEndpoint
    host_keys: HostKeys
    private: SecretStr
