"""整条链路连真的 StarRocks 跑一遍：业务库 → 原始 → 维度、明细、汇总 → 企业发布库。

只有 SeaTunnel 是替身：照它的配置去业务库读，用 Stream Load 写进临时块（真的 SeaTunnel 怎么写，在
test_seatunnel.py 里单独验证）。
"""

from __future__ import annotations

import json
import os
from collections.abc import AsyncIterator
from datetime import timedelta
from typing import Any
from uuid import uuid4

import httpx
import pytest
from atlas_dataplatform.schedule import BackfillPlan
from atlas_dataplatform.warehouse import (
    FixedAccounts,
    StarRocksWarehouse,
    WarehouseAccount,
    WarehouseError,
    WarehouseRole,
)
from atlas_dataplatform.warehouse.client import WarehouseClient
from atlas_dataplatform.warehouse.roles import bootstrap
from business import Business
from conftest import SR_ROOT_PASSWORD, starrocks_address
from fakes import beijing
from sqlalchemy import text
from world import D, World

pytestmark = pytest.mark.starrocks

#: 计算节点的导入端口：入口节点会转到容器里的地址，宿主机连不上，所以直接写计算节点
LOAD_URL = os.environ.get("ATLAS_TEST_STARROCKS_LOAD", "http://127.0.0.1:18040")

A, B = uuid4(), uuid4()
WANG, LI, ZHAO = uuid4(), uuid4(), uuid4()
DEV, OPS_DEPT = uuid4(), uuid4()
ASSISTANT = uuid4()
KEY_AGENT, KEY_PERSON, KEY_SYSTEM, KEY_B = (uuid4() for _ in range(4))
CHAT = uuid4()


@pytest.fixture
async def real(sessions: Any, business: Business) -> AsyncIterator[World]:
    accounts = dict(await bootstrap(*starrocks_address(), SR_ROOT_PASSWORD))
    client = WarehouseClient(*starrocks_address(), FixedAccounts(accounts))
    # 每次从空的开始。★ 只能指向专门给测试用的那一套
    rows = await client.query(
        WarehouseRole.ADMIN,
        "SELECT TABLE_SCHEMA AS s, TABLE_NAME AS t FROM information_schema.tables "
        "WHERE TABLE_SCHEMA IN ('ods', 'dw') AND TABLE_NAME <> 'data_freshness'",
    )
    drops = [f"DROP TABLE IF EXISTS `{r['s']}`.`{r['t']}` FORCE" for r in rows]
    await client.execute(WarehouseRole.ADMIN, *drops)
    w = await World.build(sessions, business, warehouse=StarRocksWarehouse(client))
    await w.dp.accounts.save(accounts)
    w.kube.run = _stream_load(w, accounts[WarehouseRole.SYNC])
    yield w
    await w.aclose()


def _stream_load(world: World, account: WarehouseAccount) -> Any:
    async def run(config: dict[str, Any]) -> str:
        (source,), (sink,) = config["source"], config["sink"]
        async with world.business.engine.connect() as conn:
            await conn.execute(text("SET TIME ZONE 'UTC'"))
            rows = (await conn.execute(text(source["query"]))).mappings().all()
        body = json.dumps([dict(r) for r in rows], default=str, ensure_ascii=False).encode()
        async with httpx.AsyncClient(timeout=30) as http:
            reply = await http.put(
                f"{LOAD_URL}/api/{sink['database']}/{sink['table']}/_stream_load",
                content=body,
                auth=(account.account, account.password),
                headers={
                    "Expect": "100-continue",
                    "label": f"{sink['labelPrefix']}_{uuid4().hex[:8]}",
                    "format": "json",
                    "strip_outer_array": "true",
                    "temporary_partitions": sink["starrocks.config"]["temporary_partitions"],
                },
            )
        result = reply.json()
        assert result["Status"] == "Success", result
        return "Succeeded"

    return run


