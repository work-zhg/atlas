"""列表、详情不逐行查库、不逐个问别的服务：行数变多，查询次数和外部调用次数都不变。"""

from __future__ import annotations

from collections import Counter
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from typing import Any

from atlas_teamflow.db.session import get_engine
from kit import Client, World, ok, setup_project, structure
from sqlalchemy import event


@contextmanager
def statements() -> Iterator[list[str]]:
    """记下执行了哪些 SQL。"""
    seen: list[str] = []

    def on_execute(_c: Any, _cur: Any, sql: str, *_: Any) -> None:
        seen.append(sql)

    engine = get_engine().sync_engine
    event.listen(engine, "before_cursor_execute", on_execute)
    try:
        yield seen
    finally:
        event.remove(engine, "before_cursor_execute", on_execute)


async def cost(w: World, call: Callable[[], Awaitable[Any]]) -> tuple[int, dict[str, int]]:
    """这次请求 →（SQL 条数，问用户中心、Agent 平台各几次）。"""
    await w.settle()  # 后台投递也会查库、调 Agent 平台：先等它做完
    w.uc.calls.clear()
    w.atlas.calls.clear()
    with statements() as seen:
        await call()
    return len(seen), dict(Counter(name for name, _ in [*w.uc.calls, *w.atlas.calls]))


async def _start(c: Client, env: dict[str, Any], title: str) -> str:
    body = {"template_id": env["template"]["id"], "title": title}
    return ok(await c.post(f"/api/v1/projects/{env['project']['id']}/processes", body), 201)["id"]


async def _submit_first(c: Client, pid: str) -> None:
    """开始第一步、交准出评审（周工自己执行、自己评审）。"""
    ok(await c.post(f"/api/v1/processes/{pid}/nodes/clarify/begin"))
    ok(await c.put(f"/api/v1/processes/{pid}/space?path=需求澄清/记录.md", content=b"x"), 201)
    body = {"paths": ["需求澄清/记录.md"]}
    ok(await c.post(f"/api/v1/processes/{pid}/nodes/clarify/submissions", body), 201)


async def _more_template(w: World, env: dict[str, Any], name: str) -> dict[str, Any]:
    """再编排、发布一个模板，绑到项目上，给产品角色配上人和数字员工。"""
    li, team, project = w.as_("li"), env["team"]["id"], env["project"]["id"]
    t = ok(await li.post(f"/api/v1/teams/{team}/templates", {"name": name}), 201)
    body = {"structure": structure(), "rev": t["draft"]["rev"]}
    ok(await li.put(f"/api/v1/templates/{t['id']}/draft", body))
    ok(await li.post(f"/api/v1/templates/{t['id']}/publish", {}), 201)
    ok(await li.post(f"/api/v1/projects/{project}/templates", {"template_id": t["id"]}), 201)
    body = {"members": [str(w.ids["zhou"])], "agent": env["agents"]["pm"]["id"]}
    ok(await li.put(f"/api/v1/projects/{project}/templates/{t['id']}/roles/pm", body))
    return t


async def test_process_list_cost_does_not_grow() -> None:
    w = World()
    env = await setup_project(w)
    zhou = w.as_("zhou")
    url = f"/api/v1/projects/{env['project']['id']}/processes?status=running"
    await _submit_first(zhou, await _start(zhou, env, "第 1 条"))
    one = await cost(w, lambda: zhou.get(url))
    # 模板再发一版：后面的流程锁在新版本上，列表里有两个版本的角色要解析
    li, tpl = w.as_("li"), env["template"]["id"]
    ok(await li.post(f"/api/v1/templates/{tpl}/publish", {"note": "第二版"}), 201)
    for i in range(2, 6):
        await _submit_first(zhou, await _start(zhou, env, f"第 {i} 条"))
    five = await cost(w, lambda: zhou.get(url))
    assert five == one
    # 团队里读写以上的成员只问一次
    assert five[1]["holders"] == 1
    assert len(ok(await zhou.get(url))["data"]) == 5


async def test_process_detail_cost_is_fixed() -> None:
    """流程详情：4 个节点的会话、评审、提交各一次查完。"""
    w = World()
    env = await setup_project(w)
    zhou = w.as_("zhou")
    pid = await _start(zhou, env, "支付回调幂等")
    fresh = await cost(w, lambda: zhou.get(f"/api/v1/processes/{pid}"))
    await _submit_first(zhou, pid)
    busy = await cost(w, lambda: zhou.get(f"/api/v1/processes/{pid}"))
    assert busy == fresh
    with statements() as seen:
        detail = ok(await zhou.get(f"/api/v1/processes/{pid}"))
    for table in ("tf_node_session", "tf_review_round", "tf_submission"):
        assert sum(f"FROM {table}" in s for s in seen) == 1, table
    clarify = detail["nodes"][0]
    assert clarify["open_review"]["i_can_vote"] is True
    assert clarify["latest_submission"]["paths"] == ["需求澄清/记录.md"]
    assert clarify["session"]["state"] == "frozen"


