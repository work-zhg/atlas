from __future__ import annotations

from collections import defaultdict
from collections.abc import AsyncIterator
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest
from atlas_dataplatform.schedule import BackfillPlan
from business import Business
from compute import ComputingWarehouse
from fakes import beijing
from world import D, World

A, B = uuid4(), uuid4()
WANG, LI, ZHAO = uuid4(), uuid4(), uuid4()
DEV, OPS_DEPT = uuid4(), uuid4()
ASSISTANT = uuid4()
KEY_AGENT, KEY_PERSON, KEY_SYSTEM, KEY_B = (uuid4() for _ in range(4))
CHAT = uuid4()


@pytest.fixture
async def full(sessions: Any, business: Business) -> AsyncIterator[World]:
    w = await World.build(sessions, business, warehouse=ComputingWarehouse())

    async def run(config: dict[str, Any]) -> str:
        (source,), (sink,) = config["source"], config["sink"]
        name = sink["starrocks.config"]["temporary_partitions"]
        w.warehouse.load(sink["table"], name, business.select(source["query"]))
        return "Succeeded"

    w.kube.run = run
    yield w
    await w.aclose()


def _seed(b: Business) -> None:
    for tenant, name in ((A, "甲"), (B, "乙")):
        b.add("tenant", tenant_uuid=tenant, tenant_name=name, opened_at=beijing("2026-01-05 09:00"))
    b.add("dept", tenant_uuid=A, dept_uuid=DEV, dept_name="研发部")
    b.add("dept", tenant_uuid=A, dept_uuid=OPS_DEPT, dept_name="运维部")
    for tenant, user, name, dept in (
        (A, WANG, "小王", DEV), (A, LI, "小李", None), (B, ZHAO, "乙家的人", None),
    ):  # fmt: skip
        b.add("person", tenant_uuid=tenant, user_uuid=user, user_name=name, user_type="member",
              dept_uuid=dept, phone="138")  # fmt: skip
    b.add("agent", tenant_uuid=A, agent_uuid=ASSISTANT, agent_name="通用助手")
    for tenant, key, user, kind, code in (
        (A, KEY_AGENT, None, "Agent", str(ASSISTANT)),
        (A, KEY_PERSON, LI, "Person", None),
        (A, KEY_SYSTEM, None, "Service", "knowledge"),
        (B, KEY_B, ZHAO, "Person", None),
    ):
        b.add("api_key", tenant_uuid=tenant, key_uuid=key, user_uuid=user, client_type=kind,
              client_code=code, secret="sk")  # fmt: skip
    b.add("thread", tenant_uuid=A, thread_uuid=CHAT, created_by_uuid=WANG, title="标题")
    ten = beijing("2026-12-22 10:00")
    b.call(ten, tenant_uuid=A, call_uuid=uuid4(), key_uuid=KEY_AGENT, session_key=str(CHAT),
           cost="0.500001")  # fmt: skip
    b.call(ten, tenant_uuid=A, call_uuid=uuid4(), key_uuid=KEY_AGENT, session_key=str(CHAT),
           status="error", error_category="timeout", cost=0)  # fmt: skip
    b.call(ten, tenant_uuid=A, call_uuid=uuid4(), key_uuid=KEY_PERSON, cost="0.25")
    b.call(ten, tenant_uuid=A, call_uuid=uuid4(), key_uuid=KEY_SYSTEM, cost="0.1")
    b.call(ten, tenant_uuid=A, call_uuid=uuid4(), cost="0.05")
    b.call(ten, tenant_uuid=B, call_uuid=uuid4(), key_uuid=KEY_B, cost="9")
    b.call(beijing("2026-12-21 23:59"), tenant_uuid=A, call_uuid=uuid4(), cost="100")
    b.call(beijing("2026-12-23 00:00"), tenant_uuid=A, call_uuid=uuid4(), cost="100")


def _read(world: World, tenant: UUID, view: str) -> list[dict[str, Any]]:
    rows = world.warehouse.read("tenant_views", view)
    return [r for r in rows if r["tenant_uuid"] == str(tenant)]