async def _seed(b: Business) -> None:
    await b.execute(
        "INSERT INTO dept VALUES (:t, :d, :n)",
        {"t": A, "d": DEV, "n": "研发部"},
        {"t": A, "d": OPS_DEPT, "n": "运维部"},
    )
    await b.execute(
        "INSERT INTO person VALUES (:t, :u, :n, 'member', :d, '138')",
        {"t": A, "u": WANG, "n": "小王", "d": DEV},
        {"t": A, "u": LI, "n": "小李", "d": None},
        {"t": B, "u": ZHAO, "n": "乙家的人", "d": None},
    )
    await b.execute("INSERT INTO agent VALUES (:t, :a, '通用助手')", {"t": A, "a": ASSISTANT})
    await b.execute(
        "INSERT INTO api_key VALUES (:t, :k, :u, :c, :code, 'sk')",
        {"t": A, "k": KEY_AGENT, "u": None, "c": "Agent", "code": str(ASSISTANT)},
        {"t": A, "k": KEY_PERSON, "u": LI, "c": "Person", "code": None},
        {"t": A, "k": KEY_SYSTEM, "u": None, "c": "Service", "code": "knowledge"},
        {"t": B, "k": KEY_B, "u": ZHAO, "c": "Person", "code": None},
    )
    await b.execute(
        "INSERT INTO thread VALUES (:t, :h, :u, '标题')", {"t": A, "h": CHAT, "u": WANG}
    )
    ten = beijing("2026-12-22 10:00")
    # 小王在会话里用通用助手问了两次，一次失败
    await b.call(ten, tenant_uuid=A, call_uuid=uuid4(), key_uuid=KEY_AGENT, session_key=str(CHAT),
                 cost="0.500001")  # fmt: skip
    await b.call(ten, tenant_uuid=A, call_uuid=uuid4(), key_uuid=KEY_AGENT, session_key=str(CHAT),
                 status="error", error_category="timeout", cost=0)  # fmt: skip
    await b.call(ten, tenant_uuid=A, call_uuid=uuid4(), key_uuid=KEY_PERSON, cost="0.25")
    await b.call(ten, tenant_uuid=A, call_uuid=uuid4(), key_uuid=KEY_SYSTEM, cost="0.1")
    await b.call(ten, tenant_uuid=A, call_uuid=uuid4(), cost="0.05")
    await b.call(ten, tenant_uuid=B, call_uuid=uuid4(), key_uuid=KEY_B, cost="9")
    # 北京时间 12-21 和 12-23 的，不算在 12-22 里
    await b.call(beijing("2026-12-21 23:59"), tenant_uuid=A, call_uuid=uuid4(), cost="100")
    await b.call(beijing("2026-12-23 00:00"), tenant_uuid=A, call_uuid=uuid4(), cost="100")


async def _as_reader(world: World, tenant: Any) -> WarehouseClient:
    c = world.registry.connections[tenant]
    return WarehouseClient(
        *starrocks_address(),
        FixedAccounts({WarehouseRole.ADMIN: WarehouseAccount(c.account, c.password)}),
    )