async def test_project_and_template_lists_cost_do_not_grow() -> None:
    w = World()
    env = await setup_project(w)
    li, zhou = w.as_("li"), w.as_("zhou")
    team, project = env["team"]["id"], env["project"]["id"]
    urls = [
        f"/api/v1/projects/{project}",
        f"/api/v1/projects/{project}/launchable",
        f"/api/v1/teams/{team}/projects",
        f"/api/v1/teams/{team}/templates",
        f"/api/v1/teams/{team}/agents",
    ]
    await _submit_first(zhou, await _start(zhou, env, "第 1 条"))
    before = {u: await cost(w, lambda u=u: zhou.get(u)) for u in urls}
    for i in range(3):
        await _more_template(w, env, f"模板 {i}")
        ok(await li.post(f"/api/v1/teams/{team}/projects", {"name": f"项目 {i}"}), 201)
        await _submit_first(zhou, await _start(zhou, env, f"又一条 {i}"))
    # 没发布过的模板：概要按草稿（多查一次草稿，和有几个没关系）
    after = {u: await cost(w, lambda u=u: zhou.get(u)) for u in urls}
    assert after == before

    [first, *rest] = ok(await zhou.get(f"/api/v1/teams/{team}/projects"))
    assert (first["running"], first["todos"]) == (4, 4)
    assert all((x["running"], x["todos"]) == (0, 0) for x in rest)
    detail = ok(await li.get(f"/api/v1/projects/{project}"))
    assert [b["ready"] for b in detail["bindings"]] == [True, False, False, False]
    # 绑定里直接带最新发布版的结构，页面不用逐个模板去取
    assert detail["bindings"][1]["structure"]["nodes"]["clarify"]["name"] == "需求澄清"
    assert detail["bindings"][0]["running"] == 4


async def test_process_list_pages_and_filters() -> None:
    w = World()
    env = await setup_project(w)
    zhou, chen = w.as_("zhou"), w.as_("chen")
    url = f"/api/v1/projects/{env['project']['id']}/processes"
    pids = [await _start(zhou, env, f"需求 {i}") for i in range(5)]
    await _submit_first(zhou, pids[1])

    async def ids(c: Client, **params: Any) -> tuple[list[str], int]:
        got = ok(await c.get(url, params=params))
        return [x["id"] for x in got["data"]], got["total"]

    # 等我评审的排最前，其余新的在前；翻页接得上
    order = [pids[1], pids[4], pids[3], pids[2], pids[0]]
    assert await ids(zhou) == (order, 5)
    assert await ids(zhou, limit=2) == (order[:2], 5)
    assert await ids(zhou, limit=2, offset=4) == (order[4:], 5)
    row = ok(await zhou.get(url, params={"limit": 1}))["data"][0]
    assert row["todos"] == [{"node_id": "clarify", "kind": "exit"}]
    # 不等陈运评审：按编号排
    assert (await ids(chen))[0] == [pids[4], pids[3], pids[2], pids[1], pids[0]]
    # 按标题找：% 当普通字符
    assert await ids(zhou, q="需求 3") == ([pids[3]], 1)
    assert await ids(zhou, q="%") == ([], 0)
    assert (await zhou.get(url, params={"limit": 500})).status_code == 422

    # 与我有关：陈运担任「测试」角色，都算；换成别人担任后只剩他发起的
    assert (await ids(chen, mine=True))[1] == 5
    mine = await _start(chen, env, "陈运发起的")
    role = f"/api/v1/projects/{env['project']['id']}/templates/{env['template']['id']}/roles/qa"
    body = {"members": [str(w.ids["zhou"])], "agent": env["agents"]["qa"]["id"]}
    ok(await w.as_("li").put(role, body))
    assert await ids(chen, mine=True) == ([mine], 1)
    assert await ids(chen, template_id=env["agents"]["qa"]["id"]) == ([], 0)


