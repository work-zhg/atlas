"""CredentialBinding：一份凭据和它适用的主机，以及翻成 Credential Vault 请求体的 vault_body。

请求发往这些主机时，egress 按 auth 指定的方式注入：basic（Authorization: Basic）、bearer
（Authorization: Bearer）、api_key（凭据放进一个请求头）、custom_headers（同时放进几个请求头，
如 GitLab 的 git 要 Basic、接口认 PRIVATE-TOKEN）。凭据值只出现在这里和写入请求里，egress 的
读接口不返回它。

★ 同一台主机只能有一个绑定：egress 拒收「能匹配同一个请求」的两个绑定。
"""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from typing import Any, Literal

from pydantic import SecretStr

__all__ = ["CredentialBinding", "vault_body"]

BindingAuth = Literal["basic", "bearer", "api_key", "custom_headers"]


@dataclass(frozen=True)
class CredentialBinding:
    name: str
    hosts: tuple[str, ...]
    auth: BindingAuth
    secret: SecretStr = field(repr=False)
    #: api_key 注入到哪个请求头
    header: str | None = None
    #: custom_headers：(请求头, 整个值)；第一个也放在 secret 里
    headers: tuple[tuple[str, SecretStr], ...] = field(default=(), repr=False)

    def __post_init__(self) -> None:
        if not self.hosts:
            raise ValueError(f"凭据 {self.name} 没有适用的主机")
        if self.auth == "api_key" and not self.header:
            raise ValueError(f"凭据 {self.name} 是 api_key，要给出注入的请求头")
        if self.auth == "custom_headers" and not self.headers:
            raise ValueError(f"凭据 {self.name} 是 custom_headers，要给出请求头")

    @classmethod
    def basic(
        cls, name: str, hosts: list[str], username: str, token: SecretStr
    ) -> CredentialBinding:
        """git over HTTPS 就是这一种。Vault 要预先 base64 编码的 user:password。"""
        return cls(name, tuple(hosts), "basic", SecretStr(_basic(username, token)))

    @classmethod
    def bearer(cls, name: str, hosts: list[str], token: SecretStr) -> CredentialBinding:
        return cls(name, tuple(hosts), "bearer", token)

    @classmethod
    def api_key(
        cls, name: str, hosts: list[str], key: SecretStr, *, header: str
    ) -> CredentialBinding:
        return cls(name, tuple(hosts), "api_key", key, header=header)

    @classmethod
    def custom_headers(
        cls, name: str, hosts: list[str], headers: list[tuple[str, SecretStr]]
    ) -> CredentialBinding:
        """几个请求头一起注入，值是整个请求头的值（Basic 要自己拼好 "Basic …"）。"""
        return cls(name, tuple(hosts), "custom_headers", headers[0][1], headers=tuple(headers))

    @staticmethod
    def basic_value(username: str, token: SecretStr) -> SecretStr:
        """custom_headers 里的 Authorization: Basic 整个值。"""
        return SecretStr(f"Basic {_basic(username, token)}")

    def credentials_json(self) -> list[dict[str, Any]]:
        if self.auth == "custom_headers":
            return [
                _credential(f"{self.name}-{i}", value) for i, (_, value) in enumerate(self.headers)
            ]
        return [_credential(self.name, self.secret)]

    def binding_json(self) -> dict[str, Any]:
        auth: dict[str, Any]
        if self.auth == "custom_headers":
            auth = {
                "type": "customHeaders",
                "headers": [
                    {"name": header, "credential": f"{self.name}-{i}"}
                    for i, (header, _) in enumerate(self.headers)
                ],
            }
        elif self.auth == "api_key":
            auth = {"type": "apiKey", "name": self.header, "credential": self.name}
        else:
            auth = {"type": self.auth, "credential": self.name}
        return {"name": self.name, "match": {"hosts": list(self.hosts)}, "auth": auth}


def _basic(username: str, token: SecretStr) -> str:
    return base64.b64encode(f"{username}:{token.get_secret_value()}".encode()).decode()


def _credential(name: str, value: SecretStr) -> dict[str, Any]:
    return {"name": name, "source": {"type": "inline", "value": value.get_secret_value()}}


def vault_body(bindings: list[CredentialBinding]) -> dict[str, Any]:
    """整份写入 Credential Vault 的请求体（POST /credential-vault）。"""
    return {
        "credentials": [c for b in bindings for c in b.credentials_json()],
        "bindings": [b.binding_json() for b in bindings],
    }
