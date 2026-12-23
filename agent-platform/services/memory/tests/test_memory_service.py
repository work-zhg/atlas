"""记忆服务的规则（doc/memory-design.html §3）：经 HTTP 接口验证。"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import httpx
import pytest
from atlas_memory.db.session import get_engine
from memory_testkit import (
    BLOCKED_TENANTS,
    TEST_TENANT,
    USERS_ELSEWHERE,
    FakePermissions,
    add_scope,
    ops_request,
)
from sqlalchemy import event

U = "/v1/scopes/user/instances/uid=u1"


def at(hour: int, minute: int = 0) -> str:
    return datetime(2026, 10, 26, hour, minute, tzinfo=UTC).isoformat()


async def topic(c: httpx.AsyncClient, code: str, *, base: str = U, **attrs: Any) -> dict:
    r = await c.post(
        f"{base}/topics", json={"code": code, "description": f"{code} 的说明", "attrs": attrs}
    )
    assert r.status_code == 201, r.text
    return r.json()


async def write(c: httpx.AsyncClient, *, base: str = U, **body: Any) -> dict:
    r = await c.post(f"{base}/writes", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def load(c: httpx.AsyncClient, code: str, *, base: str = U) -> dict:
    r = await c.get(f"{base}/topics/{code}")
    assert r.status_code == 200, r.text
    return r.json()


@pytest.fixture
async def user_scope() -> None:
    await add_scope("user", ["uid"], description="用户")


async def cost(
    c: httpx.AsyncClient, method: str, url: str, **kw: Any
) -> tuple[int, httpx.Response]:
    """→ (这次请求查了几次库, 响应)。"""
    seen: list[str] = []

    def count(_c: object, _cur: object, statement: str, *_: object) -> None:
        seen.append(statement)

    engine = get_engine().sync_engine
    event.listen(engine, "before_cursor_execute", count)
    try:
        r = await c.request(method, url, **kw)
    finally:
        event.remove(engine, "before_cursor_execute", count)
    assert r.status_code < 300, r.text
    return len(seen), r


# ───────────────────────────── 主题与写入


async def test_empty_catalog_for_unknown_instance(
    client: httpx.AsyncClient, user_scope: None
) -> None:
    r = await client.get(f"{U}/topics")
    assert r.status_code == 200
    assert r.json()["topics"] == []
    assert r.json()["version"] == 0


async def test_write_add_reports_size_and_version(
    client: httpx.AsyncClient, user_scope: None
) -> None:
    t = await topic(client, "沟通偏好", resident=True)
    assert t["attrs"] == {"resident": True}
    first = await write(
        client, topic="沟通偏好", content="回复使用中文", occurred_at=at(10), source="agent"
    )
    assert first["outcome"] == "applied"
    assert first["added"]["number"] == 1
    [change] = first["changed"]
    assert change["topic"] == "沟通偏好"
    assert change["version_before"] == t["version"]
    assert change["version_after"] > t["version"]

    second = await write(
        client, topic="沟通偏好", content="技术术语保留英文", occurred_at=at(10, 5)
    )
    assert second["added"]["number"] == 2
    assert second["changed"][0]["version_before"] == change["version_after"]

    loaded = await load(client, "沟通偏好")
    assert [e["number"] for e in loaded["entries"]] == [1, 2]
    assert loaded["topic"]["entry_count"] == 2
    assert loaded["topic"]["char_count"] == len("回复使用中文") + len("技术术语保留英文")
    assert loaded["topic"]["version"] == second["changed"][0]["version_after"]


async def test_supersede_in_one_write(client: httpx.AsyncClient, user_scope: None) -> None:
    await topic(client, "项目约定")
    await write(client, topic="项目约定", content="测试命令是 pytest", occurred_at=at(9))
    r = await write(
        client, topic="项目约定", content="测试命令是 make test", remove=[1], occurred_at=at(11)
    )
    assert r["removed"] == [1]
    assert r["added"]["number"] == 2
    loaded = await load(client, "项目约定")
    assert [e["content"] for e in loaded["entries"]] == ["测试命令是 make test"]

    detail = (await client.get(f"{U}/entries/1")).json()
    assert detail["entry"]["status"] == "deleted"
    assert detail["entry"]["superseded_by"] == 2
    assert [e["number"] for e in detail["chain"]] == [1, 2]


async def test_later_write_wins_design_example(client: httpx.AsyncClient, user_scope: None) -> None:
    """§6.4 的例子：11:00 的写入已取代 #1；11:30 到达、时间是 10:00 的补记被丢弃。"""
    await topic(client, "项目约定")
    await write(client, topic="项目约定", content="测试命令是 pytest", occurred_at=at(9))
    await write(
        client, topic="项目约定", content="测试命令是 make test", remove=[1], occurred_at=at(11)
    )
    late = await write(
        client,
        topic="项目约定",
        content="测试命令是 tox",
        remove=[1],
        occurred_at=at(10),
        source="backfill",
    )
    assert late["outcome"] == "discarded"
    assert late["conflicts"] == [{"number": 1, "current": 2, "current_at": at(11)}]
    loaded = await load(client, "项目约定")
    assert [e["content"] for e in loaded["entries"]] == ["测试命令是 make test"]


