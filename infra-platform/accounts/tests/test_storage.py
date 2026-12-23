"""对象存储的账号：对着真的 MinIO。权限写得对不对，要真的去读、去写、去列才知道。

MINIO_TEST_URL 给地址和管理员账号（http://账号:口令@地址）。云上的检查会起一个；本机没给就跳过：
    docker run -d -p 127.0.0.1:19000:9000 -e MINIO_ROOT_USER=u -e MINIO_ROOT_PASSWORD=pass-pass \
        cgr.dev/chainguard/minio server /tmp/data
"""

from __future__ import annotations

import os
import secrets
from collections.abc import AsyncIterator
from contextlib import suppress
from dataclasses import replace
from io import BytesIO
from typing import Any
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
from atlas_accounts.settings import StorageGrant
from atlas_accounts.storage import StorageAccounts, pair
from atlas_accounts.vault import Credential, storage_secret
from conftest import World
from minio import Minio
from minio.error import MinioAdminException, S3Error

MINIO = urlsplit(os.environ.get("MINIO_TEST_URL", ""))
pytestmark = pytest.mark.skipif(not MINIO.netloc, reason="没给 MINIO_TEST_URL")

USER, TENANT = str(uuid4()), str(uuid4())
FILE, SPACE = f"{USER}/files/a.txt", f"teamflow/{USER}/n.txt"
SKILL, DOC, OTHER = f"{TENANT}/_skills/x/SKILL.md", f"{TENANT}/_knowledge/d.pdf", "langfuse/e.json"


class Bucket:
    """一个随机名字的桶，里面放着各家的文件。"""

    def __init__(self) -> None:
        self.name = f"accounts-{secrets.token_hex(4)}"
        self.root = Credential(MINIO.username or "", MINIO.password or "")
        address = f"{MINIO.hostname}:{MINIO.port}"
        self.accounts = StorageAccounts(f"http://{address}", self.name, self.root)
        self._address = address
        self.admin = self.client(self.root)

    def client(self, login: Credential) -> Minio:
        return Minio(
            self._address, access_key=login.username, secret_key=login.password, secure=False
        )

    def can(self, login: Credential, key: str) -> str:
        """能读、能写、能删：拼成「读写删」。"""
        client, out = self.client(login), ""
        for word, call in (
            ("读", lambda: client.get_object(self.name, key).read()),
            ("写", lambda: client.put_object(self.name, key, BytesIO(b"x"), 1)),
            ("删", lambda: client.remove_object(self.name, key)),
        ):
            try:
                call()
                out += word
            except S3Error as exc:
                assert exc.code == "AccessDenied"
        self.admin.put_object(self.name, key, BytesIO(b"x"), 1)
        return out

    def names(self, login: Credential, prefix: str, *, deep: bool = False) -> list[str] | None:
        """列出来的名字；不让列是 None。"""
        try:
            found = self.client(login).list_objects(self.name, prefix, recursive=deep)
            return sorted(str(item.object_name) for item in found)
        except S3Error as exc:
            assert exc.code == "AccessDenied"
            return None


@pytest.fixture
async def bucket(world: World) -> AsyncIterator[Bucket]:
    b = Bucket()
    b.admin.make_bucket(b.name)
    for key in (FILE, SPACE, SKILL, DOC, OTHER):
        b.admin.put_object(b.name, key, BytesIO(b"x"), 1)
    yield b
    for item in b.admin.list_objects(b.name, recursive=True):
        b.admin.remove_object(b.name, str(item.object_name))
    b.admin.remove_bucket(b.name)
    for name in (world.a, world.b):
        for user in pair(name):
            await _quietly(b, lambda c, user=user: c.user_remove(user))
        await _quietly(b, lambda c, name=name: c.policy_remove(name))


async def _quietly(b: Bucket, call: Any) -> None:
    with suppress(MinioAdminException):  # 这条用例没建它
        await b.accounts._run(call)


def _with_storage(world: World, bucket: Bucket) -> None:
    """a 像智能体：写人的目录和应用空间，只读技能，碰不到知识库。clients 里的 b 像沙箱的挂载。"""
    grant = StorageGrant(
        write=("{uuid}/*", "teamflow/*"),
        read=("{uuid}/_skills/*",),
        deny=("{uuid}/_knowledge/*",),
        browse=("",),
    )
    spec = world.specs[world.a].model_copy(update={"storage": grant})
    world.manager._services[world.a] = spec
    world.manager._storage = bucket.accounts
    world.manager._storage_clients = {
        world.b: StorageGrant(write=("{uuid}*",), deny=("{uuid}/_*",), browse=("*",))
    }


@pytest.fixture
async def ready(world: World, bucket: Bucket) -> Bucket:
    _with_storage(world, bucket)
    await world.redis.bootstrap()
    await world.manager.apply()
    return bucket


