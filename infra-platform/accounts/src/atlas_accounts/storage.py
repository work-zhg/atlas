"""对象存储的账号：每个服务一个，只能碰自己的目录。只认 MinIO。

桶是大家共用的一个，靠目录分开：谁的目录长什么样，写在清单里（StorageGrant）。

    <服务>_a、<服务>_b   两个轮流用，和数据库一样：MinIO 的一个账号同一时间只有一个口令
    策略 <服务>          能碰哪些目录，两个账号都挂它

★ 对象存储没有长连接，每个请求各带各的签名：各副本都换到新账号以后，旧的马上就能停用。
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any
from urllib.parse import urlsplit

from minio.credentials import StaticProvider
from minio.error import MinioAdminException
from minio.minioadmin import MinioAdmin
from urllib3 import PoolManager, Retry, Timeout
from urllib3.exceptions import HTTPError

from .settings import StorageGrant
from .vault import Credential

__all__ = ["StorageAccounts", "pair", "policy"]

#: 一个编号（租户、用户、数字员工）。策略里只有 * 和 ? 两种通配，按长度和横线的位置对
_UUID = "-".join("?" * n for n in (8, 4, 4, 4, 12))
_READ = ["s3:GetObject"]
_CHANGE = [
    "s3:PutObject",
    "s3:DeleteObject",
    "s3:AbortMultipartUpload",
    "s3:ListMultipartUploadParts",
]


def pair(name: str) -> tuple[str, str]:
    """轮流用的两个账号。"""
    return f"{name}_a", f"{name}_b"


def policy(bucket: str, grant: StorageGrant) -> dict[str, Any]:
    """清单里的一段 → S3 的策略。★ 禁止的压过允许的，和先后无关。"""
    root = f"arn:aws:s3:::{bucket}"

    def rule(
        effect: str, actions: list[str], resources: list[str], **condition: Any
    ) -> dict[str, Any]:
        found = {"Effect": effect, "Action": actions, "Resource": resources}
        return {**found, "Condition": condition} if condition else found

    def globs(paths: tuple[str, ...]) -> list[str]:
        return [path.replace("{uuid}", _UUID) for path in paths]

    def objects(paths: tuple[str, ...]) -> list[str]:
        return [f"{root}/{g}" for g in globs(paths)]

    out = [
        rule("Allow", ["s3:GetBucketLocation"], [root]),
        rule("Allow", [*_READ, *_CHANGE], objects(grant.write)),
    ]
    if grant.read:
        out.append(rule("Allow", _READ, objects(grant.read)))
        out.append(rule("Deny", _CHANGE, objects(grant.read)))
    if grant.deny:
        out.append(rule("Deny", [*_READ, *_CHANGE], objects(grant.deny)))
    if "*" in grant.browse:
        out.append(rule("Allow", ["s3:ListBucket"], [root]))
    else:
        named = [g for g in globs((*grant.write, *grant.read, *grant.browse)) if g]
        out.append(rule("Allow", ["s3:ListBucket"], [root], StringLike={"s3:prefix": named}))
        if grant.deny:
            hidden = {"s3:prefix": globs(grant.deny)}
            out.append(rule("Deny", ["s3:ListBucket"], [root], StringLike=hidden))
        if "" in grant.browse:
            # 最上面一层只许一层一层地列：不带分隔符会把整个桶的名字都列出来
            top = {"s3:prefix": [""], "s3:delimiter": ["/"]}
            out.append(rule("Allow", ["s3:ListBucket"], [root], StringEquals=top))
    return {"Version": "2012-10-17", "Statement": out}


class StorageAccounts:
    def __init__(self, url: str, bucket: str, admin: Credential) -> None:
        self._url, self._bucket, self._admin = url, bucket, admin

    def _client(self, login: Credential) -> MinioAdmin:
        target = urlsplit(self._url)
        return MinioAdmin(
            endpoint=target.netloc,
            secure=target.scheme == "https",
            credentials=StaticProvider(login.username, login.password),
            http_client=PoolManager(
                timeout=Timeout(connect=5, read=30), retries=Retry(total=2, backoff_factor=0.5)
            ),
        )

    async def _run[T](self, call: Callable[[MinioAdmin], T]) -> T:
        return await asyncio.to_thread(call, self._client(self._admin))

    async def _policy(self, name: str) -> Any:
        try:
            return json.loads(await self._run(lambda c: c.policy_info(name)))
        except MinioAdminException as exc:
            if _code(exc) == "XMinioAdminNoSuchPolicy":
                return None
            raise

    async def matches(self, name: str, grant: StorageGrant) -> bool:
        """现在的策略和清单一样吗。"""
        return _same(await self._policy(name), policy(self._bucket, grant))

    async def ensure(self, name: str, grant: StorageGrant) -> bool:
        """照清单设策略，返回有没有变化。"""
        if await self.matches(name, grant):
            return False
        wanted = policy(self._bucket, grant)
        await self._run(lambda c: c.policy_add(name, policy=wanted))
        return True

    async def enable(self, name: str, login: Credential) -> None:
        """建账号（已有就换成这个口令、启用），挂上策略。"""
        await self._run(lambda c: c.user_add(login.username, login.password))
        await self._run(lambda c: c.policy_set(name, user=login.username))

    async def disable(self, user: str) -> None:
        if await self.enabled(user):  # 第二个账号要到第一次换口令才建
            await self._run(lambda c: c.user_disable(user))

    async def enabled(self, user: str) -> bool:
        try:
            info = json.loads(await self._run(lambda c: c.user_info(user)))
        except MinioAdminException as exc:
            if _code(exc) == "XMinioAdminNoSuchUser":
                return False
            raise
        return bool(info["status"] == "enabled")

    async def works(self, login: Credential) -> bool:
        """用它登录得了吗。查自己的账号信息，谁都可以。"""
        try:
            await asyncio.to_thread(self._client(login).account_info)
        except MinioAdminException as exc:
            if int(exc._code) in (401, 403):
                return False
            raise
        return True

    async def wait_ready(self, timeout_s: float = 60) -> None:
        deadline = asyncio.get_running_loop().time() + timeout_s
        while True:
            try:
                if not await self.works(self._admin):
                    raise RuntimeError("对象存储管理员的口令不对")
                return
            except HTTPError:
                if asyncio.get_running_loop().time() > deadline:
                    raise
                await asyncio.sleep(2)


def _code(exc: MinioAdminException) -> str:
    try:
        return str(json.loads(exc._body).get("Code", ""))
    except ValueError:  # 不是它自己答的（中间有代理）
        return ""


def _same(a: Any, b: Any) -> bool:
    """两份策略是不是一个意思：MinIO 会重排清单里的顺序。"""
    return bool(_sorted(a) == _sorted(b))


def _sorted(value: Any) -> Any:
    if isinstance(value, dict):
        return {k: _sorted(v) for k, v in value.items()}
    if isinstance(value, list):
        return sorted((_sorted(v) for v in value), key=lambda v: json.dumps(v, sort_keys=True))
    return value