async def test_newer_write_follows_supersede_chain(
    client: httpx.AsyncClient, user_scope: None
) -> None:
    await topic(client, "工具")
    await write(client, topic="工具", content="用 pnpm", occurred_at=at(9))
    await write(client, topic="工具", content="改用 bun", remove=[1], occurred_at=at(10))
    # 写入方只看到过 #1，但它的时间更晚：沿取代关系找到 #2 并取代它
    r = await write(client, topic="工具", content="改用 yarn", remove=[1], occurred_at=at(12))
    assert r["outcome"] == "applied"
    assert r["removed"] == [2]
    loaded = await load(client, "工具")
    assert [e["content"] for e in loaded["entries"]] == ["改用 yarn"]


async def test_active_entry_newer_than_write_is_kept(
    client: httpx.AsyncClient, user_scope: None
) -> None:
    await topic(client, "工具")
    await write(client, topic="工具", content="用 bun", occurred_at=at(11))
    r = await write(client, topic="工具", content="用 npm", remove=[1], occurred_at=at(10))
    assert r["outcome"] == "discarded"


async def test_forget_then_writes(client: httpx.AsyncClient, user_scope: None) -> None:
    await topic(client, "工具")
    await write(client, topic="工具", content="用 pnpm", occurred_at=at(9))
    forget = await write(client, remove=[1], occurred_at=at(11))
    assert forget["removed"] == [1] and forget["added"] is None
    # 遗忘更晚：丢弃
    stale = await write(client, topic="工具", content="用 npm", remove=[1], occurred_at=at(10))
    assert stale["outcome"] == "discarded"
    assert stale["conflicts"][0]["current"] is None
    # 遗忘更早：只做新增
    newer = await write(client, topic="工具", content="用 bun", remove=[1], occurred_at=at(12))
    assert newer["outcome"] == "applied"
    assert newer["removed"] == [] and newer["skipped"] == [1]
    assert newer["added"]["content"] == "用 bun"


async def test_write_validation(client: httpx.AsyncClient, user_scope: None) -> None:
    await topic(client, "工具")
    r = await client.post(f"{U}/writes", json={"occurred_at": at(9)})
    assert r.status_code == 400
    r = await client.post(
        f"{U}/writes", json={"topic": "工具", "content": "x", "occurred_at": "2026-10-26T10:00:00"}
    )
    assert r.status_code == 400  # 时间不带时区
    r = await client.post(f"{U}/writes", json={"remove": [99], "occurred_at": at(9)})
    assert r.status_code == 404
    assert r.json()["code"] == "ENTRY_NOT_FOUND"
    r = await client.post(
        f"{U}/writes", json={"topic": "不存在", "content": "x", "occurred_at": at(9)}
    )
    assert r.status_code == 404
    assert r.json()["code"] == "TOPIC_NOT_FOUND"
    assert [t["code"] for t in r.json()["context"]["catalog"]] == ["工具"]


async def test_idempotent_write(client: httpx.AsyncClient, user_scope: None) -> None:
    await topic(client, "工具")
    body = {"topic": "工具", "content": "用 bun", "occurred_at": at(9), "idempotency_key": "k1"}
    first = await write(client, **body)
    again = await write(client, **body)
    assert again["replayed"] is True
    assert again["added"]["number"] == first["added"]["number"]
    assert len((await load(client, "工具"))["entries"]) == 1


