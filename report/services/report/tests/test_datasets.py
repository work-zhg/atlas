"""数据集：按注释预填、默认私有并登记用户中心、指标表达式、公开 / 私有切换、表结构变了怎么办。"""

from __future__ import annotations

from conftest import Env, dw_execute, reset_dw


async def test_create_prefills_from_comments_and_registers_private(env: Env) -> None:
    conn = await env.add_dw()
    ds = await env.add_dataset(conn["conn_uuid"], name="销售月汇总")
    fields = {f["code"]: f for f in ds["fields"]}
    assert fields["amount"]["label"] == "销售额"
    assert fields["amount"]["kind"] == "number"
    assert fields["region"]["kind"] == "dimension"
    assert ds["time_field"] == "stat_month"
    assert ds["time_grain"] == "month"
    names = {m["name"]: m for m in ds["metrics"]}
    assert names["销售额"]["display"] == "SUM([销售额])"
    assert names["订单数"]["data_type"] == "integer"
    assert names["销售额"]["data_type"] == "decimal"
    # 默认私有：登记成「报表数据集」的数据对象，所有者是建的人
    assert ds["visibility"] == "private"
    assert env.uc.objects[ds["dataset_uuid"]][:2] == ("销售月汇总", env.lina.uid)
    # 建的人马上能看
    assert ds["readable"] is True


async def test_public_not_registered_and_switching(env: Env) -> None:
    conn = await env.add_dw()
    ds = await env.add_dataset(conn["conn_uuid"], name="公开的", visibility="public")
    assert ds["dataset_uuid"] not in env.uc.objects
    url = f"/v1/datasets/{ds['dataset_uuid']}/visibility"
    r = await env.http.put(
        url, json={"visibility": "private", "version": ds["version"]}, headers=env.as_(env.zhang)
    )
    assert r.status_code == 200, r.text
    assert env.uc.objects[ds["dataset_uuid"]][1] == env.zhang.uid
    # 改回公开：注销，授权随之删掉
    env.uc.grant(env.wang, ds["dataset_uuid"])
    r = await env.http.put(
        url,
        json={"visibility": "public", "version": r.json()["version"]},
        headers=env.as_(env.zhang),
    )
    assert r.status_code == 200
    assert ds["dataset_uuid"] not in env.uc.objects
    assert ds["dataset_uuid"] not in env.wang.datasets


async def test_metric_expression_rules(env: Env) -> None:
    conn = await env.add_dw()
    ds = await env.add_dataset(conn["conn_uuid"])
    url = f"/v1/datasets/{ds['dataset_uuid']}/metrics"

    async def put(expr: str, name: str = "毛利率", **kw: object) -> object:
        latest = (
            await env.http.get(f"/v1/datasets/{ds['dataset_uuid']}", headers=env.as_(env.lina))
        ).json()
        return await env.http.post(
            url,
            json={
                "name": name,
                "data_type": "percent",
                "expr": expr,
                "version": latest["version"],
                **kw,
            },
            headers=env.as_(env.lina),
        )

    r = await put("SUM([大区])")
    assert r.status_code == 422
    assert "[大区] 不是数值，不能求和" in r.json()["message"]
    r = await put("[毛利] / [销售额]")
    assert "要放进函数里" in r.json()["message"]
    r = await put("SUM(AVG([毛利]))")
    assert "函数里不能再套函数" in r.json()["message"]
    r = await put("SUM([毛利]) / SUM([销售额])")
    assert r.status_code == 201, r.text
    m = next(x for x in r.json()["metrics"] if x["name"] == "毛利率")
    # 库里存编码，给人看显示名
    assert m["expr"] == "SUM(gross_profit) / SUM(amount)"
    assert m["display"] == "SUM([毛利]) / SUM([销售额])"
    r = await put("COUNT(DISTINCT [大区])", name="有销售的大区数")
    assert r.status_code == 201
    # 名字重复
    r = await put("SUM([成本])", name="毛利率")
    assert r.status_code == 409


async def test_non_manager_cannot_edit_but_can_read_definitions(env: Env) -> None:
    conn = await env.add_dw()
    ds = await env.add_dataset(conn["conn_uuid"])
    r = await env.http.get(f"/v1/datasets/{ds['dataset_uuid']}", headers=env.as_(env.wang))
    assert r.status_code == 200
    # 看得到定义，看不了数据
    assert r.json()["readable"] is False
    r = await env.http.post(
        f"/v1/datasets/{ds['dataset_uuid']}/metrics",
        json={"name": "x", "data_type": "decimal", "expr": "SUM([成本])", "version": 1},
        headers=env.as_(env.wang),
    )
    assert r.status_code == 403


async def test_field_kind_change_cannot_break_metrics(env: Env) -> None:
    conn = await env.add_dw()
    ds = await env.add_dataset(conn["conn_uuid"])
    fields = [
        {"code": f["code"], "label": f["label"], "kind": f["kind"], "hidden": f["hidden"]}
        for f in ds["fields"]
    ]
    for f in fields:
        if f["code"] == "amount":
            f["kind"] = "dimension"
    r = await env.http.put(
        f"/v1/datasets/{ds['dataset_uuid']}",
        json={
            "name": ds["name"],
            "time_field": "stat_month",
            "time_grain": "month",
            "fields": fields,
            "version": ds["version"],
        },
        headers=env.as_(env.lina),
    )
    assert r.status_code == 422
    assert r.json()["code"] == "METRICS_BROKEN"