def _totals(world: World, day: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for r in world.warehouse.read("platform_views", "dws_tenant_usage_day"):
        if str(r["biz_date"]) == day:
            out[r["tenant_name"]] = out.get(r["tenant_name"], 0) + r["cost"]
    return out


async def test_model_usage_from_source_to_report(full: World) -> None:
    dp = full.dp
    _seed(full.business)
    await dp.views.publish()
    await dp.schedule.open_daily(full.clock())
    await full.drive()
    failed = {c: r.error for c, r in (await full.runs()).items() if r.status != "succeeded"}
    assert failed == {}
    assert await dp.freshness.refresh((await dp.schedule.topic_tables())["model_usage"]) == D
    assert {str(r[2]) for r in full.warehouse.small["data_freshness"].values()} == {"2026-12-22"}

    got: dict[Any, list[Any]] = defaultdict(lambda: [0, 0, Decimal(0)])
    for r in _read(full, A, "dws_model_usage_day"):
        assert str(r["biz_date"]) == "2026-12-22"
        sums = got[r["user_name"], r["dept_name"], r["agent_name"]]
        sums[0] += r["call_count"]
        sums[1] += r["success_count"]
        sums[2] += r["cost"]
    assert got == {
        ("小王", "研发部", "通用助手"): [2, 1, Decimal("0.500001")],
        ("小李", "没有部门", "未知"): [1, 1, Decimal("0.25")],
        ("系统功能", "系统功能", "系统功能"): [1, 1, Decimal("0.1")],
        ("未知", "未知", "未知"): [1, 1, Decimal("0.05")],
    }
    calls = _read(full, A, "dwd_model_call")
    assert {r["started_at"] for r in calls} == {datetime(2026, 12, 22, 2)}, "时刻按世界标准时间存"
    assert [r["cost"] for r in _read(full, B, "dwd_model_call")] == [9], "各看各的"

    business = full.business
    business.tables["thread"].clear()
    next(p for p in business.tables["person"] if p["user_uuid"] == WANG)["dept_uuid"] = OPS_DEPT
    business.call(beijing("2026-12-23 09:00"), tenant_uuid=A, call_uuid=uuid4(),
                  key_uuid=KEY_AGENT, session_key=str(CHAT), cost=1)  # fmt: skip
    full.clock.forward(days=1)
    await dp.schedule.open_daily(full.clock())
    await full.drive()
    rows = [r for r in _read(full, A, "dwd_model_call") if r["user_name"] == "小王"]
    assert {(str(r["biz_date"]), r["dept_name"]) for r in rows} == {
        ("2026-12-22", "研发部"),
        ("2026-12-23", "运维部"),
    }

    past = D - timedelta(days=1)
    syncs = ("ods_model_call", "ods_api_key", "ods_thread", "ods_agent", "ods_user", "ods_dept",
             "ods_tenant")  # fmt: skip
    plan = BackfillPlan(syncs, past, past, True, "补")
    await dp.schedule.backfill(plan, now=full.clock(), operator="甲")
    await full.drive(rounds=20)
    usage = _read(full, A, "dws_model_usage_day")
    assert sum(r["cost"] for r in usage if str(r["biz_date"]) == str(past)) == 100
    assert await dp.releases.get(await full.table("dim_user"), past) is not None
    user = await dp.releases.get(await full.table("ods_user"), past)
    assert user is not None
    assert user.borrowed_from == D

    assert _totals(full, "2026-12-22") == {"甲": Decimal("0.900001"), "乙": 9}
    await dp.views.close(A)
    remaining = True
    while remaining:
        _, remaining = await dp.views.purge(A, tables=4)
    assert await dp.releases.rows_of(await full.table("dwd_model_call"), D) == 1
    assert len(_read(full, B, "dwd_model_call")) == 1
    kept = {"已关闭的企业": Decimal("0.900001"), "乙": 9}
    assert _totals(full, "2026-12-22") == kept
    full.business.tables["tenant"][1]["tenant_name"] = "乙（改名）"
    again = BackfillPlan(("dws_tenant_usage_day",), D, D, True, "重算")
    await dp.schedule.backfill(again, now=full.clock(), operator="甲")
    await full.drive(rounds=20)
    assert _totals(full, "2026-12-22") == kept, "关闭以后重算，合计还在"