async def test_topic_code_unique_among_active(client: httpx.AsyncClient, user_scope: None) -> None:
    await topic(client, "工具")
    r = await client.post(f"{U}/topics", json={"code": "工具"})
    assert r.status_code == 409
    assert r.json()["code"] == "TOPIC_EXISTS"
    r = await client.post(f"{U}/topics", json={"code": "a/b"})
    assert r.status_code == 400


async def test_update_topic_bumps_version(client: httpx.AsyncClient, user_scope: None) -> None:
    t = await topic(client, "工具")
    r = await client.patch(f"{U}/topics/工具", json={"attrs": {"resident": True}})
    assert r.status_code == 200
    assert r.json()["topic"]["attrs"] == {"resident": True}
    assert r.json()["changed"][0]["version_before"] == t["version"]
    assert r.json()["topic"]["version"] > t["version"]


async def test_move_entries(client: httpx.AsyncClient, user_scope: None) -> None:
    await topic(client, "编码")
    await topic(client, "编码-java")
    await write(client, topic="编码", content="不使用 Lombok", occurred_at=at(9))
    await write(client, topic="编码", content="缩进用 2 空格", occurred_at=at(9))
    r = await client.post(f"{U}/moves", json={"entries": [1], "to_topic": "编码-java"})
    assert r.status_code == 200
    assert {c["topic"] for c in r.json()["changed"]} == {"编码", "编码-java"}
    assert [e["number"] for e in (await load(client, "编码-java"))["entries"]] == [1]
    assert (await load(client, "编码"))["topic"]["entry_count"] == 1


async def test_delete_topic_only_when_empty(client: httpx.AsyncClient, user_scope: None) -> None:
    await topic(client, "工具")
    await write(client, topic="工具", content="用 bun", occurred_at=at(9))
    assert (await client.delete(f"{U}/topics/工具")).status_code == 409
    await write(client, remove=[1], occurred_at=at(10))
    assert (await client.delete(f"{U}/topics/工具")).status_code == 204
    r = await client.get(f"{U}/topics/工具")
    assert r.status_code == 409
    assert r.json()["code"] == "TOPIC_GONE"


# ───────────────────────────── 拆分


async def _filled_coding(client: httpx.AsyncClient) -> int:
    await topic(client, "编码", resident=True)
    await write(client, topic="编码", content="Java 偏好构造器注入", occurred_at=at(9))
    await write(client, topic="编码", content="JS 项目用 bun", occurred_at=at(9))
    await write(client, topic="编码", content="Java 不使用 Lombok", occurred_at=at(9))
    return int((await load(client, "编码"))["topic"]["version"])


async def test_split_moves_entries_atomically(client: httpx.AsyncClient, user_scope: None) -> None:
    version = await _filled_coding(client)
    r = await client.post(
        f"{U}/topics/编码/split",
        json={
            "expected_version": version,
            "groups": [
                {
                    "code": "编码-java",
                    "description": "Java",
                    "attrs": {"resident": True},
                    "entries": [1, 3],
                },
                {
                    "code": "编码-js",
                    "description": "JS",
                    "attrs": {"resident": True},
                    "entries": [2],
                },
            ],
        },
    )
    assert r.status_code == 200, r.text
    catalog = (await client.get(f"{U}/topics")).json()["topics"]
    assert [t["code"] for t in catalog] == ["编码-java", "编码-js"]
    java = await load(client, "编码-java")
    assert [e["number"] for e in java["entries"]] == [1, 3]
    assert java["topic"]["attrs"] == {"resident": True}
    # 写进已拆掉的主题：拒绝，并告诉客户端拆成了哪些、当前目录是什么
    r = await client.post(
        f"{U}/writes", json={"topic": "编码", "content": "x", "occurred_at": at(10)}
    )
    assert r.status_code == 409
    body = r.json()
    assert body["code"] == "TOPIC_GONE"
    assert body["context"]["split_into"] == ["编码-java", "编码-js"]
    assert [t["code"] for t in body["context"]["catalog"]] == ["编码-java", "编码-js"]
    # 按编号删除照样有效
    gone = await write(client, remove=[2], occurred_at=at(10))
    assert gone["changed"][0]["topic"] == "编码-js"


