"""智能体历史版本：列表分页、不带配置；配置按版本号单独取。

不连数据库：仓储用假的，按真仓储的约定（新的在前、只给比 before 更早的、最多 limit 条）返回。
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import httpx
import pytest
from atlas_agent.api.v1 import agents
from atlas_agent.auth import authz
from atlas_agent.deps import get_agent_service
from atlas_agent.errors import NotFound
from atlas_agent.services.agent import AgentService
from fastapi import FastAPI
from httpx import ASGITransport

_AGENT = uuid4()


class _Repo:
    """假仓储：一共 count 个发布版本。"""

    def __init__(self, count: int) -> None:
        self.rows = [
            SimpleNamespace(
                agent_version_uuid=uuid4(),
                version=n,
                created_at=datetime(2026, 12, 1, tzinfo=UTC),
                note=f"第 {n} 版",
                spec={"system_prompt": f"提示词 {n}"},
            )
            for n in range(count, 0, -1)
        ]

    async def list_versions(
        self, agent_id: UUID, *, limit: int, before: int | None = None
    ) -> list[Any]:
        return [r for r in self.rows if before is None or r.version < before][:limit]

    async def release(self, agent_id: UUID, version: int) -> Any:
        return next((r for r in self.rows if r.version == version), None)


def _service(count: int) -> AgentService:
    service = AgentService.__new__(AgentService)
    service._repo = _Repo(count)  # type: ignore[assignment]
    return service


async def test_every_version_is_reached_page_by_page() -> None:
    service = _service(5)
    seen: list[int] = []
    before: int | None = None
    for _ in range(3):
        page = await service.list_versions(_AGENT, limit=2, before=before)
        seen += [v.version for v in page.data]
        if page.next_cursor is None:
            break
        before = int(page.next_cursor)
    assert seen == [5, 4, 3, 2, 1]


async def test_a_full_last_page_has_no_next() -> None:
    """正好取完时不给游标：给了前端会多一个点了没反应的「加载更多」。"""
    assert (await _service(2).list_versions(_AGENT, limit=2)).next_cursor is None
    assert (await _service(3).list_versions(_AGENT, limit=2)).next_cursor == 2
    assert (await _service(0).list_versions(_AGENT, limit=2)).data == []


async def test_a_missing_version_is_not_found() -> None:
    with pytest.raises(NotFound):
        await _service(2).get_version(_AGENT, 9)


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    service = _service(3)

    async def _agent(agent_id: UUID) -> Any:
        return SimpleNamespace(agent_uuid=agent_id)

    async def _require(*_: Any) -> None:
        return None

    service.agent = _agent  # type: ignore[method-assign]
    service.access = SimpleNamespace(require=_require)  # type: ignore[assignment]
    app = FastAPI()
    app.include_router(agents.router, prefix="/v1")
    app.dependency_overrides[authz.current_principal] = lambda: SimpleNamespace(uid=uuid4())
    app.dependency_overrides[get_agent_service] = lambda: service
    async with httpx.AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


async def test_the_list_leaves_out_the_spec(client: httpx.AsyncClient) -> None:
    body = (await client.get(f"/v1/agents/{_AGENT}/versions", params={"limit": 2})).json()
    assert [sorted(v) for v in body["data"]] == [["created_at", "id", "note", "version"]] * 2
    assert body["next_cursor"] == 2
    rest = await client.get(f"/v1/agents/{_AGENT}/versions", params={"cursor": body["next_cursor"]})
    assert [v["version"] for v in rest.json()["data"]] == [1]


async def test_one_version_comes_with_its_spec(client: httpx.AsyncClient) -> None:
    body = (await client.get(f"/v1/agents/{_AGENT}/versions/2")).json()
    assert body["version"] == 2 and body["spec"]["system_prompt"] == "提示词 2"
