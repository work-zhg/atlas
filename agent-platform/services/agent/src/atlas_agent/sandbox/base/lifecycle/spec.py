from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from pydantic import SecretStr

from ..network.policy import NetworkPolicy

__all__ = [
    "LABEL_PREFIX",
    "SANDBOX_LABEL",
    "TEMPLATE_CODE",
    "TENANT_LABEL",
    "CreateSpec",
    "Labels",
    "Resources",
    "Volume",
]

LABEL_PREFIX = "atlas."
SANDBOX_LABEL = "atlas.sandbox"
TENANT_LABEL = "atlas.tenant"
MANAGED: Mapping[str, str] = MappingProxyType({"atlas.managed": "true"})

_LABEL_VALUE = re.compile(r"^(?:[A-Za-z0-9](?:[-A-Za-z0-9_.]{0,61}[A-Za-z0-9])?)?$")
_LABEL_NAME = re.compile(r"^[a-z0-9](?:[-a-z0-9_.]{0,48}[a-z0-9])?$")
TEMPLATE_CODE = re.compile(r"^[a-z0-9](?:[-a-z0-9]{0,61}[a-z0-9])?$")
_ENV_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class Labels:
    pairs: Mapping[str, str] = field(default_factory=lambda: MappingProxyType(dict(MANAGED)))

    @classmethod
    def of(cls, **pairs: str) -> Labels:
        out = dict(MANAGED)
        for name, value in pairs.items():
            out[LABEL_PREFIX + _checked_name(name)] = _checked_value(name, value)
        return cls(MappingProxyType(out))

    def with_sandbox(self, sandbox_uuid: str) -> Labels:
        value = _checked_value("sandbox", sandbox_uuid)
        return Labels(MappingProxyType({**self.pairs, SANDBOX_LABEL: value}))

    def with_tenant(self, tenant_uuid: str) -> Labels:
        value = _checked_value("tenant", tenant_uuid)
        return Labels(MappingProxyType({**self.pairs, TENANT_LABEL: value}))

    def as_dict(self) -> dict[str, str]:
        return dict(self.pairs)


def _checked_name(name: str) -> str:
    if not _LABEL_NAME.match(name):
        raise ValueError(f"标签名不合法：{name!r}")
    return name


def _checked_value(name: str, value: str) -> str:
    if not isinstance(value, str) or not _LABEL_VALUE.match(value):
        raise ValueError(
            f"标签 {name} 的值不合法（≤63 个字符，只含字母数字和 -_.，字母数字开头结尾）：{value!r}"
        )
    return value


@dataclass(frozen=True)
class Volume:
    name: str
    claim: str
    sub_path: str
    mount_path: str
    read_only: bool = False


@dataclass(frozen=True)
class Resources:
    cpu_request: str
    cpu_limit: str
    memory_request: str
    memory_limit: str
    ephemeral_storage_limit: str = ""


@dataclass(frozen=True)
class CreateSpec:
    template: str
    image: str
    entrypoint: tuple[str, ...]
    network: NetworkPolicy
    resources: Resources
    env: Mapping[str, str] = field(default_factory=dict)
    secret_env: Mapping[str, SecretStr] = field(default_factory=dict)
    service_token_env: str | None = None
    volumes: tuple[Volume, ...] = ()
    labels: Labels = field(default_factory=Labels)

    def __post_init__(self) -> None:
        if not TEMPLATE_CODE.match(self.template):
            raise ValueError(f"模板 code 不合法：{self.template!r}")
        if not self.image:
            raise ValueError("镜像不能为空")
        if not isinstance(self.network, NetworkPolicy):
            raise TypeError("CreateSpec.network 必填：每个沙箱都带出站策略")
        names = [*self.env, *self.secret_env]
        if self.service_token_env:
            names.append(self.service_token_env)
        bad = [n for n in names if not _ENV_NAME.match(n)]
        if bad:
            raise ValueError(f"环境变量名不合法：{bad}")
        dup = {n for n in names if names.count(n) > 1}
        if dup:
            raise ValueError(f"环境变量重复（普通、机密、服务令牌之间不能同名）：{sorted(dup)}")
        mounts = [v.mount_path for v in self.volumes]
        if len(set(mounts)) != len(mounts):
            raise ValueError(f"挂载点重复：{mounts}")