async def test_split_rejected_when_topic_changed(
    client: httpx.AsyncClient, user_scope: None
) -> None:
    version = await _filled_coding(client)
    await write(client, topic="编码", content="Java 用 JUnit 5", occurred_at=at(10))
    r = await client.post(
        f"{U}/topics/编码/split",
        json={
            "expected_version": version,
            "groups": [
                {"code": "a", "entries": [1, 3]},
                {"code": "b", "entries": [2]},
            ],
        },
    )
    assert r.status_code == 409
    assert r.json()["code"] == "VERSION_MISMATCH"


async def test_split_must_cover_all_entries(client: httpx.AsyncClient, user_scope: None) -> None:
    version = await _filled_coding(client)
    r = await client.post(
        f"{U}/topics/编码/split",
        json={
            "expected_version": version,
            "groups": [{"code": "a", "entries": [1]}, {"code": "b", "entries": [2]}],
        },
    )
    assert r.status_code == 400
    assert r.json()["code"] == "SPLIT_COVERAGE"
    assert r.json()["context"]["missing"] == [3]


async def test_split_may_reuse_original_code(client: httpx.AsyncClient, user_scope: None) -> None:
    version = await _filled_coding(client)
    r = await client.post(
        f"{U}/topics/编码/split",
        json={
            "expected_version": version,
            "groups": [{"code": "编码", "entries": [1, 3]}, {"code": "编码-js", "entries": [2]}],
        },
    )
    assert r.status_code == 200, r.text
    assert [e["number"] for e in (await load(client, "编码"))["entries"]] == [1, 3]


# ───────────────────────────── 撤销、恢复、彻底删除


async def test_undo_supersede(client: httpx.AsyncClient, user_scope: None) -> None:
    await topic(client, "工具")
    await write(client, topic="工具", content="用 pnpm", occurred_at=at(9))
    w = await write(client, topic="工具", content="改用 bun", remove=[1], occurred_at=at(10))
    r = await client.post(f"{U}/revisions/{w['revision']}/undo", json={"source": "user"})
    assert r.status_code == 200, r.text
    assert r.json()["revision"]["kind"] == "undo"
    assert [e["content"] for e in (await load(client, "工具"))["entries"]] == ["用 pnpm"]
    again = await client.post(f"{U}/revisions/{w['revision']}/undo")
    assert again.status_code == 409
    assert again.json()["code"] == "ALREADY_UNDONE"


async def test_undo_refused_after_later_change(client: httpx.AsyncClient, user_scope: None) -> None:
    await topic(client, "工具")
    w = await write(client, topic="工具", content="用 pnpm", occurred_at=at(9))
    await write(client, topic="工具", content="改用 bun", remove=[1], occurred_at=at(10))
    r = await client.post(f"{U}/revisions/{w['revision']}/undo")
    assert r.status_code == 409
    assert r.json()["code"] == "UNDO_STALE"


async def test_restore_into_split_child(client: httpx.AsyncClient, user_scope: None) -> None:
    await topic(client, "编码")
    await write(client, topic="编码", content="Java 用 Lombok", occurred_at=at(9))
    await write(client, remove=[1], occurred_at=at(9, 30))
    await write(client, topic="编码", content="Java 偏好构造器注入", occurred_at=at(10))
    await write(client, topic="编码", content="JS 项目用 bun", occurred_at=at(10))
    version = (await load(client, "编码"))["topic"]["version"]
    r = await client.post(
        f"{U}/topics/编码/split",
        json={
            "expected_version": version,
            "groups": [{"code": "编码-java", "entries": [2]}, {"code": "编码-js", "entries": [3]}],
        },
    )
    assert r.status_code == 200
    r = await client.post(f"{U}/entries/1/restore")
    assert r.status_code == 200, r.text
    assert r.json()["entry"]["topic"] == "编码-java"
    assert [e["number"] for e in (await load(client, "编码-java"))["entries"]] == [1, 2]


async def test_purge_removes_whole_chain_and_history(
    client: httpx.AsyncClient, user_scope: None
) -> None:
    await topic(client, "工具")
    await write(client, topic="工具", content="用 pnpm", occurred_at=at(9))
    await write(client, topic="工具", content="改用 bun", remove=[1], occurred_at=at(10))
    await write(client, topic="工具", content="缩进 2 空格", occurred_at=at(10))
    r = await client.delete(f"{U}/entries/2")
    assert r.status_code == 200, r.text
    assert r.json()["purged"] == [1, 2]
    entries = (await client.get(f"{U}/entries", params={"status": "all"})).json()["data"]
    assert [e["number"] for e in entries] == [3]
    listed = (await client.get(f"{U}/revisions")).json()
    assert [rev["added"] for rev in listed["data"]] == [[3]]
    assert listed["total"] == 1


