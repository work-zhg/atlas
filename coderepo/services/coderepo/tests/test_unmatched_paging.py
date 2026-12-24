"""对不上的账号一页页取：凑够一屏就停、翻满上限就停、实例没有下一页才算完。

不连数据库：代码平台、仓储用假的；目录里建库、清表的夹具在这里换成空的。
"""

from __future__ import annotations

from collections.abc import Collection, Iterator
from types import SimpleNamespace
from typing import Any, cast
from uuid import UUID, uuid4

import httpx
import pytest
from atlas_coderepo.accounts.service import UNMATCHED_HOST_PAGES, UNMATCHED_PAGE, AccountService
from atlas_coderepo.instances import HostUser, HostUserPage, Instance
from atlas_coderepo.instances.adapters.gitea import GiteaHost

_INSTANCE = cast(Instance, SimpleNamespace(instance_uuid=uuid4()))


@pytest.fixture(scope="module", autouse=True)
def _database() -> Iterator[None]:
    yield


@pytest.fixture(autouse=True)
def _clean() -> Iterator[None]:
    yield


class _Host:
    """假代码平台：pages[i] 是第 i+1 页。"""

    def __init__(self, pages: list[list[str]]) -> None:
        self.pages, self.asked = pages, 0

    async def users(self, page: int = 1, q: str | None = None) -> HostUserPage:
        self.asked += 1
        items = [HostUser(id=i, username=f"u{i}") for i in self.pages[page - 1]]
        return HostUserPage(items, more=page < len(self.pages))


class _Repo:
    def __init__(self, linked: set[str]) -> None:
        self.linked = linked

    async def linked_remotes(self, instance_uuid: UUID, ids: Collection[str]) -> set[str]:
        return self.linked & set(ids)


def _service(host: _Host, linked: set[str]) -> AccountService:
    async def _open(_: Any, **__: Any) -> _Host:
        return host

    service = AccountService.__new__(AccountService)
    service.repo = _Repo(linked)  # type: ignore[assignment]
    service.registry = SimpleNamespace(host=_open)  # type: ignore[assignment]
    return service


def _pages(count: int, size: int = 50) -> list[list[str]]:
    return [[f"{p}-{i}" for i in range(size)] for p in range(count)]


async def test_a_full_screen_stops_after_one_host_page() -> None:
    host = _Host(_pages(3))
    found = await _service(host, set()).unmatched(_INSTANCE)
    assert host.asked == 1 and len(found.items) == 50 and found.next_page == 2


async def test_pages_with_few_unmatched_are_joined() -> None:
    """一页里只剩几个时接着翻，不让人点一次只多出两行。"""
    pages = _pages(6)
    linked = {i for page in pages for i in page[5:]}  # 每页剩 5 个
    host = _Host(pages)
    found = await _service(host, linked).unmatched(_INSTANCE)
    assert len(found.items) == UNMATCHED_PAGE and host.asked == 4 and found.next_page == 5
    rest = await _service(host, linked).unmatched(_INSTANCE, page=5)
    assert len(rest.items) == 10 and rest.next_page is None


async def test_nothing_unmatched_does_not_read_the_whole_instance() -> None:
    pages = _pages(UNMATCHED_HOST_PAGES + 5)
    host = _Host(pages)
    found = await _service(host, {i for p in pages for i in p}).unmatched(_INSTANCE)
    assert found.items == [] and host.asked == UNMATCHED_HOST_PAGES
    assert found.next_page == UNMATCHED_HOST_PAGES + 1


async def test_a_filtered_page_still_knows_there_is_more() -> None:
    """Gitea 是取回来再按名字筛的：筛完是空的，只要原来那一页是满的就还有下一页。"""

    def answer(request: httpx.Request) -> httpx.Response:
        full = request.url.params["page"] == "1"
        rows = [
            {"id": i, "login": f"dev{i}", "email": "", "prohibit_login": False}
            for i in range(GiteaHost.max_per_page if full else 3)
        ]
        return httpx.Response(200, json=rows)

    host = GiteaHost.__new__(GiteaHost)

    async def _request(method: str, path: str, **kw: Any) -> httpx.Response:
        return answer(httpx.Request(method, f"http://gitea{path}", params=kw.get("params")))

    host.request = _request  # type: ignore[method-assign]
    first, last = await host.users(1, "zhou"), await host.users(2, "dev")
    assert first.items == [] and first.more
    assert len(last.items) == 3 and not last.more
