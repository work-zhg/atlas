"""凭据管理接口的形状（c4-model/agent/credentials/design-credentials.html）。

★ 不出现原文和密文：页面只看公开信息（指纹、公钥、末四位、用户名、非机密的变量值、路径……）。
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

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
#: 网站从哪来：平台内置的常见站点、代码仓库实例、自己填的主机
type SiteSourceName = Literal["builtin", "coderepo", "custom"]
#: SSH 密钥是粘贴进来的，还是平台生成的
type KeyOrigin = Literal["import", "generate"]
#: 令牌怎么带
type TokenHow = Literal["bearer", "basic", "header"]
#: 公钥登记：登记好了、没登记上、要删还没删掉（代码仓库连不上，维护任务会再删）
type RegistrationState = Literal["registered", "failed", "delete_pending"]
#: 代码仓库账号：能用；邀请已发、等他接受
type RepoAccountState = Literal["linked", "invited"]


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
    #: 令牌按网站的规矩带（不用选带法）
    code_host: bool = False
    add_key_url: str | None = None
    #: coderepo 实例：能不能代管公钥、连接是否正常
    instance_id: str | None = None
    can_manage_keys: bool = False
    healthy: bool = True
    changed: bool = False
    #: 记住的、新取到的主机公钥指纹（身份变了时页面「技术细节」里对照）
    fingerprints: list[str] = []
    pending: list[str] = []


class SiteListOut(BaseModel):
    data: list[CredentialSiteOut]
    #: 问 coderepo 时出的问题（连不上等）：只少了它的实例
    error: str | None = None


class CredentialRegistrationOut(BaseModel):
    """SSH 密钥登记到了哪个代码仓库账号上（credentials/code-credentials-repo.html）。"""

    id: UUID
    instance_id: str
    instance_name: str
    username: str
    #: 登记的是第几版（换了新的一对、旧版本还没删掉时会有两行）
    version: int
    state: RegistrationState
    error: str | None = None


class CredentialOut(BaseModel):
    id: UUID
    kind: CredentialKindName
    name: str
    enabled: bool
    version: int
    sites: list[CredentialSiteOut] = []
    # ── 公开信息（按类型有不同的几项）──
    #: ssh：ED25519 / RSA 4096 …、SHA256 指纹、公钥一行、来源、是不是建代码仓库账号时一起生成的
    key_type: str | None = None
    fingerprint: str | None = None
    public_key: str | None = None
    source: KeyOrigin | None = None
    repo: bool = False
    #: token：末四位、带法（代码托管网站不用选，为空）、basic 的用户名、自定义请求头
    tail: str | None = None
    how: TokenHow | None = None
    username: str | None = None
    header: str | None = None
    #: env：是不是机密、非机密的值
    secret: bool | None = None
    value: str | None = None
    #: file：路径、行数、备注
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
    #: 只覆盖了一部分网站（其余网站照样用共享的）
    partial: bool = False


class CredentialOwnerOut(BaseModel):
    """一个主体。kind = me | shared | agent；ref 是接口里 owner 参数的写法。"""

    kind: Literal["me", "shared", "agent"]
    ref: str
    name: str
    count: int = 0
    can_manage: bool = True
    #: 数字员工
    agent_id: UUID | None = None
    avatar_key: str | None = None
    #: 数字员工的「使用共享凭据」
    use_shared: bool | None = None


class CredentialOwnersOut(BaseModel):
    """凭据管理的左侧：我、我是所有者的数字员工（以自己的身份运行的）、共享（人人能看，管理员能改）。"""

    me: CredentialOwnerOut
    agents: list[CredentialOwnerOut]
    shared: CredentialOwnerOut


class CredentialListOut(BaseModel):
    owner: CredentialOwnerOut
    data: list[CredentialOut]
    #: 共享凭据（主体不是共享时给）：开着的那些，被覆盖的标出来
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
    #: 同时登记到这些 coderepo 实例上的账号（请求里写 register）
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

    #: 以使用者身份运行：用每个使用者自己的凭据，这里没有自己的
    acts_as_itself: bool
    count: int = 0
    use_shared: bool = True
    #: 当前用户能不能在凭据管理里设置（智能体的所有者）
    can_manage: bool = False
    owner_ref: str | None = None


class RepoInstanceOut(BaseModel):
    """coderepo 接入的一个实例。"""

    id: str
    name: str
    kind: str
    base_url: str
    #: 主机:端口；SSH 密钥按它对上实例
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
    #: 是不是外部用户（现取实例；连不上时为空）
    external: bool | None = None


class RepoOverviewOut(BaseModel):
    """凭据管理页顶部：这个主体在各实例上的账号。enabled 为假 = 没接入代码仓库，页面不显示。"""

    enabled: bool
    instances: list[RepoInstanceOut] = []
    accounts: list[RepoAccountOut] = []
    #: 现问 coderepo 时出的问题（连不上等）：页面提示，不挡凭据本身
    error: str | None = None


class AgentRepoAccountIn(BaseModel):
    instance_id: str = Field(min_length=1, max_length=64)
    #: 用户名；不填由 coderepo 按实例规则生成（atlas- 前缀）
    username: str | None = Field(None, max_length=100)


class AgentRepoAccountOut(BaseModel):
    """一键建账号的结果：账号、作为数字员工凭据的那把 SSH 密钥、公钥登记。

    登记失败也返回（页面上能重试）。"""

    account: RepoAccountOut
    credential: CredentialOut
    registration: CredentialRegistrationOut


class RegisterIn(BaseModel):
    instance_id: str = Field(min_length=1, max_length=64)