async def test_revisions_are_paged_with_total(client: httpx.AsyncClient, user_scope: None) -> None:
    """总数是全部的，不是这一页的：页面靠它翻到更早的修订。"""
    await topic(client, "工具")
    for n in range(1, 6):
        await write(client, topic="工具", content=f"内容 {n}", occurred_at=at(9))
    query = {"kind": "write", "limit": 2}
    first = (await client.get(f"{U}/revisions", params=query)).json()
    last = (await client.get(f"{U}/revisions", params={**query, "offset": 4})).json()
    assert [rev["added"] for rev in first["data"]] == [[5], [4]]
    assert [rev["added"] for rev in last["data"]] == [[1]]
    assert first["total"] == last["total"] == 5


async def test_purge_scrubs_moves_and_splits(client: httpx.AsyncClient, user_scope: None) -> None:
    """移动、拆分的细节里也去掉编号；没提到它的修订不动（写入结果还在，幂等重放照常）。"""
    for code in ("甲", "乙"):
        await topic(client, code)
    for n in (1, 2, 3):
        await write(
            client, topic="甲", content=f"内容 {n}", occurred_at=at(9), idempotency_key=f"k{n}"
        )
    r = await client.post(f"{U}/moves", json={"entries": [1, 2, 3], "to_topic": "乙"})
    assert r.status_code == 200, r.text
    version = (await load(client, "乙"))["topic"]["version"]
    groups = [{"code": "乙一", "entries": [1, 2]}, {"code": "乙二", "entries": [3]}]
    body = {"expected_version": version, "groups": groups}
    r = await client.post(f"{U}/topics/乙/split", json=body)
    assert r.status_code == 200, r.text

    assert (await client.delete(f"{U}/entries/1")).json()["purged"] == [1]
    revisions = (await client.get(f"{U}/revisions")).json()["data"]
    assert [(rev["kind"], rev["added"]) for rev in revisions] == [
        ("split", []), ("move", []), ("write", [3]), ("write", [2]),
    ]  # fmt: skip
    assert [g["entries"] for g in revisions[0]["detail"]["groups"]] == [[2], [3]]
    assert revisions[1]["detail"]["entries"] == [2, 3]
    again = await write(
        client, topic="乙一", content="内容 2", occurred_at=at(9), idempotency_key="k2"
    )
    assert again["replayed"] is True


# ───────────────────────────── 查库次数不随条数增长


async def test_topics_batch(client: httpx.AsyncClient, user_scope: None) -> None:
    """一次加载多个主题：没有的不在结果里；查库次数不随主题个数增长。"""
    codes = [f"主题{i}" for i in range(8)]
    for i, code in enumerate(codes):
        await topic(client, code)
        await write(client, topic=code, content=f"内容 {i}", occurred_at=at(9))
    await topic(client, "空的")
    url = f"{U}/topics/batch"
    one, _ = await cost(client, "POST", url, json={"codes": codes[:1]})
    many, r = await cost(client, "POST", url, json={"codes": [*codes, "空的", "没有的"]})
    assert many == one
    got = {d["topic"]["code"]: [e["content"] for e in d["entries"]] for d in r.json()["data"]}
    assert got == {**{c: [f"内容 {i}"] for i, c in enumerate(codes)}, "空的": []}
    missing = f"{U.replace('u1', 'nobody')}/topics/batch"
    assert (await client.post(missing, json={"codes": codes})).json() == {"data": []}