async def test_model_usage_from_source_to_report(real: World) -> None:
    dp = real.dp
    await _seed(real.business)
    # 企业先开通，数据后到：视图建在空表上
    # 逐个：两个企业
    for tenant in (A, B):
        await dp.outlets.open(tenant)
    await dp.schedule.open_daily(real.clock())
    await real.drive()
    failed = {c: r.error for c, r in (await real.runs()).items() if r.status != "succeeded"}
    assert failed == {}
    assert (
        await dp.releases.refresh_freshness((await dp.schedule.topic_tables())["model_usage"]) == D
    )

    mine, other = await _as_reader(real, A), await _as_reader(real, B)
    c = real.registry.connections[A]
    role = WarehouseRole.ADMIN
    try:
        rows = await mine.query(
            role,
            "SELECT user_name, dept_name, agent_name, SUM(call_count) AS n, "
            "SUM(success_count) AS ok, SUM(cost) AS cost "
            f"FROM {c.database}.dws_model_usage_day WHERE biz_date = '2026-12-22' "
            "GROUP BY user_name, dept_name, agent_name",
        )
        got = {
            (r["user_name"], r["dept_name"], r["agent_name"]): (
                int(r["n"]),
                int(r["ok"]),
                str(r["cost"]),
            )
            for r in rows
        }
        assert got == {
            ("小王", "研发部", "通用助手"): (2, 1, "0.500001"),
            ("小李", "没有部门", "未知"): (1, 1, "0.250000"),
            ("系统功能", "系统功能", "系统功能"): (1, 1, "0.100000"),
            ("未知", "未知", "未知"): (1, 1, "0.050000"),
        }
        started = await mine.scalar(
            role, f"SELECT MIN(started_at) FROM {c.database}.dwd_model_call"
        )
        assert str(started) == "2026-12-22 02:00:00", "时刻按世界标准时间存"
        fresh = await mine.query(role, f"SELECT * FROM {c.database}.data_freshness")
        assert {str(r["biz_date"]) for r in fresh} == {"2026-12-22"}
        theirs = real.registry.connections[B].database
        assert await other.scalar(role, f"SELECT SUM(cost) FROM {theirs}.dwd_model_call") == 9
        # 逐个：几种越权的读法
        for sql in (
            f"SELECT * FROM {theirs}.dwd_model_call",
            "SELECT * FROM dw.dwd_model_call",
            "SELECT * FROM ods.ods_user",
        ):
            with pytest.raises(WarehouseError):
                await mine.query(role, sql)

        # 会话删了、人调了部门，第二天：前一天的归属不变，见过的会话还在
        await real.business.execute("DELETE FROM thread")
        await real.business.execute("UPDATE person SET dept_uuid = :d WHERE user_uuid = :u",
                                    {"d": OPS_DEPT, "u": WANG})  # fmt: skip
        await real.business.call(beijing("2026-12-23 09:00"), tenant_uuid=A, call_uuid=uuid4(),
                                 key_uuid=KEY_AGENT, session_key=str(CHAT), cost=1)  # fmt: skip
        real.clock.forward(days=1)
        await dp.schedule.open_daily(real.clock())
        await real.drive()
        rows = await mine.query(
            role,
            f"SELECT biz_date, dept_name FROM {c.database}.dwd_model_call "
            "WHERE user_name = '小王' GROUP BY biz_date, dept_name ORDER BY biz_date",
        )
        assert [(str(r["biz_date"]), r["dept_name"]) for r in rows] == [
            ("2026-12-22", "研发部"),
            ("2026-12-23", "运维部"),
        ]

        # 补 12-21：人员没有那天的快照，借 12-22 的
        past = D - timedelta(days=1)
        syncs = ("ods_model_call", "ods_api_key", "ods_thread", "ods_agent", "ods_user", "ods_dept")
        plan = BackfillPlan(syncs, past, past, True, "补")
        await dp.schedule.backfill(plan, now=real.clock(), operator="甲")
        await real.drive(rounds=20)
        total = await mine.scalar(
            role,
            f"SELECT SUM(cost) FROM {c.database}.dws_model_usage_day WHERE biz_date = '{past}'",
        )
        assert total == 100
        borrowed = await dp.releases.get(await real.table("dim_user"), past)
        assert borrowed is not None
        user = await dp.releases.get(await real.table("ods_user"), past)
        assert user is not None
        assert user.borrowed_from == D

        # 关闭甲：立刻读不到；清完之后总表里没有它的行，乙的还在
        await dp.outlets.close(A)
        with pytest.raises(WarehouseError):
            await mine.query(role, f"SELECT * FROM {c.database}.dwd_model_call")
        remaining = True
        while remaining:
            _, remaining = await dp.outlets.purge(A, tables=4)
        calls = await real.table("dwd_model_call")
        assert await dp.releases.rows_of(calls, D) == 1
        assert await other.scalar(role, f"SELECT COUNT(*) FROM {theirs}.dwd_model_call") == 1
    finally:
        await mine.aclose()
        await other.aclose()
        # 逐个：收掉两个企业的出口
        for tenant in (A, B):
            if await dp.closed.get(tenant) is None:
                await dp.outlets.close(tenant)
