import { describe, expect, it } from "vitest";

import { bodyOf, draftOf, exposed, fingerprint, firstOrigin, fromTable, fromView, isPromql, metricRow, namedIn, type Places, quoted, sameWriting, startOf } from "./dataset";
import type { ColumnType, Dataset, DatasetColumn, ViewOut } from "./types";

const column = (name: string, type: ColumnType = "text", title = "", unit = ""): DatasetColumn => ({ name, type, title, unit });

const view = (name: string, columns = [column("tenant_uuid"), column("day", "date"), column("team_name"), column("spent", "number", "支出", "元")]): ViewOut => ({
  name,
  title: name,
  about: "",
  kind: "tenant",
  every: "day",
  date_column: "day",
  readable: true,
  level: "READ",
  owners: [],
  data_until: null,
  late: false,
  columns,
});

const places = (views: string[], conns: Places["conns"] = [], metrics = false): Places => ({ views: views.map((v) => view(v)), conns, metrics });
const shop: Places["conns"][number] = { conn_uuid: "c1", kind: "postgresql" };

describe("新建时先选哪种来源", () => {
  it("有能看的视图用视图，再是自己的库，最后是监控指标", () => {
    expect(firstOrigin(places(["a"], [shop], true))).toBe("view");
    expect(firstOrigin(places([], [shop], true))).toBe("own");
    expect(firstOrigin(places([], [], true))).toBe("metrics");
    expect(firstOrigin(places([]))).toBeNull();
  });

  it("指定了视图用指定的，没有就用各企业用量、模型用量，再没有用第一张", () => {
    const from = (views: string[], wanted: string | null = null) => /FROM (\w+)/.exec(startOf("view", places(views), wanted).sql)?.[1];
    expect(from(["dwd_model_call", "dws_model_usage_day", "dws_tenant_usage_day"], "dwd_model_call")).toBe("dwd_model_call");
    expect(from(["dwd_model_call", "dws_model_usage_day", "dws_tenant_usage_day"])).toBe("dws_tenant_usage_day");
    expect(from(["dwd_model_call", "dws_model_usage_day"], "gone")).toBe("dws_model_usage_day");
    expect(from(["dwd_model_call"])).toBe("dwd_model_call");
  });

  it("自己的库选第一个，监控指标给一个例子", () => {
    expect(startOf("own", places([], [shop]), null)).toMatchObject({ conn: "c1", sql: "" });
    expect(startOf("metrics", places([]), null).metrics[0]).toMatchObject({ rollup: "max", unit: "秒" });
  });
});

describe("先写好的一条查询", () => {
  it("没有专门写过的视图列出它的字段，编号不列，合计第一个数字", () => {
    const { sql, metrics } = fromView(view("dws_team_day"));
    expect(sql).toBe("SELECT day,\n       team_name,\n       spent\nFROM dws_team_day");
    expect(metrics[0]).toMatchObject({ name: "支出", expr: "SUM(spent)", unit: "元" });
  });

  it("没有数字的数行数", () => {
    expect(fromView(view("dwd_visit", [column("page")])).metrics[0]).toMatchObject({ expr: "COUNT(*)" });
  });

  it("库里的名字有大写、中文、符号时加引号", () => {
    expect(quoted("postgresql", "orders")).toBe("orders");
    expect(quoted("postgresql", 'Or"der')).toBe('"Or""der"');
    expect(quoted("starrocks", "订单 表")).toBe("`订单 表`");
    const { sql, metrics } = fromTable("postgresql", "Orders", [
      { name: "日期", label: "日期", kind: "time" },
      { name: "amount", label: "订单金额", kind: "number" },
    ]);
    expect(sql).toBe('SELECT "日期",\n       amount\nFROM "Orders"');
    expect(metrics[0]).toMatchObject({ name: "订单金额", expr: "SUM(amount)" });
  });
});

describe("保存", () => {
  const start = startOf("view", places(["dws_model_usage_day"]), null);

  it("只带这次查出来的列，没改过的名称留空，由后端用视图里的", () => {
    const draft = { ...start, name: " 部门费用 ", labels: { cost: " 费用 ", gone: "没有了" } };
    const body = bodyOf(draft, [column("dept_name"), column("cost", "number")]);
    expect(body).toMatchObject({ name: "部门费用", visibility: "private", conn_uuid: null });
    expect(body.fields).toEqual([
      { code: "dept_name", label: "" },
      { code: "cost", label: "费用" },
    ]);
    expect(body.metrics.map((m) => m.expr)).toEqual(["SUM(cost)", "SUM(call_count)"]);
  });

  it("改过内容才算有改动，行的编号不算", () => {
    const again = startOf("view", places(["dws_model_usage_day"]), null);
    expect(fingerprint(again)).toBe(fingerprint(start));
    expect(sameWriting(again, start)).toBe(true);
    expect(sameWriting({ ...again, metrics: [...again.metrics, metricRow()] }, start)).toBe(false);
    expect(fingerprint({ ...start, name: "x" })).not.toBe(fingerprint(start));
  });

  it("打开已有的，指标还是原来那个", () => {
    const saved = {
      name: "费用",
      visibility: "public",
      origin: "view",
      conn_uuid: null,
      query: "SELECT 1",
      fields: [{ code: "cost", label: "费用", kind: "number", db_type: "decimal", hidden: false }],
      metrics: [{ metric_uuid: "m1", name: "费用", expr: "SUM(cost)", unit: "元", rollup: null, data_type: "decimal", description: null, error: null }],
    } as unknown as Dataset;
    const draft = draftOf(saved);
    expect(draft.labels).toEqual({ cost: "费用" });
    expect(bodyOf(draft, []).metrics).toEqual([{ metric_uuid: "m1", name: "费用", expr: "SUM(cost)", unit: "元", rollup: null }]);
  });
});

it("公开时列出会露出来的字段，日期和企业编号不列", () => {
  const columns = [column("tenant_uuid"), column("biz_date", "date", "业务日期"), column("dept_name", "text", "部门"), column("n", "number")];
  expect(exposed(columns, { n: "人数" })).toEqual(["部门", "人数"]);
});

it("从语句里认出用到的表", () => {
  const tables = [{ name: "orders" }, { name: "order_items" }, { name: "Users" }];
  expect(namedIn('SELECT * FROM orders o JOIN "Users" u ON o.uid=u.id', tables).map((x) => x.name)).toEqual(["orders", "Users"]);
});

it("自己的 Prometheus 也写 PromQL", () => {
  expect([isPromql("metrics", undefined), isPromql("own", "prometheus"), isPromql("own", "doris"), isPromql("view", undefined)]).toEqual([true, true, false, false]);
});
