"""个人 Key 的限额：管理员定上限，本人只能在里面改。

不连数据库：目录里建库、清表的夹具在这里换成空的。
"""

from __future__ import annotations

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from unittest.mock import MagicMock
from uuid import uuid4

import pytest
from atlas_modelgateway.db.models import GwApiKey, GwAudit
from atlas_modelgateway.errors import Invalid
from atlas_modelgateway.keys import KeyLimits, KeyService

NONE = KeyLimits()
JUNE = datetime(2027, 6, 1, tzinfo=UTC)


@pytest.fixture(scope="module", autouse=True)
def _environment() -> Iterator[None]:
    yield


@pytest.fixture(autouse=True)
def _clean_tables() -> Iterator[None]:
    yield


def _service() -> KeyService:
    session = MagicMock()
    session.info = {}
    return KeyService(session, MagicMock(), MagicMock(), MagicMock())


def _key(key_type: str = "user", **kw: object) -> GwApiKey:
    return GwApiKey(uuid=uuid4(), tenant_uuid=uuid4(), user_uuid=uuid4(), key_type=key_type, **kw)


def _budget(value: int | None) -> KeyLimits:
    return KeyLimits(monthly_budget=None if value is None else Decimal(value))


async def test_the_owner_cannot_go_over_or_clear_the_cap() -> None:
    keys, key = _service(), _key()
    await keys.cap(key, KeyLimits(Decimal(50), 10, JUNE), actor="admin")
    assert KeyLimits.of(key) == KeyLimits(Decimal(50), 10, JUNE), "定了上限马上按上限管"

    for over in (
        _budget(51),
        KeyLimits(rpm=11),
        KeyLimits(expires_at=JUNE + timedelta(days=1)),
    ):
        with pytest.raises(Invalid, match="管理员定的上限"):
            await keys.update(key, limits=over, actor="me")
    assert key.monthly_budget == 50

    await keys.update(key, limits=KeyLimits(Decimal(20), 5, JUNE - timedelta(days=9)), actor="me")
    assert (key.monthly_budget, key.rpm) == (20, 5)
    await keys.update(key, limits=NONE, actor="me")
    assert KeyLimits.of(key) == KeyLimits(Decimal(50), 10, JUNE), "清空 = 跟着上限走"


@pytest.mark.parametrize(
    ("mine", "old", "new", "then"),
    [
        (None, None, 50, 50),  # 原来不限
        (80, None, 50, 50),  # 原来定得比上限高
        (30, None, 50, 30),  # 自己定得更低的不动
        (50, 50, 100, 100),  # 一直跟着上限走的，上限调高也跟着
        (30, 50, 100, 30),
        (50, 50, None, None),  # 取消上限
        (30, 50, None, 30),
    ],
)
async def test_what_happens_to_the_limit_when_the_cap_moves(
    mine: int | None, old: int | None, new: int | None, then: int | None
) -> None:
    key = _key(
        monthly_budget=_budget(mine).monthly_budget, cap_monthly_budget=_budget(old).monthly_budget
    )
    keys = _service()
    await keys.cap(key, _budget(new), actor="admin")
    assert key.monthly_budget == _budget(then).monthly_budget
    [entry] = [c.args[0] for c in keys.session.add.call_args_list]  # type: ignore[attr-defined]
    assert isinstance(entry, GwAudit) and entry.action == "key.cap"


async def test_client_keys_have_no_cap() -> None:
    keys, key = _service(), _key("client")
    with pytest.raises(Invalid):
        await keys.cap(key, _budget(50), actor="admin")
    await keys.update(key, limits=_budget(500), actor="admin")
    assert key.monthly_budget == 500