async def test_writes_do_not_query_per_entry(client: httpx.AsyncClient, user_scope: None) -> None:
    """删 1 条和删 6 条（其中有的已被取代过几次）、移动、撤销，查库次数都一样。"""
    await topic(client, "甲")
    await topic(client, "乙")
    for n in range(1, 21):
        await write(client, topic="甲", content=f"内容 {n}", occurred_at=at(9))
    # #13 先后被 #21、#22 取代：按 #13 删，删的是现在有效的 #22
    await write(client, topic="甲", content="改一次", remove=[13], occurred_at=at(9, 10))
    await write(client, topic="甲", content="再改一次", remove=[21], occurred_at=at(9, 20))

    async def replace(numbers: list[int]) -> tuple[int, dict]:
        body = {"topic": "甲", "content": "新的", "remove": numbers, "occurred_at": at(10)}
        n, r = await cost(client, "POST", f"{U}/writes", json=body)
        return n, r.json()

    one, single = await replace([1])
    many, batch = await replace([2, 3, 4, 5, 6, 13])
    assert many == one
    assert batch["removed"] == [2, 3, 4, 5, 6, 22]

    move = f"{U}/moves"
    one, _ = await cost(client, "POST", move, json={"entries": [7], "to_topic": "乙"})
    many, _ = await cost(client, "POST", move, json={"entries": [8, 9, 10, 11], "to_topic": "乙"})
    assert many == one

    one, _ = await cost(client, "POST", f"{U}/revisions/{single['revision']}/undo")
    many, _ = await cost(client, "POST", f"{U}/revisions/{batch['revision']}/undo")
    assert many == one
    active = {e["number"] for e in (await load(client, "甲"))["entries"]}
    assert {1, 2, 3, 4, 5, 6, 22} <= active and 13 not in active


async def test_list_entries_filters(client: httpx.AsyncClient, user_scope: None) -> None:
    await topic(client, "工具")
    await write(
        client,
        topic="工具",
        content="用 bun",
        occurred_at=at(9),
        source="agent",
        origin={"thread": "t1"},
    )
    await write(
        client,
        topic="工具",
        content="用 make",
        occurred_at=at(9),
        source="backfill",
        origin={"thread": "t2"},
    )
    r = await client.get(f"{U}/entries", params={"source": "backfill"})
    assert [e["content"] for e in r.json()["data"]] == ["用 make"]
    r = await client.get(f"{U}/entries", params={"origin": '{"thread": "t1"}'})
    assert [e["content"] for e in r.json()["data"]] == ["用 bun"]
    r = await client.get(f"{U}/revisions", params={"origin": '{"thread": "t2"}'})
    assert len(r.json()["data"]) == 1


# ───────────────────────────── 并发


async def test_concurrent_writes_are_serialized(
    client: httpx.AsyncClient, user_scope: None
) -> None:
    await topic(client, "工具")
    bodies = [{"topic": "工具", "content": f"事实 {i}", "occurred_at": at(9)} for i in range(8)]
    results = await asyncio.gather(*(client.post(f"{U}/writes", json=b) for b in bodies))
    assert all(r.status_code == 200 for r in results), [r.text for r in results]
    numbers = sorted(r.json()["added"]["number"] for r in results)
    assert numbers == list(range(1, 9))
    versions = [r.json()["changed"][0]["version_after"] for r in results]
    assert len(set(versions)) == 8
    assert (await load(client, "工具"))["topic"]["entry_count"] == 8


# ───────────────────────────── 关联主键


async def test_composite_key_and_partial_listing(client: httpx.AsyncClient) -> None:
    await add_scope("user_project", ["uid", "project"])
    a = "/v1/scopes/user_project/instances/uid=u1,project=atlas"
    # 字段顺序不影响定位
    b = "/v1/scopes/user_project/instances/project=atlas,uid=u1"
    await topic(client, "项目约定", base=a)
    assert [t["code"] for t in (await client.get(f"{b}/topics")).json()["topics"]] == ["项目约定"]
    await topic(client, "项目约定", base="/v1/scopes/user_project/instances/uid=u1,project=other")
    await topic(client, "项目约定", base="/v1/scopes/user_project/instances/uid=u2,project=atlas")
    r = await client.get("/v1/scopes/user_project/instances", params={"uid": "u1"})
    assert sorted(i["key"]["project"] for i in r.json()["data"]) == ["atlas", "other"]


async def test_bad_key(client: httpx.AsyncClient, user_scope: None) -> None:
    r = await client.get("/v1/scopes/user/instances/project=x/topics")
    assert r.status_code == 400
    assert r.json()["code"] == "BAD_KEY"
    r = await client.get("/v1/scopes/nope/instances/uid=u1/topics")
    assert r.status_code == 404
    assert r.json()["code"] == "SCOPE_NOT_FOUND"


# ───────────────────────────── 数据权限（§3.7）