async def test_schema_drift_marked_then_field_removed(env: Env) -> None:
    conn = await env.add_dw()
    ds = await env.add_dataset(conn["conn_uuid"])
    try:
        await dw_execute("ALTER TABLE publish.dws_sales_m DROP COLUMN discount_amt")
        await dw_execute("ALTER TABLE publish.dws_sales_m ADD COLUMN coupon_amt numeric(14,2)")
        await dw_execute("COMMENT ON COLUMN publish.dws_sales_m.coupon_amt IS '优惠券金额（元）'")
        r = await env.http.post(
            f"/v1/datasets/{ds['dataset_uuid']}/check", headers=env.as_(env.lina)
        )
        detail = r.json()
        assert detail["schema"]["missing"] == ["discount_amt"]
        assert detail["schema"]["added"] == ["coupon_amt"]
        assert detail["drifted"] is True
        # 影响面：连带删的指标
        r = await env.http.get(
            f"/v1/datasets/{ds['dataset_uuid']}/fields/discount_amt/impact",
            headers=env.as_(env.lina),
        )
        assert [m["name"] for m in r.json()["metrics"]] == ["折扣金额"]
        r = await env.http.delete(
            f"/v1/datasets/{ds['dataset_uuid']}/fields/discount_amt",
            params={"version": detail["version"]},
            headers=env.as_(env.lina),
        )
        assert r.status_code == 200, r.text
        after = r.json()
        assert "discount_amt" not in {f["code"] for f in after["fields"]}
        assert "折扣金额" not in {m["name"] for m in after["metrics"]}
        assert after["schema"]["missing"] == []
        # 新列加入
        r = await env.http.post(
            f"/v1/datasets/{ds['dataset_uuid']}/columns/coupon_amt/accept",
            json={"version": after["version"]},
            headers=env.as_(env.lina),
        )
        assert r.status_code == 200, r.text
        f = next(x for x in r.json()["fields"] if x["code"] == "coupon_amt")
        assert f["label"] == "优惠券金额"
        assert r.json()["schema"]["added"] == []
    finally:
        await reset_dw()


async def test_dataset_in_use_cannot_be_deleted(env: Env) -> None:
    conn = await env.add_dw()
    ds = await env.add_dataset(conn["conn_uuid"])
    d = (
        await env.http.post("/v1/dashboards", json={"name": "看板"}, headers=env.as_(env.lina))
    ).json()
    chart = {
        "title": "销售额",
        "query": {"dataset": ds["dataset_uuid"], "metrics": [env.metric(ds, "销售额")]},
        "view": {"type": "Kpi"},
        "version": d["version"],
    }
    r = await env.http.post(
        f"/v1/dashboards/{d['dashboard_uuid']}/charts", json=chart, headers=env.as_(env.lina)
    )
    assert r.status_code == 201, r.text
    r = await env.http.delete(f"/v1/datasets/{ds['dataset_uuid']}", headers=env.as_(env.lina))
    assert r.status_code == 409
    assert r.json()["code"] == "DATASET_IN_USE"


async def test_schema_check_job_claims_across_tenants(env: Env) -> None:
    """定时核对：系统作用域里抢活，逐个进入所属企业核对；核对时间先推后，不会重复抢。"""
    from datetime import UTC, datetime

    from atlas_jobs import JobContext, NoParams

    conn = await env.add_dw()
    ds = await env.add_dataset(conn["conn_uuid"])
    job = env.rp.schema_job()
    try:
        await dw_execute("ALTER TABLE publish.dws_sales_m DROP COLUMN discount_amt")
        await job.execute(JobContext("report.schema_check", datetime.now(UTC)), NoParams())
        detail = (
            await env.http.get(f"/v1/datasets/{ds['dataset_uuid']}", headers=env.as_(env.lina))
        ).json()
        assert detail["schema"]["missing"] == ["discount_amt"]
        assert detail["schema"]["checked_at"] is not None
        # 刚核对过：下一轮不会再抢到它（库改回来了，标记也不会被清掉，直到下一次到期）
        await reset_dw()
        await job.execute(JobContext("report.schema_check", datetime.now(UTC)), NoParams())
        detail = (
            await env.http.get(f"/v1/datasets/{ds['dataset_uuid']}", headers=env.as_(env.lina))
        ).json()
        assert detail["schema"]["missing"] == ["discount_amt"]
    finally:
        await reset_dw()


async def test_list_pages_filters_and_summary(env: Env) -> None:
    conn = await env.add_dw()
    pub = await env.add_dataset(conn["conn_uuid"], name="A 公开", visibility="public")
    shared = await env.add_dataset(conn["conn_uuid"], name="B 授权给王磊")
    await env.add_dataset(conn["conn_uuid"], name="C 没授权")
    env.uc.grant(env.wang, shared["dataset_uuid"])

    async def ls(**params: object) -> tuple[list[str], int]:
        r = await env.http.get("/v1/datasets", params=params, headers=env.as_(env.wang))
        assert r.status_code == 200, r.text
        return [x["name"] for x in r.json()["items"]], r.json()["total"]

    assert await ls() == (["A 公开", "B 授权给王磊", "C 没授权"], 3)
    assert await ls(size=2, page=2) == (["C 没授权"], 3)
    # 在库里按授权筛：总数也只算能看的
    assert await ls(readable="yes", size=1) == (["A 公开"], 2)
    assert await ls(visibility="private") == (["B 授权给王磊", "C 没授权"], 2)
    assert await ls(q="授权给") == (["B 授权给王磊"], 1)
    assert await ls(q="_") != ([], 0)  # 表名里有下划线
    assert await ls(q="%") == ([], 0)
    assert (await ls(sort="updated"))[0][0] == "C 没授权"
    assert pub["conn_name"] == conn["name"]

    s = (await env.http.get("/v1/datasets/summary", headers=env.as_(env.wang))).json()
    assert s["total"] == 3
    assert s["connections"] == [
        {"conn_uuid": conn["conn_uuid"], "name": conn["name"], "datasets": 3}
    ]
