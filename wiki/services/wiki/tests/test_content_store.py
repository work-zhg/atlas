from __future__ import annotations

import io
from collections.abc import AsyncIterator, Iterator
from datetime import timedelta
from uuid import uuid4

import pytest
from atlas_base import utcnow
from atlas_objectstore import make_s3_client
from atlas_wiki.content.store import S3ContentStore
from moto import mock_aws


@pytest.fixture
def store() -> Iterator[S3ContentStore]:
    with mock_aws():
        client = make_s3_client(login=lambda: ("demo_user", "demo_password"), region="us-east-1")
        client.create_bucket(Bucket="files")
        yield S3ContentStore(client, "files")


async def _all(chunks: AsyncIterator[bytes]) -> bytes:
    return b"".join([c async for c in chunks])


async def test_reads_back_what_was_written(store: S3ContentStore) -> None:
    await store.put("a/1", b"hello")
    await store.put("a/2", io.BytesIO(b"x" * 600_000))
    assert await store.get("a/1") == b"hello" and await store.size("a/2") == 600_000
    opened = await store.open("a/2")
    assert opened is not None and opened.size == 600_000
    assert await _all(opened.chunks) == b"x" * 600_000


async def test_missing_files_are_none(store: S3ContentStore) -> None:
    assert await store.get("nope") is None
    assert await store.open("nope") is None
    assert await store.size("nope") is None
    await store.delete("nope")


async def test_purge_stays_inside_the_prefix_and_says_when_there_is_more(
    store: S3ContentStore,
) -> None:
    mine, other = uuid4(), uuid4()
    for i in range(5):
        await store.put(f"{mine}/_wiki/{i}", b"x")
    await store.put(f"{other}/_wiki/0", b"x")
    assert await store.purge(f"{mine}/_wiki/", 3) == (3, True)
    assert await store.purge(f"{mine}/_wiki/", 3) == (2, False)
    assert await store.get(f"{other}/_wiki/0") == b"x"


async def test_purge_looks_past_a_page_of_new_files(
    store: S3ContentStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("atlas_wiki.content.store._DELETE_BATCH", 2)
    for i in range(5):
        await store.put(f"s/{i}", b"x")
    assert await store.purge("s/", 10, before=utcnow() - timedelta(days=1)) == (0, False)
    assert await store.purge("s/", 10, before=utcnow() + timedelta(days=1)) == (5, False)
