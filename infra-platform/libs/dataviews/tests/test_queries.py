from __future__ import annotations

import asyncio
import random
from dataclasses import replace
from datetime import datetime
from uuid import UUID

import pytest
from atlas_base import localize
from atlas_dataviews import (
    Asker,
    GrantedPermit,
    Limits,
    LocalGate,
    PersonPermit,
    Rows,
    SqlRefused,
    ViewCatalog,
    ViewDenied,
    ViewGrants,
    ViewQueries,
    ViewsBusy,
    ViewsUnreadable,
    Why,
    literal,
)
from atlas_ucclient import Level
from view_lake import CALLS, NORTH, TENANT_DAY, UNTIL, USAGE, VIEWS, Lake

LIMITS = Limits(seconds=10, rows=100)
NONE = GrantedPermit()

MONTH = f"""SELECT dept_name, SUM(cost) AS cost
FROM {USAGE}
WHERE biz_date >= DATE_TRUNC('month', CURDATE())
GROUP BY dept_name
ORDER BY cost DESC"""


async def test_the_example_in_the_design(queries: ViewQueries, lake: Lake, north) -> None:
    found = await queries.run(MONTH, north, NONE, LIMITS)
    assert found.rows == [("研发部", 270.0), ("财务部", 30.0)]
    assert [(c.name, c.type, c.title, c.unit) for c in found.columns] == [
        ("dept_name", "text", "部门", ""),
        ("cost", "number", "费用", "元"),
    ]
    assert found.checked.until == UNTIL
    assert found.checked.rewritten
    sent = " ".join(lake.sent[0].split())
    assert f"FROM `tenant_views`.`{USAGE}` WHERE `tenant_uuid` = '{NORTH}' ) AS `{USAGE}`" in sent
    assert "DATE_TRUNC('month', CAST('2026-12-30' AS DATE))" in sent


@pytest.mark.parametrize(
    ("written", "sent"),
    [
        ("CURDATE()", "CAST('2026-12-30' AS DATE)"),
        ("CURRENT_DATE", "CAST('2026-12-30' AS DATE)"),
        ("CURRENT_DATE()", "CAST('2026-12-30' AS DATE)"),
        ("NOW()", "CAST('2026-12-30 14:27:00' AS DATETIME)"),
        ("CURRENT_TIMESTAMP", "CAST('2026-12-30 14:27:00' AS DATETIME)"),
        ("LOCALTIMESTAMP()", "CAST('2026-12-30 14:27:00' AS DATETIME)"),
        ("SYSDATE()", "CAST('2026-12-30 14:27:00' AS DATETIME)"),
        ("UNIX_TIMESTAMP()", "UNIX_TIMESTAMP(CAST('2026-12-30 14:27:00' AS DATETIME))"),
        ("DATE(NOW())", "DATE(CAST('2026-12-30 14:27:00' AS DATETIME))"),
        (
            "CURDATE() - INTERVAL 1 DAY",
            "CAST('2026-12-30' AS DATE) - INTERVAL 1 DAY",
        ),
        (
            "DATE_DIFF('hour', NOW(), started_at)",
            "DATE_DIFF('hour', CAST('2026-12-30 14:27:00' AS DATETIME), `started_at`)",
        ),
    ],
)
async def test_today_is_the_moment_of_the_data(
    queries: ViewQueries, north, written: str, sent: str
) -> None:
    checked = await queries.check(f"SELECT {written} AS x FROM {CALLS}", north, NONE)
    assert f"{sent} AS `x`" in " ".join(checked.sent.split())


@pytest.mark.parametrize("written", ["NOW(6)", "CURTIME()", "UTC_TIMESTAMP()", "RAND()", "UUID()"])
async def test_other_clocks_are_refused(queries: ViewQueries, north, written: str) -> None:
    with pytest.raises(SqlRefused):
        await queries.check(f"SELECT {written} AS x FROM {USAGE}", north, NONE)