async def test_each_account_reaches_only_what_the_list_says(world: World, ready: Bucket) -> None:
    a, b = (world.vault.items[storage_secret(n)] for n in (world.a, world.b))
    got = {key: (ready.can(a, key), ready.can(b, key)) for key in (FILE, SPACE, SKILL, DOC, OTHER)}
    assert got == {
        FILE: ("读写删", "读写删"),
        SPACE: ("读写删", ""),
        SKILL: ("读", ""),  # 在能写的范围里，但单列成只读
        DOC: ("", ""),
        OTHER: ("", ""),
    }


async def test_names_are_visible_only_where_allowed(world: World, ready: Bucket) -> None:
    a, b = (world.vault.items[storage_secret(n)] for n in (world.a, world.b))
    assert ready.names(a, f"{USER}/") == [f"{USER}/files/"]
    assert ready.names(a, f"{TENANT}/_skills/", deep=True) == [SKILL]
    assert ready.names(a, f"{TENANT}/_knowledge/") is None
    top = ready.names(a, "")
    assert top == sorted([f"{USER}/", f"{TENANT}/", "teamflow/", "langfuse/"])
    assert ready.names(a, "", deep=True) is None, "最上面一层只许一层一层地列"
    assert ready.names(b, "", deep=True) == sorted([FILE, SPACE, SKILL, DOC, OTHER])


async def test_a_missing_file_is_missing_not_forbidden(world: World, ready: Bucket) -> None:
    """「没有」和「不让看」要分得开：智能体靠它判断文件在不在。"""
    client = ready.client(world.vault.items[storage_secret(world.a)])
    with pytest.raises(S3Error) as found:
        client.stat_object(ready.name, f"{USER}/files/nope")
    assert found.value.code == "NoSuchKey"


async def test_applying_twice_changes_nothing(world: World, ready: Bucket) -> None:
    kept, writes = dict(world.vault.items), world.vault.writes
    world.said.clear()
    await world.manager.apply()
    assert (world.vault.items, world.vault.writes) == (kept, writes)
    assert not [line for line in world.said if "照清单改了" in line]
    assert await world.manager.check() == []


async def test_drift_is_reported_and_corrected(world: World, ready: Bucket) -> None:
    open_all = {"Effect": "Allow", "Action": ["s3:*"], "Resource": [f"arn:aws:s3:::{ready.name}/*"]}
    wide = {"Version": "2012-10-17", "Statement": [open_all]}
    await ready.accounts._run(lambda c: c.policy_add(world.a, policy=wide))
    login = world.vault.items[storage_secret(world.b)]
    await ready.accounts._run(lambda c: c.user_remove(login.username))
    found = "\n".join(await world.manager.check())
    assert f"{world.a}：对象存储的权限和清单不一样" in found
    assert f"Secret {storage_secret(world.b)} 里的账号登录不了" in found

    await world.manager.apply()
    assert await world.manager.check() == []
    assert world.vault.items[storage_secret(world.b)] == login, "以 Secret 里的为准，不另换口令"
    assert ready.can(world.vault.items[storage_secret(world.a)], DOC) == ""


async def test_rotation_switches_to_the_other_account(world: World, ready: Bucket) -> None:
    old = world.vault.items[storage_secret(world.a)]
    mount = world.vault.items[storage_secret(world.b)]
    seen: list[bool] = []
    write = world.vault.write

    async def watching(name: str, credential: Credential) -> None:
        if name == storage_secret(world.a):  # 换的那一刻，新旧两个都能用
            seen.extend([await ready.accounts.works(old), await ready.accounts.works(credential)])
        await write(name, credential)

    world.vault.write = watching  # type: ignore[method-assign]
    await world.manager.rotate([world.a])
    new = world.vault.items[storage_secret(world.a)]
    assert seen == [True, True]
    assert (old.username, new.username) == pair(world.a)
    assert await ready.accounts.works(new) and not await ready.accounts.works(old)
    assert ready.can(new, FILE) == "读写删"
    await world.manager.rotate([world.a])
    assert world.vault.items[storage_secret(world.a)].username == old.username
    assert world.vault.items[storage_secret(world.b)] == mount, "挂载用的不跟着换"


async def test_an_interrupted_rotation_is_finished_by_apply(world: World, ready: Bucket) -> None:
    old = world.vault.items[storage_secret(world.a)]
    await world.manager._switch_storage(world.a)  # Secret 换了，还没停用旧的，任务被杀了
    assert await ready.accounts.works(old)
    await world.manager.apply()
    assert any("没收尾" in line for line in world.said)
    assert not await ready.accounts.works(old)
    assert await ready.accounts.works(world.vault.items[storage_secret(world.a)])


async def test_a_wrong_admin_password_is_said_plainly(ready: Bucket) -> None:
    wrong = StorageAccounts(ready.accounts._url, ready.name, replace(ready.root, password="nope"))
    with pytest.raises(RuntimeError, match="管理员的口令不对"):
        await wrong.wait_ready()
