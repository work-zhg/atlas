from __future__ import annotations

import random
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any
from urllib.parse import quote

import pytest
from atlas_itest.cluster import Cluster
from atlas_itest.company import root_dept
from atlas_itest.desk import BASIC, Desk
from atlas_itest.load import Server, Stats, lane, press

UC = "/uc/api/v1"
LEVELS = (4, 12, 36, 80, 168)
PEOPLE, MOVED, ROLES, GRANTS = 5000, 1000, 50, 2000
TIMES, WATCHERS, LAST_S = 20, 20, 300
ALONE_S, TOGETHER_S, MOVE_S, WORST_S = 0.5, 1.5, 5, 5


@pytest.mark.case("ORG-L01")
def test_org_l01(
    desk: Desk, cluster: Cluster, server: Server, stats: Stats, kept: Callable[[Any], None]
) -> None:
    dice = random.Random(7)
    company = desk.open("五千人", *BASIC)
    api = desk.boss(company)
    root, began = root_dept(api)["id"], time.time()
    parents: dict[str, str] = {}
    levels = [[root]]
    with ThreadPoolExecutor(4) as pool:

        def dept(given: tuple[int, int]) -> str:
            level, number = given
            above = levels[level][number % len(levels[level])]
            body = {"parent_id": above, "name": f"第{level + 1}级{number:03d}"}
            made = api.post(f"{UC}/depts", body)["id"]
            parents[made] = above
            return made

        for level, count in enumerate(LEVELS):
            levels.append(list(pool.map(dept, [(level, n) for n in range(count)])))

    def inside(one: str, top: str) -> bool:
        while one != top and one in parents:
            one = parents[one]
        return one == top

    big, target = levels[2][0], levels[1][1]
    within = [d for d in parents if inside(d, big)]
    outside = [d for d in parents if not inside(d, big)]

    def person(number: int) -> list[dict[str, Any]]:
        where = dice.choice(within if number < MOVED else outside)
        account = f"p{number:04d}"
        body = {"name": f"员工{number:04d}", "account": account, "dept_id": where}
        body["email"] = f"{account}@example.com"
        return [{"name": "建人", "method": "POST", "path": f"{UC}/users", "body": body}]

    everyone = [person(n) for n in range(PEOPLE)]
    for part in range(0, PEOPLE, 1000):
        api.get(f"{UC}/auth/me")
        some = everyone[part : part + 1000]
        press(cluster, stats, lane("准备", [api], some, workers=2, count=len(some)))
    found = desk.rows(
        "atlas_usercenter",
        "SELECT uuid::text AS id FROM uc_user WHERE tenant_uuid = %(t)s",
        t=company.id,
    )
    people = [f["id"] for f in found]
    app = next(a["id"] for a in api.get(f"{UC}/apps") if a["code"] == "atlas")
    source = next(r for r in api.get(f"{UC}/apps/{app}/roles") if r["code"] == "ATLAS_MEMBER")
    depts, each = list(parents), GRANTS // ROLES // 2

    def role(number: int) -> str:
        body = {"name": f"角色{number:02d}", "code": f"R_{number:02d}", "copy_from": source["id"]}
        made = api.post(f"{UC}/apps/{app}/roles", body)["id"]
        for kind, subjects, below in (("user", people, False), ("dept", depts, True)):
            given = [{"type": kind, "id": s} for s in random.sample(subjects, each)]
            grant = {"kind": "role", "target_ids": [made], "subjects": given, "include_sub": below}
            api.post(f"{UC}/grants", grant)
        return made

    roles = [role(n) for n in range(ROLES)]
    built = round(time.time() - began)
    (size,) = desk.rows(
        "atlas_usercenter",
        "SELECT (SELECT count(*) FROM uc_user WHERE tenant_uuid = %(t)s) AS people,"
        " (SELECT count(*) FROM uc_dept WHERE tenant_uuid = %(t)s) AS depts,"
        " (SELECT count(*) FROM uc_grant WHERE tenant_uuid = %(t)s) AS grants",
        t=company.id,
    )
    print(f"{built} 秒建好", size)

    def look(luck: random.Random) -> list[dict[str, Any]]:
        pages = {
            "组织树": f"{UC}/depts/tree",
            "部门的人": f"{UC}/depts/{luck.choice(depts)}/members?size=20",
            "人员列表": f"{UC}/users?size=20&page={luck.randint(1, 200)}",
            "搜人": f"{UC}/users?size=20&q={quote(f'员工{luck.randint(0, 499):03d}')}",
            "角色列表": f"{UC}/roles",
            "角色的拥有者": f"{UC}/roles/{luck.choice(roles)}/holders?size=20",
            "授权列表": f"{UC}/grants?kind=role&page={luck.randint(1, 40)}",
        }
        return [{"name": name, "path": path} for name, path in pages.items()]

    rounds = [look(random.Random(n)) for n in range(400)]
    press(cluster, stats, lane("1 个人", [api], rounds, count=TIMES))
    api.get(f"{UC}/auth/me")
    start, pressed = time.time(), {}
    given = lane("20 个人", [api], rounds, workers=WATCHERS, seconds=LAST_S, pause=[1, 3])
    crowd = threading.Thread(target=lambda: pressed.update(press(cluster, stats, given)))
    crowd.start()
    time.sleep(LAST_S / 2)
    with stats.timed("移动部门"):
        moved = api.post(f"{UC}/depts/{big}/move", {"parent_id": target})
    crowd.join()
    paths = desk.rows(
        "atlas_usercenter",
        "SELECT count(*) AS n, count(*) FILTER (WHERE d.path LIKE t.path || '%%') AS under"
        " FROM uc_dept d, uc_dept t WHERE t.uuid = %(t)s AND d.uuid = ANY(%(w)s::uuid[])",
        t=target,
        w=within,
    )[0]
    kept(
        {
            "数据": size,
            "建数据的秒数": built,
            "用时": stats.lines(),
            "移动": moved,
            "移动以后": paths,
            "用户中心": server.peak("atlas-usercenter", start),
            "数据库": server.peak("postgres-0", start),
            **server.summary(start),
            **pressed,
        }
    )
    api.close()
    assert size["people"] >= PEOPLE and size["depts"] >= 300 and size["grants"] >= GRANTS
    assert paths["n"] == paths["under"] == len(within)
    assert stats.failed() == {}
    over = {}
    for row in stats.lines():
        name = row["做什么"]
        if name.startswith("准备"):
            continue
        limit = {"1 个": ALONE_S, "20 ": TOGETHER_S, "移动部": MOVE_S}[name[:3]]
        if row["95%"] > limit or row["最慢"] > WORST_S:
            over[name] = (row["95%"], row["最慢"], limit)
    assert over == {}