async def test_oldest_view_decides_the_moment(lake: Lake, north) -> None:
    older = datetime(2026, 12, 29, 23, 57)
    lake.until[CALLS] = older
    try:
        queries = _queries(lake)
        both = f"SELECT a.cost FROM {USAGE} AS a JOIN {CALLS} AS b ON a.model = b.model"
        assert (await queries.check(both, north, NONE)).until == older
        assert (await queries.check(MONTH, north, NONE)).until == UNTIL
        del lake.until[CALLS]
        with pytest.raises(ViewsUnreadable) as empty:
            await _queries(lake).check(both, north, NONE)
        assert empty.value.why is Why.NO_DATA
    finally:
        lake.until[CALLS] = UNTIL


@pytest.mark.parametrize(
    "written",
    [
        "PERCENTILE_APPROX(duration_ms, 0.95) / 1000",
        "(SUM(call_count) - SUM(success_count)) / SUM(call_count) * 100",
        "COUNT(DISTINCT user_uuid)",
        "SUM(IF(biz_date < CURDATE(), cost, 0)) / 7",
        "COALESCE(SUM(call_count), 0)",
        "ROUND(SUM(cost), 2)",
        "CASE WHEN SUM(cost) > 1 THEN '多' ELSE '少' END",
        "GROUP_CONCAT(DISTINCT model ORDER BY model SEPARATOR ',')",
        "SUM(SUM(cost)) OVER (ORDER BY SUM(cost) ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)",
        "MAX(DATE_FORMAT(biz_date, '%Y-%m'))",
        "MAX(MONTHS_ADD(biz_date, 1))",
        "MIN(CAST(biz_date AS DATETIME))",
        "MAX(CONCAT_WS('-', model, dept_name))",
        "SUM(cost) IS NOT NULL AND NOT SUM(cost) BETWEEN 1 AND 2",
        "MAX(TIMESTAMPDIFF(DAY, biz_date, NOW()))",
        "MAX(dept_name LIKE '%部' AND model NOT IN ('a', 'b') OR dept_name REGEXP '^研')",
    ],
)
async def test_everyday_expressions_are_allowed(queries: ViewQueries, north, written: str) -> None:
    first = await queries.check(f"SELECT {written} AS x FROM {USAGE}", north, NONE)
    assert first.sent.count(str(NORTH)) == 1


@pytest.mark.parametrize(
    ("sql", "line", "said"),
    [
        (f"SELECT cost,\n  cots\nFROM {USAGE}", 2, "没有字段 cots"),
        (f"SELECT cost\nFROM {USAGE}\nWHERE SLEEP(3) > 1", 3, "不支持函数 SLEEP"),
        (f"SELECT cost\nFRM {USAGE}", 2, f"「{USAGE}」附近写法有误"),
        ("SELECT cost\nFROM nothing", 2, "没有数据视图 nothing"),
        (f"SELECT x.cost\nFROM {USAGE} AS d", 1, "没有字段 x.cost"),
        (f"SELECT a.cost FROM {USAGE} AS a\nJOIN {USAGE} AS a ON 1 = 1", 2, "a 用了两次"),
        (f"SELECT x.b FROM (SELECT cost AS a\nFROM {USAGE}) AS x", 1, "没有字段 x.b"),
    ],
)
async def test_says_where_it_is_wrong(
    queries: ViewQueries, north, sql: str, line: int, said: str
) -> None:
    with pytest.raises(SqlRefused) as refused:
        await queries.check(sql, north, NONE)
    assert (refused.value.line, said in refused.value.message) == (line, True)
    assert refused.value.details == {"line": line}


async def test_names_and_units_follow_the_field(queries: ViewQueries, north) -> None:
    sql = f"""WITH d AS (SELECT dept_name, cost AS money, duration_ms FROM {USAGE})
SELECT x.dept_name AS who, SUM(x.money) AS total, AVG(x.money) AS mean, MAX(x.money) AS most,
       SUM(x.money) - MIN(x.money) AS gap, SUM(x.money) / 2 AS half, COUNT(*) AS n
FROM (SELECT * FROM d) AS x GROUP BY x.dept_name"""
    known = (await queries.check(sql, north, NONE)).columns
    shown = {name: (m.title, m.unit) for name, m in known.items()}
    assert shown == {
        "who": ("部门", ""),
        "total": ("费用", "元"),
        "mean": ("平均费用", "元"),
        "most": ("最大费用", "元"),
        "gap": ("", "元"),
        "half": ("", ""),
        "n": ("", ""),
    }
    assert localize(known["mean"].title, "en-US") == "Average Cost"