@pytest.fixture
async def guarded_scope() -> None:
    await add_scope("user", ["uid"], description="用户", check_permission=True)


def as_user(uid: str) -> dict[str, str]:
    return {"X-Uid": uid, "X-Caller-App": "atlas"}


async def test_unregistered_instance_rejected(
    client: httpx.AsyncClient, guarded_scope: None
) -> None:
    r = await client.get(f"{U}/topics")
    assert r.status_code == 401
    r = await client.get(f"{U}/topics", headers=as_user("u1"))
    assert r.status_code == 403
    assert r.json()["code"] == "NOT_REGISTERED"


async def test_register_then_owner_only(
    client: httpx.AsyncClient, guarded_scope: None, perms: FakePermissions
) -> None:
    r = await client.post(f"{U}/register", json={"owner_uid": "u1"})
    assert r.status_code == 200, r.text
    assert r.json()["owner_written"] is True
    instance_id = r.json()["id"]
    assert perms.grants[("MemoryUser", instance_id)] == {"u1": "OWNER"}
    # 再登记（哪怕给了别的 Owner）也不改动
    again = await client.post(f"{U}/register", json={"owner_uid": "u2"})
    assert again.json()["owner_written"] is False
    assert perms.grants[("MemoryUser", instance_id)] == {"u1": "OWNER"}

    h = as_user("u1")
    assert (await client.post(f"{U}/topics", json={"code": "工具"}, headers=h)).status_code == 201
    other = as_user("u2")
    r = await client.get(f"{U}/topics", headers=other)
    assert r.status_code == 403
    assert r.json()["code"] == "NO_PERMISSION"
    # X-Auth-Uid 优先于 X-Uid
    r = await client.get(f"{U}/topics", headers={**other, "X-Auth-Uid": "u1"})
    assert r.status_code == 200


async def test_levels(
    client: httpx.AsyncClient, guarded_scope: None, perms: FakePermissions
) -> None:
    instance_id = (await client.post(f"{U}/register", json={"owner_uid": "u1"})).json()["id"]
    await client.post(f"{U}/topics", json={"code": "工具"}, headers=as_user("u1"))
    await client.post(
        f"{U}/writes",
        json={"topic": "工具", "content": "用 bun", "occurred_at": at(9)},
        headers=as_user("u1"),
    )
    perms.grants[("MemoryUser", instance_id)]["reader"] = "READ"
    perms.grants[("MemoryUser", instance_id)]["writer"] = "WRITE"
    assert (await client.get(f"{U}/topics/工具", headers=as_user("reader"))).status_code == 200
    r = await client.post(
        f"{U}/writes",
        json={"topic": "工具", "content": "x", "occurred_at": at(9)},
        headers=as_user("reader"),
    )
    assert r.status_code == 403
    assert (await client.delete(f"{U}/entries/1", headers=as_user("writer"))).status_code == 403
    assert (await client.delete(f"{U}/entries/1", headers=as_user("u1"))).status_code == 200


async def test_uc_down_rejects(
    client: httpx.AsyncClient, guarded_scope: None, perms: FakePermissions
) -> None:
    await client.post(f"{U}/register", json={"owner_uid": "u1"})
    perms.down = True
    r = await client.get(f"{U}/topics", headers=as_user("u1"))
    assert r.status_code == 503


async def test_purge_instance_cleans_uc(
    client: httpx.AsyncClient, guarded_scope: None, perms: FakePermissions
) -> None:
    instance_id = (await client.post(f"{U}/register", json={"owner_uid": "u1"})).json()["id"]
    await client.post(f"{U}/topics", json={"code": "工具"}, headers=as_user("u1"))
    r = await client.delete(U, headers=as_user("u1"))
    assert r.status_code == 204
    assert perms.cleaned == [("MemoryUser", instance_id)]
    # 实例没了：再访问就是「未登记」
    r = await client.get(f"{U}/topics", headers=as_user("u1"))
    assert r.json()["code"] == "NOT_REGISTERED"


async def test_list_instances_filtered_by_permission(
    client: httpx.AsyncClient, perms: FakePermissions
) -> None:
    await add_scope("user_project", ["uid", "project"], check_permission=True)
    base = "/v1/scopes/user_project/instances"
    await client.post(f"{base}/uid=u1,project=a/register", json={"owner_uid": "u1"})
    await client.post(f"{base}/uid=u1,project=b/register", json={"owner_uid": "someone"})
    r = await client.get(base, params={"uid": "u1"}, headers=as_user("u1"))
    assert [i["key"]["project"] for i in r.json()["data"]] == ["a"]


