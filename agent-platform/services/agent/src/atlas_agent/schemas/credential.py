from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from atlas_servicekit import Said
from pydantic import BaseModel, ConfigDict, Field

from ..credentials.repo.client import RepoAccountState
from ..db.models import RegistrationState

__all__ = [
    "AgentRepoAccountIn",
    "AgentRepoAccountOut",
    "CredentialIn",
    "CredentialListOut",
    "CredentialOut",
    "CredentialOwnerOut",
    "CredentialOwnersOut",
    "CredentialPatchIn",
    "CredentialRegistrationOut",
    "CredentialSiteOut",
    "CredentialSummaryOut",
    "OwnerSettingIn",
    "RegisterIn",
    "RepoAccountOut",
    "RepoInstanceOut",
    "RepoOverviewOut",
    "SharedCredentialOut",
    "SiteListOut",
    "SshInspectIn",
    "SshInspectOut",
]

CredentialKindName = Literal["ssh", "token", "password", "env", "file"]
type SiteSourceName = Literal["builtin", "coderepo", "custom"]
type KeyOrigin = Literal["import", "generate"]
type TokenHow = Literal["bearer", "basic", "header"]


class SiteRefIn(BaseModel):
    """凭据用于哪个网站：来源 + 来源里的编号（常见站点的名字 / coderepo 实例 id / 主机[:端口]）。"""

    source: SiteSourceName
    ref: str = Field(min_length=1, max_length=300)


class CredentialSiteOut(BaseModel):
    """一个网站。用在凭据上时，SSH 的那几个带主机身份：changed = 身份变了，这一轮暂停它的 SSH。

    (source, ref) 是它的标识，原样交回 sites 就是选它。
    """

    source: SiteSourceName
    ref: str
    name: str
    ssh: str | None = None
    hosts: list[str] = []
    code_host: bool = False
    add_key_url: str | None = None
    instance_id: str | None = None
    can_manage_keys: bool = False
    healthy: bool = True
    changed: bool = False
    fingerprints: list[str] = []
    pending: list[str] = []


class SiteListOut(BaseModel):
    data: list[CredentialSiteOut]
    error: Said | None = None


class CredentialRegistrationOut(BaseModel):
    """SSH 密钥登记到了哪个代码仓库账号上（credentials/code-credentials-repo.html）。"""

    id: UUID
    instance_id: str
    instance_name: str
    username: str
    version: int
    state: RegistrationState
    error: Said | None = None


class CredentialOut(BaseModel):
    id: UUID
    kind: CredentialKindName
    name: str
    enabled: bool
    version: int
    sites: list[CredentialSiteOut] = []
    key_type: str | None = None
    fingerprint: str | None = None
    public_key: str | None = None
    source: KeyOrigin | None = None
    repo: bool = False
    tail: str | None = None
    how: TokenHow | None = None
    username: str | None = None
    header: str | None = None
    secret: bool | None = None
    value: str | None = None
    path: str | None = None
    lines: int | None = None
    note: str | None = None
    created_at: datetime
    updated_at: datetime
    last_used_at: datetime | None = None
    registrations: list[CredentialRegistrationOut] = []


class SharedCredentialOut(CredentialOut):
    """「我的凭据」下面只读列出的共享凭据：被主体自己同一个位置的那条覆盖了就划掉。"""

    overridden_by: str | None = None
    partial: bool = False


class CredentialOwnerOut(BaseModel):
    """一个主体。kind = me | shared | agent；ref 是接口里 owner 参数的写法。"""

    kind: Literal["me", "shared", "agent"]
    ref: str
    name: str
    count: int = 0
    can_manage: bool = True
    agent_id: UUID | None = None
    avatar_key: str | None = None
    use_shared: bool | None = None


class CredentialOwnersOut(BaseModel):
    """凭据管理的左侧：我、我是所有者的数字员工（以自己的身份运行的）、共享（人人能看，管理员能改）。"""

    me: CredentialOwnerOut
    agents: list[CredentialOwnerOut]
    shared: CredentialOwnerOut


