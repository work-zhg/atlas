from __future__ import annotations

import base64
import json
from collections.abc import AsyncIterator, Callable, Iterator
from typing import Any
from uuid import uuid4

import httpx
import pytest
from atlas_base import AppError
from atlas_tenancy import TenantScope
from atlas_ucclient import Level
from atlas_wiki.repo import Author, ChangeKind, CoderepoClient, CommitRequest, FileWrite, RepoFault

PROJECT = uuid4()
Handler = Callable[[httpx.Request], httpx.Response]


def client(handler: Handler) -> CoderepoClient:
    return CoderepoClient("http://coderepo", caller="wiki", transport=httpx.MockTransport(handler))


@pytest.fixture(autouse=True)
def tenant() -> Iterator[None]:
    with TenantScope.enter(uuid4()):
        yield


async def test_every_call_says_who_and_which_company() -> None:
    seen: list[httpx.Request] = []

    def answer(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return httpx.Response(200, json=[])

    await client(answer).tree(PROJECT, "c1")
    assert seen[0].headers["X-Caller-App"] == "wiki" and seen[0].headers["X-Tenant-Id"]
    assert seen[0].url.path == f"/internal/v1/repos/{PROJECT}/tree"


async def test_heads_are_asked_a_hundred_at_a_time_and_keep_each_fault() -> None:
    projects = [uuid4() for _ in range(130)]
    sizes: list[int] = []

    def answer(r: httpx.Request) -> httpx.Response:
        keys = json.loads(r.content)["keys"]
        sizes.append(len(keys))
        gone = str(projects[0])
        return httpx.Response(
            200,
            json=[
                {
                    "key": k,
                    "commit": None if k == gone else "c1",
                    "error": "NOT_FOUND_ON_INSTANCE" if k == gone else None,
                }
                for k in keys
            ],
        )

    heads = await client(answer).heads([*projects, projects[1]])
    assert sizes == [100, 30] and len(heads) == 130
    assert heads[projects[0]].fault == RepoFault.MISSING
    assert heads[projects[1]].commit == "c1" and heads[projects[1]].fault is None


@pytest.mark.parametrize(
    ("status", "code", "ours"),
    [
        (409, "FILE_STALE", "FILE_STALE"),
        (404, "FILE_NOT_FOUND", "FILE_NOT_FOUND"),
        (404, "REPO_NOT_FOUND", "REPO_MISSING"),
        (422, "REPO_TOO_LARGE", "PROJECT_TOO_LARGE"),
        (422, "SOMETHING_NEW", "REPO_REJECTED"),
        (502, "INSTANCE_UNREACHABLE", "GIT_UNAVAILABLE"),
    ],
)
async def test_refusals_become_our_own_errors(status: int, code: str, ours: str) -> None:
    c = client(lambda _: httpx.Response(status, json={"code": code, "message": "原因"}))
    with pytest.raises(AppError) as caught:
        await c.info(PROJECT)
    assert caught.value.code == ours


async def test_a_dead_service_or_a_page_instead_of_json_is_unreachable() -> None:
    def dead(r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no")

    for handler in (dead, lambda _: httpx.Response(502, text="<html>")):
        with pytest.raises(AppError) as caught:
            await client(handler).info(PROJECT)
        assert caught.value.code == "GIT_UNAVAILABLE"


async def test_reads_a_file_as_a_stream() -> None:
    def answer(r: httpx.Request) -> httpx.Response:
        assert dict(r.url.params) == {"commit": "c1", "path": "需求/订单 导出.md"}
        return httpx.Response(200, content=b"body")

    async with client(answer).read(PROJECT, "c1", "需求/订单 导出.md") as f:
        assert f.size == 4 and b"".join([c async for c in f.chunks]) == b"body"


async def test_commit_sends_content_moves_and_deletes() -> None:
    sent: dict[str, Any] = {}

    def answer(r: httpx.Request) -> httpx.Response:
        sent.update(json.loads(r.content))
        return httpx.Response(200, json={"commit": "c2"})

    request = CommitRequest(
        uuid4(),
        Author("林", "lin@users.atlas.internal"),
        "改名",
        [FileWrite("b.md", b"new", "blob1", "a.md"), FileWrite("c.md", None, "blob2", None)],
    )
    assert await client(answer).commit(PROJECT, request) == "c2"
    moved, deleted = sent["writes"]
    assert base64.b64decode(moved["content"]) == b"new" and moved["from_path"] == "a.md"
    assert deleted["content"] is None and deleted["expected"] == "blob2"


async def test_large_files_are_streamed() -> None:
    seen: list[tuple[str, str, bytes]] = []

    async def answer(r: httpx.Request) -> httpx.Response:
        seen.append((r.method, str(r.url.params["size"]), await r.aread()))
        return httpx.Response(204)

    async def chunks() -> AsyncIterator[bytes]:
        yield b"ab"
        yield b"cd"

    c = CoderepoClient("http://coderepo", caller="wiki", transport=httpx.MockTransport(answer))
    await c.store_large(PROJECT, "f" * 64, 4, chunks())
    assert seen == [("PUT", "4", b"abcd")]


async def test_members_say_why_someone_was_not_set() -> None:
    lin, wang = uuid4(), uuid4()

    def answer(r: httpx.Request) -> httpx.Response:
        rows = [
            {"uid": str(lin), "outcome": "done", "reason": None},
            {"uid": str(wang), "outcome": "no_account", "reason": None},
        ]
        return httpx.Response(200, json=rows)

    done, waiting = await client(answer).set_members(PROJECT, {lin: Level.WRITE, wang: Level.READ})
    assert (done.uid, done.done, done.reason) == (lin, True, None)
    assert waiting.uid == wang and not waiting.done and waiting.reason


async def test_changes_and_log_are_read_back() -> None:
    def answer(r: httpx.Request) -> httpx.Response:
        if r.url.path.endswith("/changes"):
            row = {"kind": "renamed", "path": "b", "blob_id": "2", "old_path": "a"}
            return httpx.Response(200, json=[row | {"old_blob_id": "1"}])
        commit = {
            "commit": "c1",
            "parents": [],
            "author_name": "林",
            "author_email": "x@y",
            "at": "2026-12-29T10:00:00+08:00",
            "message": "m",
            "request_id": None,
        }
        return httpx.Response(200, json={"items": [commit], "has_more": True})

    c = client(answer)
    [change] = await c.changes(PROJECT, "c0", "c1")
    assert change.kind == ChangeKind.RENAMED and change.old_path == "a"
    log = await c.log(PROJECT, "c1", path="b")
    assert log.more and log.items[0].author.name == "林"
