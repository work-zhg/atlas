"""口令放哪：每个服务一个（迁移另一个）K8s Secret，挂成文件给它的容器。

atlas-db-<服务>           现在用哪个运行账号、它的口令        常驻的容器挂它
atlas-db-<服务>-migrate   迁移账号                          只有迁移的容器挂它
atlas-redis-<服务>        Redis 账号
atlas-oss-<名字>          对象存储现在用哪个账号、它的口令
"""

from __future__ import annotations

import base64
from dataclasses import dataclass
from typing import Protocol

from atlas_kube import KubeError, KubeNamespace

__all__ = [
    "Credential",
    "KubeVault",
    "Vault",
    "database_secret",
    "migrate_secret",
    "redis_secret",
    "storage_secret",
]


@dataclass(frozen=True)
class Credential:
    username: str
    password: str

    def __repr__(self) -> str:  # 口令不进日志、不进报错
        return f"Credential({self.username!r})"


def database_secret(service: str) -> str:
    return f"atlas-db-{service}"


def migrate_secret(service: str) -> str:
    return f"atlas-db-{service}-migrate"


def redis_secret(service: str) -> str:
    return f"atlas-redis-{service}"


def storage_secret(name: str) -> str:
    return f"atlas-oss-{name}"


class Vault(Protocol):
    async def read(self, name: str) -> Credential | None: ...
    async def write(self, name: str, credential: Credential) -> None: ...


class KubeVault:
    def __init__(self, namespace: KubeNamespace) -> None:
        self._ns = namespace

    async def read(self, name: str) -> Credential | None:
        try:
            data = (await self._ns.call("GET", f"secrets/{name}")).json().get("data") or {}
        except KubeError as exc:
            if exc.status == 404:
                return None
            raise
        if "username" not in data or "password" not in data:
            return None
        return Credential(_plain(data["username"]), _plain(data["password"]))

    async def write(self, name: str, credential: Credential) -> None:
        """账号和口令一次写完：不会出现「新账号配旧口令」。"""
        body = {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {"name": name, "labels": {"app": "atlas-accounts"}},
            "stringData": {"username": credential.username, "password": credential.password},
        }
        try:
            await self._ns.call("PUT", f"secrets/{name}", body=body)
        except KubeError as exc:
            if exc.status != 404:
                raise
            await self._ns.call("POST", "secrets", body=body)


def _plain(value: str) -> str:
    return base64.b64decode(value).decode()