async def test_team_list_pages_with_levels() -> None:
    w = World()
    li, zhou = w.as_("li"), w.as_("zhou")
    for i in range(5):
        members = [{"id": str(w.ids["zhou"]), "level": "READ" if i % 2 else "WRITE"}]
        ok(await li.post("/api/v1/teams", {"name": f"研发{i}部", "members": members}), 201)
    got = ok(await zhou.get("/api/v1/teams", params={"limit": 3}))
    assert got["total"] == 5
    assert [t["my_level"] for t in got["data"]] == ["WRITE", "READ", "WRITE"]
    got = ok(await zhou.get("/api/v1/teams", params={"q": "3部"}))
    assert [t["name"] for t in got["data"]] == ["研发3部"]
    # 级别一次取回来，不逐个团队去问
    _, asked = await cost(w, lambda: zhou.get("/api/v1/teams"))
    assert asked["accessible"] == 1 and "data_level" not in asked

    # 对全部团队有只读：都看得到，自己有单条授权的按高的算
    w.uc.grant_type("Team", w.ids["chen"], "READ")
    body = {"subjects": [{"id": str(w.ids["chen"])}], "level": "WRITE"}
    ok(await li.post(f"/api/v1/teams/{got['data'][0]['id']}/members", body), 201)
    got = ok(await w.as_("chen").get("/api/v1/teams"))
    assert [t["my_level"] for t in got["data"]] == ["READ", "READ", "READ", "WRITE", "READ"]


async def test_agent_cards_and_sync_ask_atlas_once() -> None:
    w = World()
    env = await setup_project(w)
    li, team = w.as_("li"), env["team"]["id"]
    dev = env["agents"]["dev"]
    w.atlas.agents[dev["atlas_agent_id"]].update(skills=["代码评审"], mcp_servers=[])
    cards = ok(await li.get(f"/api/v1/teams/{team}/agents/cards"))
    assert set(cards) == {a["id"] for a in env["agents"].values()}
    assert cards[dev["id"]]["skills"] == ["代码评审"]
    assert cards[dev["id"]]["has_form_tools"] is False
    # 何总在 Agent 平台里看不到这些数字员工：没有卡片，不报错
    assert ok(await w.as_("he").get(f"/api/v1/teams/{team}/agents/cards")) == {}

    w.atlas.agents[dev["atlas_agent_id"]]["status"] = "archived"
    _, asked = await cost(w, lambda: li.post(f"/api/v1/teams/{team}/agents/sync"))
    assert asked["agents_by_id"] == 1
    rows = ok(await li.get(f"/api/v1/teams/{team}/agents"))
    assert {a["id"] for a in rows if not a["available"]} == {dev["id"]}


async def test_start_grants_use_once_per_connector() -> None:
    """发起时授使用权：同一个接入人接的几个数字员工一次授完。"""
    w = World()
    env = await setup_project(w)
    w.atlas.calls.clear()
    await _start(w.as_("zhou"), env, "支付回调幂等")
    shared = [args for name, args in w.atlas.calls if name == "share_use"]
    assert len(shared) == 1
    agents, people = shared[0]
    assert set(agents) == {a["atlas_agent_id"] for a in env["agents"].values()}
    assert set(people) == {str(w.ids[x]) for x in ("li", "zhou", "chen")}


async def test_names_are_asked_in_one_call() -> None:
    w = World()
    ids = [str(w.ids[x]) for x in ("li", "zhou", "chen")]
    url = "/api/v1/people/names"
    got = ok(await w.as_("he").get(url, params={"ids": ",".join([*ids, str(w.tenant)])}))
    # 查不到的不在里面
    assert {u["name"] for u in got.values()} == {"李工", "周工", "陈运"}
    assert [n for n, _ in w.uc.calls].count("users") == 1


async def test_notifier_handles_a_batch_at_once() -> None:
    """一批事件：流程、节点名各查一次，通知一条语句写完；同一条流程只留最新的。"""
    w = World()
    env = await setup_project(w)
    zhou = w.as_("zhou")
    for i in range(4):
        pid = await _start(zhou, env, f"需求 {i}")
        await _submit_first(zhou, pid)
        body = {"decision": "reject", "comment": "补上验收标准"}
        ok(await zhou.post(f"/api/v1/processes/{pid}/nodes/clarify/votes", body))
    await w.settle()
    with statements() as seen:
        assert await w.app.state.notifier.run() > 8
    assert sum("INSERT INTO tf_notification " in s for s in seen) == 1
    assert sum("FROM tf_process " in s for s in seen) == 1
    items = ok(await zhou.get("/api/v1/notifications"))["items"]
    assert len(items) == 4 and all("第 2 轮" in x["text"] for x in items)
