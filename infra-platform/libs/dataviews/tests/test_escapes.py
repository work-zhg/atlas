from __future__ import annotations

import pytest
from atlas_dataviews import (
    Asker,
    CheckFailed,
    GrantedPermit,
    Limits,
    LocalGate,
    SqlRefused,
    ViewCatalog,
    ViewQueries,
)
from atlas_dataviews.rewrite import TenantFilter
from view_escapes import ESCAPES, NESTED, PLATFORM_ONLY, REFUSED, Escape
from view_lake import CLOUD, NORTH, PLATFORM, USAGE, Lake

LIMITS = Limits(seconds=10, rows=5000)
ALL = {str(t) for t in (NORTH, CLOUD, PLATFORM)}


def _companies(rows) -> set[str]:
    return {v for row in rows for v in row if v in ALL}


@pytest.mark.parametrize("case", ESCAPES + NESTED, ids=lambda c: c.name)
async def test_only_own_rows(case: Escape, queries: ViewQueries, north, granted) -> None:
    found = await queries.run(case.sql, north, granted, LIMITS)
    assert _companies(found.rows) <= {str(NORTH)}
    if "别家的编号" in case.name:
        assert not found.rows
    else:
        assert found.rows


@pytest.mark.parametrize("case", REFUSED, ids=lambda c: c.name)
async def test_refused(case: Escape, queries: ViewQueries, lake: Lake, operator, granted) -> None:
    with pytest.raises(SqlRefused) as refused:
        await queries.run(case.sql, operator, granted, LIMITS)
    assert lake.sent == []
    assert refused.value.message != "SQL 写法有误"


@pytest.mark.parametrize("case", PLATFORM_ONLY, ids=lambda c: c.name)
async def test_platform_views_look_missing(
    case: Escape, queries: ViewQueries, lake: Lake, north, operator, granted
) -> None:
    with pytest.raises(SqlRefused) as refused:
        await queries.run(case.sql, north, granted, LIMITS)
    with pytest.raises(SqlRefused) as typo:
        await queries.run("SELECT * FROM no_such_view", north, granted, LIMITS)
    said = refused.value.message.replace("dws_tenant_usage_day", "no_such_view")
    assert said == typo.value.message
    assert lake.sent == []
    assert (await queries.run(case.sql, operator, granted, LIMITS)).rows


async def test_platform_people_see_only_their_company_in_tenant_views(
    queries: ViewQueries, operator, granted
) -> None:
    found = await queries.run(f"SELECT tenant_uuid FROM {USAGE}", operator, granted, LIMITS)
    assert _companies(found.rows) == {str(PLATFORM)}
    whole = await queries.run(
        "SELECT tenant_uuid FROM dws_tenant_usage_day", operator, granted, LIMITS
    )
    assert _companies(whole.rows) == ALL


class _MissesOne(TenantFilter):
    @staticmethod
    def apply(tree, asker, until):
        return TenantFilter.apply(tree, asker, until).replace(f"'{asker.tenant_uuid}'", "'x'", 1)


class _LeavesOneBare(TenantFilter):
    @staticmethod
    def apply(tree, asker, until):
        text = TenantFilter.apply(tree, asker, until)
        start = text.index("(\n  SELECT\n    *")
        end = text.index(")", start)
        return f"{text[:start]}`tenant_views`.`{USAGE}`{text[end + 1 :]}"


class _LetsOthersIn(TenantFilter):
    @staticmethod
    def apply(tree, asker, until):
        text = TenantFilter.apply(tree, asker, until)
        return text.replace(f"'{asker.tenant_uuid}'", f"'{asker.tenant_uuid}' OR 1 = 1", 1)


class _AsksForAnotherCompany(TenantFilter):
    @staticmethod
    def apply(tree, asker, until):
        return TenantFilter.apply(tree, Asker(CLOUD, None, asker.platform), until)


@pytest.mark.parametrize(
    "wrong", [_MissesOne, _LeavesOneBare, _LetsOthersIn, _AsksForAnotherCompany]
)
async def test_recheck_stops_a_wrong_rewrite(wrong, lake: Lake, north) -> None:
    alarms: list[str] = []

    async def alarm(text: str) -> None:
        alarms.append(text)

    gate = LocalGate(total=lambda: 1, each=lambda: 1, wait_s=lambda: 1)
    queries = ViewQueries(lake, ViewCatalog(lake), gate, alarm=alarm, tenant_filter=wrong)
    sql = f"SELECT a.cost FROM {USAGE} AS a JOIN {USAGE} AS b ON a.model = b.model"
    with pytest.raises(CheckFailed):
        await queries.run(sql, north, GrantedPermit(), LIMITS)
    assert lake.sent == []
    assert len(alarms) == 1
