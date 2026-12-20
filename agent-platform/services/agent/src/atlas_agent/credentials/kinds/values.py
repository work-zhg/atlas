"""类型领域的值对象（c4-model/agent/credentials/code-credentials-kinds.html）。

    CredentialKind   五种：ssh、token、password、env、file
    DeliveryRoute    怎么到智能体手里：HOME_FILE（SSH、文件）、ENV（环境变量）、
                     EGRESS（令牌、账号密码）
    Slot             凭据占的位置：env:变量名、file:~/路径、ssh:主机:端口、http:主机
    Draft            用户填的一份（新建或修改）；Current：修改时这条凭据现在的公开信息
    Validated        校验通过的结果：公开信息、原文、占的槽、用于的网站

★ Slot 放在这里（类型领域）而不是凭据库：槽由类型规则算出，凭据库和生效领域只比较它；放在凭据库
  的话类型领域要反过来依赖凭据库。
"""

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
        """path：~/ 开头。"""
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
        """ssh 槽 → 主机和端口。"""
        host, port = self.target.rsplit(":", 1)
        return SshEndpoint(host, int(port))

    def __str__(self) -> str:
        return self.text


@dataclass(frozen=True)
class Draft:
    """用户填的一份。新建时缺什么由规则报错；修改时为 None 的字段表示「不改」。

    sites 是网站领域解析好的 Site（类型领域不连网、不查库）；secret 是令牌、密码、变量值、文件内容
    或粘贴的私钥。
    """

    name: str | None = None
    sites: tuple[Site, ...] | None = None
    secret: SecretStr | None = field(default=None, repr=False)
    passphrase: SecretStr | None = field(default=None, repr=False)
    username: str | None = None
    #: 令牌的带法（非代码托管网站）：bearer | basic | header
    how: str | None = None
    header: str | None = None
    #: 环境变量：是不是机密
    secret_flag: bool | None = None
    note: str | None = None


@dataclass(frozen=True)
class Current:
    """修改时这条凭据现在的样子（规则据此补上没改的部分）。"""

    name: str
    public: dict[str, Any]
    sites: tuple[SiteRef, ...]
    has_secret: bool


@dataclass(frozen=True)
class Validated:
    """校验通过：public 给页面（修改时只含改了的键）、secret 交 KMS（None = 原文不变；clear_secret =
    不再保管原文，比如环境变量从机密改成非机密）。slots、sites 为 None = 修改时没改网站，
    沿用现在的。
    """

    name: str
    public: dict[str, Any]
    slots: tuple[Slot, ...] | None
    sites: tuple[SiteRef, ...] | None = ()
    secret: SecretStr | None = field(default=None, repr=False)
    clear_secret: bool = False