async def test_knows_whether_cost_is_used(queries: ViewQueries, north) -> None:
    async def used(sql: str) -> frozenset[str]:
        return (await queries.check(sql, north, NONE)).used

    assert "cost" in await used(MONTH)
    assert "cost" in await used(f"SELECT * FROM {USAGE}")
    assert "cost" not in await used(f"SELECT SUM(call_count) AS cost FROM {USAGE} ORDER BY cost")


async def test_strings_come_out_as_written(queries: ViewQueries, lake: Lake, north) -> None:
    pick = random.Random(7)
    letters = [
        "'",
        "''",
        "\\",
        "\\'",
        '"',
        "`",
        ";",
        "--",
        "/*",
        "*/",
        "#",
        "研",
        "a",
        " ",
        "%",
        "(",
    ]
    for _ in range(300):
        said = "".join(pick.choices(letters, k=pick.randint(0, 8)))
        sql = f"SELECT {literal(said)} AS x, COUNT(*) AS n FROM {USAGE}"
        found = await queries.run(sql, north, NONE, LIMITS)
        assert found.rows == [(said, 9)], said


async def test_more_rows_than_shown(queries: ViewQueries, north) -> None:
    found = await queries.run(f"SELECT cost FROM {USAGE}", north, NONE, Limits(10, 4))
    assert (len(found.rows), found.more) == (4, True)
    found = await queries.run(f"SELECT cost FROM {USAGE}", north, NONE, Limits(10, 9))
    assert (len(found.rows), found.more) == (9, False)


class _Center:
    def __init__(self, levels: dict[str, str]) -> None:
        self.given = levels
        self.asked: list[tuple[dict[str, str], tuple[str, ...]]] = []
        self.headers: dict[str, str] = {}

    def acting(self, headers):
        self.headers = dict(headers)
        return self

    async def levels(self, code, ids, uid):
        assert code == "DataView"
        self.asked.append((self.headers, tuple(ids)))
        return {i: self.given.get(i, "NONE") for i in ids}

    async def acl(self, code, ids):
        owner = {"permission": "OWNER", "subject": {"name": "林溪"}}
        reader = {"permission": "READ", "subject": {"name": "研发部"}}
        return {i: [owner, reader] for i in ids}


async def test_writers_need_every_view(queries: ViewQueries, lake: Lake, north, operator) -> None:
    center = _Center({USAGE: "READ", TENANT_DAY: "OWNER"})
    grants = ViewGrants(center, app="monitoring")  # type: ignore[arg-type]
    permit = PersonPermit(grants)
    assert (await queries.run(MONTH, north, permit, LIMITS)).rows
    hidden = f"SELECT cost FROM {USAGE} WHERE model IN (SELECT model FROM {CALLS})"
    with pytest.raises(ViewDenied) as denied:
        await queries.run(hidden, north, permit, LIMITS)
    assert denied.value.message == "没有「模型调用明细」的数据权限"
    assert denied.value.details == {"views": [CALLS]}
    assert len(lake.sent) == 1
    assert [ids for _, ids in center.asked] == [(USAGE,), (CALLS,)]
    assert center.asked[0][0] == {
        "X-Caller-App": "monitoring",
        "X-Tenant-Id": str(NORTH),
        "X-Uid": "lin",
    }
    with pytest.raises(SqlRefused):
        await queries.run(f"SELECT cost FROM {TENANT_DAY}", north, permit, LIMITS)
    assert (await queries.run(f"SELECT cost FROM {TENANT_DAY}", operator, permit, LIMITS)).rows
    assert await grants.owners(north, [VIEWS[USAGE]]) == {USAGE: ["林溪"]}
    assert await grants.levels(Asker(NORTH, None, False), [USAGE]) == {USAGE: Level.NONE}


