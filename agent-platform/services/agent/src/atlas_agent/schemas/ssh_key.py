"""SSH 密钥接口的形状（c4-model/agent/credentials/code-credentials-ssh-key.html）。

★ 没有私钥：不能下载，接口里也不出现密文。
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field

__all__ = [
    "HostKeyOut",
    "HostProbeIn",
    "HostProbeOut",
    "HostTrustIn",
    "SshKeyCreateIn",
    "SshKeyEventListOut",
    "SshKeyEventOut",
    "SshKeyListOut",
    "SshKeyOut",
    "SshKeyPatchIn",
]


class HostKeyOut(BaseModel):
    #: ssh-ed25519 · ecdsa-sha2-nistp256 · ssh-rsa …
    type: str
    #: SHA256:…（和 GitLab「帮助 → 实例配置」页上列的写法一样）
    fingerprint: str


class HostProbeIn(BaseModel):
    host: str = Field(max_length=253)
    port: int = 22


class HostProbeOut(BaseModel):
    host: str
    port: int
    host_keys: list[HostKeyOut]


class SshKeyCreateIn(BaseModel):
    name: str = Field(max_length=64)
    host: str = Field(max_length=253)
    port: int = 22
    #: 用户核对过的主机公钥指纹（第一步返回的），服务端重取一次比对
    confirmed: list[str] = Field(min_length=1, max_length=8)


class SshKeyPatchIn(BaseModel):
    enabled: bool


class HostTrustIn(BaseModel):
    confirmed: list[str] = Field(min_length=1, max_length=8)


class SshKeyOut(BaseModel):
    id: UUID
    name: str
    host: str
    port: int
    #: OpenSSH 一行，贴到 GitLab
    public_key: str
    fingerprint: str
    enabled: bool
    #: 第几版私钥（重新生成一次加 1）
    version: int
    host_keys: list[HostKeyOut]
    created_at: datetime
    updated_at: datetime
    #: 最近一次下发到沙箱的时间；没下发过为空
    last_delivered_at: datetime | None = None


class SshKeyListOut(BaseModel):
    data: list[SshKeyOut]


class SshKeyEventOut(BaseModel):
    id: UUID
    key_id: UUID
    #: created | disabled | enabled | rekeyed | host_trusted | deleted
    kind: str
    key_name: str
    endpoint: str
    fingerprint: str
    actor_id: UUID
    #: 做的人的名字（取不到为空）
    actor_name: str = ""
    at: datetime


class SshKeyEventListOut(BaseModel):
    data: list[SshKeyEventOut]
