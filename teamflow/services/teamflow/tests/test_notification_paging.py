from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any
from uuid import UUID, uuid4

import pytest
from atlas_teamflow.errors import Invalid
from atlas_teamflow.inbox.service import InboxService

_NOW = datetime(2026, 12, 24, tzinfo=UTC)


@pytest.fixture(scope="module", autouse=True)
def _test_database() -> Iterator[None]:
    yield


@pytest.fixture(autouse=True)
def _clean() -> Iterator[None]:
    yield


class _Repo:
    def __init__(self, rows: list[Any]) -> None:
        self.rows = sorted(rows, key=lambda r: (r.updated_at, r.uuid), reverse=True)

    async def notifications(
        self, uid: UUID, *, unread_only: bool, limit: int, after: tuple[datetime, UUID] | None
    ) -> list[Any]:
        rest = [r for r in self.rows if after is None or (r.updated_at, r.uuid) < after]
        return rest[:limit]


def _inbox(times: list[datetime]) -> tuple[InboxService, list[UUID]]:
    repo = _Repo([SimpleNamespace(uuid=uuid4(), updated_at=t) for t in times])
    inbox = InboxService.__new__(InboxService)
    inbox.repo = repo  # type: ignore[assignment]
    return inbox, [r.uuid for r in repo.rows]


async def test_every_notification_is_reached_even_with_equal_times() -> None:
    inbox, want = _inbox([_NOW] * 5 + [_NOW - timedelta(minutes=1)] * 2)
    seen: list[UUID] = []
    cursor: str | None = None
    for _ in range(4):
        page = await inbox.notifications(uuid4(), limit=2, cursor=cursor)
        seen += [n.uuid for n in page.items]
        cursor = page.next_cursor
        if cursor is None:
            break
    assert seen == want


async def test_the_last_full_page_has_no_next() -> None:
    inbox, _ = _inbox([_NOW] * 2)
    assert (await inbox.notifications(uuid4(), limit=2)).next_cursor is None


async def test_a_broken_cursor_is_a_client_error() -> None:
    inbox, _ = _inbox([])
    with pytest.raises(Invalid):
        await inbox.notifications(uuid4(), cursor="不是游标")