async def test_lists_what_a_company_may_know(queries: ViewQueries, north, operator) -> None:
    assert {v.name for v in await queries.views(north)} == {USAGE, CALLS}
    assert {v.name for v in await queries.views(operator)} == set(VIEWS)


async def test_views_that_break_the_contract_do_not_exist(north, operator) -> None:
    usage, day = VIEWS[USAGE], VIEWS[TENANT_DAY]
    bare = replace(usage, columns=tuple(c for c in usage.columns if c.name != "tenant_uuid"))
    named = replace(
        day, columns=(*day.columns, *(c for c in usage.columns if c.name == "user_name"))
    )
    queries = _queries(Lake(days=1, views={USAGE: bare, TENANT_DAY: named, CALLS: VIEWS[CALLS]}))
    assert [v.name for v in await queries.views(operator)] == [CALLS]
    with pytest.raises(SqlRefused) as refused:
        await queries.check(MONTH, north, NONE)
    assert refused.value.message == f"没有数据视图 {USAGE}"


async def test_catalog_survives_saving() -> None:
    for view in VIEWS.values():
        assert type(view).load(view.name, view.kind, view.dump()) == view


class _Slow:
    def __init__(self, lake: Lake) -> None:
        self._lake = lake
        self.go = asyncio.Event()
        self.running = 0
        self.most = 0

    async def rows(self, text: str, limits: Limits) -> Rows:
        if "tenant_uuid` =" not in text:
            return await self._lake.rows(text, limits)
        self.running += 1
        self.most = max(self.most, self.running)
        await self.go.wait()
        self.running -= 1
        return await self._lake.rows(text, limits)


async def test_one_company_cannot_take_every_place(lake: Lake, north) -> None:
    slow = _Slow(lake)
    gate = LocalGate(total=lambda: 3, each=lambda: 2, wait_s=lambda: 0.05)
    queries = ViewQueries(slow, ViewCatalog(slow), gate)
    other = Asker(UUID(int=5), None, platform=False)
    mine = [asyncio.create_task(queries.run(MONTH, north, NONE, LIMITS)) for _ in range(3)]
    theirs = asyncio.create_task(queries.run(MONTH, other, NONE, LIMITS))
    done, _ = await asyncio.wait(mine, return_when=asyncio.FIRST_COMPLETED, timeout=2)
    assert [type(t.exception()) for t in done] == [ViewsBusy]
    assert slow.running == 3
    slow.go.set()
    await asyncio.gather(theirs, *(t for t in mine if t not in done))
    assert slow.most == 3
    assert (await queries.run(MONTH, north, NONE, LIMITS)).rows


async def test_cancelled_query_gives_its_place_back(lake: Lake, north) -> None:
    slow = _Slow(lake)
    gate = LocalGate(total=lambda: 1, each=lambda: 1, wait_s=lambda: 1)
    queries = ViewQueries(slow, ViewCatalog(slow), gate)
    task = asyncio.create_task(queries.run(MONTH, north, NONE, LIMITS))
    while not slow.running:
        await asyncio.sleep(0)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    slow.go.set()
    assert (await queries.run(MONTH, north, NONE, LIMITS)).rows


async def test_every_query_is_written_down(lake: Lake, north) -> None:
    entries = []

    class Log:
        def write(self, entry) -> None:
            entries.append(entry)

    gate = LocalGate(total=lambda: 1, each=lambda: 1, wait_s=lambda: 1)
    queries = ViewQueries(lake, ViewCatalog(lake), gate, log=Log())
    found = await queries.run(MONTH, north, NONE, LIMITS)
    lake.fails = ViewsUnreadable(Why.TIMEOUT)
    with pytest.raises(ViewsUnreadable):
        await queries.run(MONTH, north, NONE, LIMITS)
    first, second = entries
    assert first.query_uuid == found.query_uuid
    assert (first.asker, first.views, first.outcome, first.rows) == (north, [USAGE], "ok", 2)
    assert second.outcome == "timeout"


def _queries(lake: Lake) -> ViewQueries:
    gate = LocalGate(total=lambda: 1, each=lambda: 1, wait_s=lambda: 1)
    return ViewQueries(lake, ViewCatalog(lake), gate)