# ───────────────────────────── 作用域管理（运营接口）


async def test_scope_admin_is_for_the_ops_center_only(client: httpx.AsyncClient) -> None:
    body = {"code": "team", "key_fields": ["team"], "check_permission": True}
    r = await client.post("/v1/admin/scopes", json=body, headers=as_user("admin"))
    assert r.status_code == 404, "租户里没有了"
    r = await client.post("/ops/v1/scopes", json=body, headers=as_user("admin"))
    assert r.status_code == 401, "没有运营中心的签名"
    r = await client.request(
        "POST", "/ops/v1/scopes", **ops_request("POST", "/ops/v1/scopes", body)
    )
    assert r.status_code == 201, r.text
    assert r.json()["data_code"] == "MemoryTeam"
    r = await client.get("/v1/scopes")
    assert [s["code"] for s in r.json()["data"]] == ["team"]
    path = "/ops/v1/scopes/team"
    r = await client.request("PATCH", path, **ops_request("PATCH", path, {"description": "团队"}))
    assert r.json()["description"] == "团队"


# ───────────────────────────── 租户


OTHER = "00000000-0000-0000-0000-00000000000b"


async def test_the_same_key_is_a_different_instance_in_each_tenant(
    client: httpx.AsyncClient, user_scope: None
) -> None:
    await topic(client, "偏好")
    await write(client, topic="偏好", content="默认中文", occurred_at=at(9))
    theirs = {"X-Tenant-Id": OTHER}
    r = await client.get(f"{U}/topics", headers=theirs)
    assert r.status_code == 200 and r.json()["topics"] == [], "别的租户里同一个 uid 是另一个实例"
    assert (await client.get(f"{U}/topics", headers={"X-Tenant-Id": ""})).status_code == 401


async def test_a_user_cannot_claim_another_tenant(
    client: httpx.AsyncClient, user_scope: None
) -> None:
    USERS_ELSEWHERE["mallory"] = OTHER
    r = await client.get(f"{U}/topics", headers=as_user("mallory"))
    assert r.status_code == 401, "用户中心在请求头的租户里找不到他"
    r = await client.get(f"{U}/topics", headers={**as_user("mallory"), "X-Tenant-Id": OTHER})
    assert r.status_code == 200


async def test_blocked_tenants_get_no_permission_and_delete_removes_their_data(
    client: httpx.AsyncClient, user_scope: None
) -> None:
    await topic(client, "偏好")
    await write(client, topic="偏好", content="默认中文", occurred_at=at(9))
    await client.post(f"{U}/topics", json={"code": "别人的"}, headers={"X-Tenant-Id": OTHER})

    # 不知道租户状态、只认权限：租户停用后用户中心说这个人没有权限 → 403。
    # 不带用户的内网调用（服务替自己的租户调）不经用户中心，照常 —— 设计接受的代价
    BLOCKED_TENANTS.add(TEST_TENANT)
    from atlas_memory.access import authz

    authz._snapshots = authz.AuthzSnapshots()
    assert (await client.get(f"{U}/topics", headers=as_user("u1"))).status_code == 403

    path = f"/ops/v1/tenants/{TEST_TENANT}"
    r = await client.request("DELETE", path, **ops_request("DELETE", path))
    assert r.status_code == 200 and r.json()["remaining"] is False
    assert r.json()["deleted"] == {
        "mem_revision": 1,
        "mem_entry": 1,
        "mem_topic": 1,
        "mem_instance": 1,
    }
    r = await client.get(f"{U}/topics", headers={"X-Tenant-Id": OTHER})
    assert [t["code"] for t in r.json()["topics"]] == ["别人的"], "别的租户的不动"


async def test_create_tenant_needs_nothing_and_can_be_redone(client: httpx.AsyncClient) -> None:
    path = f"/ops/v1/tenants/{OTHER}"
    for _ in range(2):
        r = await client.request("PUT", path, **ops_request("PUT", path, {}))
        assert r.status_code == 200, r.text
    assert (await client.put(path, json={})).status_code == 401, "没有运营中心的签名"