class CredentialListOut(BaseModel):
    owner: CredentialOwnerOut
    data: list[CredentialOut]
    shared: list[SharedCredentialOut] = []


class CredentialIn(BaseModel):
    """添加一条。按类型填：

    ssh       sites；粘贴 private_key（+ passphrase）或 generate；可选 register（登记到这些
              coderepo 实例上的账号）
    token     name、sites、secret；非代码托管网站选 how（bearer | basic + username |
              header + header）
    password  name、sites（一个）、username、secret
    env       name（变量名）、secret（值）、secret_flag（机密）
    file      name（~/ 开头的路径）、secret（内容）、note
    """

    kind: CredentialKindName
    name: str | None = Field(None, max_length=256)
    sites: list[SiteRefIn] | None = Field(None, max_length=16)
    secret: str | None = Field(None, max_length=70_000)
    private_key: str | None = Field(None, max_length=20_000)
    passphrase: str | None = Field(None, max_length=1024)
    generate: bool = False
    username: str | None = Field(None, max_length=128)
    how: TokenHow | None = None
    header: str | None = Field(None, max_length=64)
    secret_flag: bool | None = None
    note: str | None = Field(None, max_length=256)
    register_to: list[str] = Field(default_factory=list, max_length=8, alias="register")

    model_config = ConfigDict(populate_by_name=True)


class CredentialPatchIn(BaseModel):
    """修改：不给的字段不改；secret 不填 = 原文不改。enabled 单独给 = 启用 / 停用。"""

    enabled: bool | None = None
    name: str | None = Field(None, max_length=256)
    sites: list[SiteRefIn] | None = Field(None, max_length=16)
    secret: str | None = Field(None, max_length=70_000)
    username: str | None = Field(None, max_length=128)
    how: TokenHow | None = None
    header: str | None = Field(None, max_length=64)
    secret_flag: bool | None = None
    note: str | None = Field(None, max_length=256)


class SshInspectIn(BaseModel):
    private_key: str = Field(max_length=20_000)
    passphrase: str | None = Field(None, max_length=1024)


class SshInspectOut(BaseModel):
    key_type: str
    fingerprint: str
    comment: str
    public_key: str


class OwnerSettingIn(BaseModel):
    use_shared: bool


class CredentialSummaryOut(BaseModel):
    """智能体编辑页「高级设置 › 访问权限」下的一行摘要。"""

    acts_as_itself: bool
    count: int = 0
    use_shared: bool = True
    can_manage: bool = False
    owner_ref: str | None = None


class RepoInstanceOut(BaseModel):
    """coderepo 接入的一个实例。"""

    id: str
    name: str
    kind: str
    base_url: str
    ssh_endpoint: str | None
    can_create: bool
    can_manage_keys: bool
    healthy: bool


class RepoAccountOut(BaseModel):
    instance_id: str
    instance_name: str
    username: str
    state: RepoAccountState
    created_by_platform: bool
    external: bool | None = None


class RepoOverviewOut(BaseModel):
    """凭据管理页顶部：这个主体在各实例上的账号。enabled 为假 = 没接入代码仓库，页面不显示。"""

    enabled: bool
    instances: list[RepoInstanceOut] = []
    accounts: list[RepoAccountOut] = []
    error: Said | None = None


class AgentRepoAccountIn(BaseModel):
    instance_id: str = Field(min_length=1, max_length=64)
    username: str | None = Field(None, max_length=100)


class AgentRepoAccountOut(BaseModel):
    """一键建账号的结果：账号、作为数字员工凭据的那把 SSH 密钥、公钥登记。

    登记失败也返回（页面上能重试）。"""

    account: RepoAccountOut
    credential: CredentialOut
    registration: CredentialRegistrationOut


class RegisterIn(BaseModel):
    instance_id: str = Field(min_length=1, max_length=64)
