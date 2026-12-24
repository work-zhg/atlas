"""内存里的 MinIO：账号、策略、一层一层的文件名，刚好够 atlas_accounts 和它的测试用。

代替 minio 的两个客户端（管理用的 MinioAdmin、读写用的 Minio）。每个请求都照挂着的策略判断许不许：
禁止的压过允许的，没提到的不许。没见过的条件直接报错，不猜。
★ 管不到的：策略在真的 MinIO 里收不收、它对规则的理解和这里是不是一样。
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any

from minio.credentials import Provider
from minio.error import MinioAdminException, S3Error

__all__ = ["Server"]


@dataclass
class User:
    password: str
    enabled: bool = True
    policy: str | None = None


@dataclass
class Item:
    object_name: str


@dataclass
class Server:
    root: str
    password: str
    users: dict[str, User] = field(default_factory=dict)
    policies: dict[str, dict[str, Any]] = field(default_factory=dict)
    buckets: dict[str, dict[str, bytes]] = field(default_factory=dict)

    def admin(self, *, credentials: Provider, **_: Any) -> Admin:
        """代替 MinioAdmin(…)。"""
        login = credentials.retrieve()
        return Admin(self, login.access_key, login.secret_key)

    def client(self, username: str, password: str) -> Client:
        """代替 Minio(…)。"""
        return Client(self, username, password)

    def knows(self, username: str, password: str) -> bool:
        if username == self.root:
            return password == self.password
        user = self.users.get(username)
        return user is not None and user.enabled and user.password == password

    def allows(self, username: str, action: str, resource: str, **context: str) -> bool:
        if username == self.root:
            return True
        attached = self.policies.get(self.users[username].policy or "", {"Statement": []})
        effects = {
            rule["Effect"]
            for rule in attached["Statement"]
            if any(_like(p, action) for p in rule["Action"])
            and any(_like(p, f"arn:aws:s3:::{resource}") for p in rule["Resource"])
            and _holds(rule.get("Condition", {}), context)
        }
        return effects == {"Allow"}


def _like(pattern: str, value: str) -> bool:
    """策略里的通配只有 * 和 ?，* 也跨目录。"""
    regex = re.escape(pattern).replace(r"\*", ".*").replace(r"\?", ".")
    return re.fullmatch(regex, value, re.DOTALL) is not None


def _holds(condition: dict[str, dict[str, list[str]]], context: dict[str, str]) -> bool:
    """每一条都要满足；一条里的几个值满足一个就行。"""
    same = {"StringLike": _like, "StringEquals": str.__eq__}
    return all(
        any(same[operator](wanted, context[key.removeprefix("s3:")]) for wanted in values)
        for operator, keys in condition.items()
        for key, values in keys.items()
    )


class Admin:
    def __init__(self, server: Server, username: str, password: str) -> None:
        self._server, self._username, self._password = server, username, password

    def _enter(self, *, anyone: bool = False) -> Server:
        if not self._server.knows(self._username, self._password):
            raise _admin_error("403", "InvalidAccessKeyId")
        if not anyone and self._username != self._server.root:
            raise _admin_error("403", "AccessDenied")
        return self._server

    def _user(self, name: str) -> User:
        users = self._enter().users
        if name not in users:
            raise _admin_error("404", "XMinioAdminNoSuchUser")
        return users[name]

    def account_info(self) -> str:
        self._enter(anyone=True)
        return json.dumps({"AccountName": self._username})

    def user_add(self, name: str, password: str) -> None:
        """已有的换口令、启用，挂着的策略不动。"""
        users = self._enter().users
        users[name] = User(password, policy=users[name].policy if name in users else None)

    def user_disable(self, name: str) -> None:
        self._user(name).enabled = False

    def user_remove(self, name: str) -> None:
        self._user(name)
        del self._server.users[name]

    def user_info(self, name: str) -> str:
        return json.dumps({"status": "enabled" if self._user(name).enabled else "disabled"})

    def policy_add(self, name: str, *, policy: dict[str, Any]) -> None:
        self._enter().policies[name] = json.loads(json.dumps(policy))

    def policy_info(self, name: str) -> str:
        policies = self._enter().policies
        if name not in policies:
            raise _admin_error("404", "XMinioAdminNoSuchPolicy")
        # 真的会重排清单里的顺序
        rules = [{**r, "Action": sorted(r["Action"])} for r in policies[name]["Statement"]]
        return json.dumps({**policies[name], "Statement": rules[::-1]})

    def policy_set(self, name: str, *, user: str) -> None:
        self.policy_info(name)
        self._user(user).policy = name


class Client:
    def __init__(self, server: Server, username: str, password: str) -> None:
        self._server, self._username, self._password = server, username, password

    def _allowed(self, action: str, resource: str, **context: str) -> bool:
        return self._server.knows(self._username, self._password) and self._server.allows(
            self._username, action, resource, **context
        )

    def _bucket(self, action: str, bucket: str, key: str) -> dict[str, bytes]:
        if not self._allowed(action, f"{bucket}/{key}"):
            raise _s3_error("AccessDenied", bucket, key)
        return self._server.buckets[bucket]

    def stat_object(self, bucket: str, key: str) -> Item:
        self.get_object(bucket, key)
        return Item(key)

    def get_object(self, bucket: str, key: str) -> BytesIO:
        files = self._bucket("s3:GetObject", bucket, key)
        if key not in files:
            # 列不了这个名字的，不告诉它「没有」
            told = self._allowed("s3:ListBucket", bucket, prefix=key, delimiter="")
            raise _s3_error("NoSuchKey" if told else "AccessDenied", bucket, key)
        return BytesIO(files[key])

    def put_object(self, bucket: str, key: str, data: BytesIO, length: int) -> None:
        self._bucket("s3:PutObject", bucket, key)[key] = data.read(length)

    def remove_object(self, bucket: str, key: str) -> None:
        self._bucket("s3:DeleteObject", bucket, key).pop(key, None)

    def list_objects(self, bucket: str, prefix: str, *, recursive: bool) -> Iterator[Item]:
        delimiter = "" if recursive else "/"
        if not self._allowed("s3:ListBucket", bucket, prefix=prefix, delimiter=delimiter):
            raise _s3_error("AccessDenied", bucket, prefix)
        found = {k for k in self._server.buckets[bucket] if k.startswith(prefix)}
        if not recursive:  # 下一层的目录只给一个名字，带着末尾的斜杠
            cut = len(prefix)
            found = {prefix + "".join(k[cut:].partition("/")[:2]) for k in found}
        return iter([Item(name) for name in sorted(found)])


def _admin_error(status: str, code: str) -> MinioAdminException:
    return MinioAdminException(status, json.dumps({"Code": code}))


def _s3_error(code: str, bucket: str, key: str) -> S3Error:
    return S3Error(
        response=None,  # type: ignore[arg-type]
        code=code,
        message=code,
        resource=key,
        request_id="",
        host_id="",
        bucket_name=bucket,
        object_name=key,
    )
