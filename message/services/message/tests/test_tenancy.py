from __future__ import annotations

from atlas_message.db.models import Base
from atlas_message.ops import MessageTenantLifecycle
from atlas_tenancy import TenantOwned
from conftest import OTHER_TENANT, TENANT, World


def test_every_table_is_tenant_owned_and_purged() -> None:
    mapped = {m.class_ for m in Base.registry.mappers}
    assert all(issubclass(m, TenantOwned) for m in mapped)
    assert mapped == set(MessageTenantLifecycle.purge_order)


async def test_purge_removes_only_that_tenant(world: World) -> None:
    bot = await world.add_bot()
    await world.link(bot)
    await world.say(bot, "你好")
    await world.add_bot("demo_other", tenant=OTHER_TENANT)
    lifecycle = MessageTenantLifecycle(world.ms.sessions)
    for _ in range(20):
        report = await lifecycle.delete(TENANT)
    assert not report.remaining
    left = {t: len(world.rows(t)) for t in Base.metadata.tables if t.startswith("msg_")}
    assert left.pop("msg_bot") == 1
    assert set(left.values()) == {0}
