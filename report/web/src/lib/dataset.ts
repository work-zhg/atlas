import type { ColumnType, ConnectionOut, Dataset, DatasetColumn, DatasetIn, DbKind, MetricIn, Origin, Rollup, TableColumn, ViewOut, Visibility } from "./types";

import { t } from "../i18n";

import starts from "./starts.json";

export interface MetricRow {
  key: string;
  metric_uuid: string | null;
  name: string;
  expr: string;
  unit: string;
  rollup: Rollup | null;
}

export interface Draft {
  name: string;
  visibility: Visibility;
  origin: Origin;
  conn: string | null;
  sql: string;
  labels: Record<string, string>;
  metrics: MetricRow[];
}

type Written = Pick<Draft, "sql" | "metrics">;
type Named = keyof (typeof starts)["dws_tenant_usage_day"]["metrics"];

const GIVEN: Record<Named, [name: string, unit: string]> = {
  cost: [t("start.cost"), t("unit.yuan")],
  calls: [t("start.calls"), t("unit.times")],
};
const PREFERRED = ["dws_tenant_usage_day", "dws_model_usage_day"];
const TENANT_COLUMN = "tenant_uuid";
const ID = /_uuid$/;
const PLAIN = /^[a-z_][a-z0-9_]*$/;
const SLOWEST = 'histogram_quantile(0.95,\n  sum by (service, le) (rate(http_request_duration_seconds_bucket{job="services"}[10m])))';

let made = 0;

export const metricRow = (given: Partial<MetricRow> = {}): MetricRow => ({
  key: given.metric_uuid ?? `new-${++made}`,
  metric_uuid: null,
  name: "",
  expr: "",
  unit: "",
  rollup: null,
  ...given,
});

export const isPromql = (origin: Origin, kind: DbKind | undefined) => origin === "metrics" || (origin === "own" && kind === "prometheus");

export const quoted = (kind: DbKind, name: string) =>
  PLAIN.test(name) ? name : kind === "postgresql" ? `"${name.replaceAll('"', '""')}"` : `\`${name.replaceAll("`", "``")}\``;

const select = (columns: string[], from: string) => `SELECT ${columns.length ? columns.join(",\n       ") : "*"}\nFROM ${from}`;

const total = (column: string | undefined, title: string, unit = "") =>
  metricRow(column ? { name: title, expr: `SUM(${column})`, unit } : { name: t("start.rows"), expr: "COUNT(*)" });

export function fromView(view: Pick<ViewOut, "name" | "columns">): Written {
  if (view.name in starts) {
    const { query, metrics } = starts[view.name as keyof typeof starts];
    const rows = (Object.keys(metrics) as Named[]).map((key) => metricRow({ name: GIVEN[key][0], unit: GIVEN[key][1], expr: metrics[key] }));
    return { sql: query, metrics: rows };
  }
  const shown = view.columns.filter((c) => !ID.test(c.name));
  const number = shown.find((c) => c.type === "number");
  return { sql: select(shown.map((c) => c.name), view.name), metrics: [total(number?.name, number?.title || number?.name || "", number?.unit)] };
}

export function fromTable(kind: DbKind, table: string, columns: Pick<TableColumn, "name" | "label" | "kind">[]): Written {
  const number = columns.find((c) => c.kind === "number");
  return {
    sql: select(columns.map((c) => quoted(kind, c.name)), quoted(kind, table)),
    metrics: [total(number && quoted(kind, number.name), number?.label ?? "")],
  };
}

const blank = (origin: Origin): Draft => ({ name: "", visibility: "private", origin, conn: null, sql: "", labels: {}, metrics: [metricRow()] });

type Place = Pick<ConnectionOut, "conn_uuid" | "kind">;

export interface Places<C extends Place = Place> {
  views: ViewOut[];
  conns: C[];
  metrics: boolean;
}

export function firstOrigin({ views, conns, metrics }: Places): Origin | null {
  if (views.length) return "view";
  if (conns.length) return "own";
  return metrics ? "metrics" : null;
}

export function startOf(origin: Origin, { views, conns }: Places, wanted: string | null): Draft {
  const start = blank(origin);
  if (origin === "own") return { ...start, conn: conns[0]?.conn_uuid ?? null };
  if (origin === "metrics") return { ...start, metrics: [metricRow({ name: t("start.slowest"), expr: SLOWEST, unit: t("source.secondUnit"), rollup: "max" })] };
  const view = [wanted, ...PREFERRED].map((name) => views.find((v) => v.name === name)).find(Boolean) ?? views[0];
  return view ? { ...start, ...fromView(view) } : start;
}

export const draftOf = (d: Dataset): Draft => ({
  name: d.name,
  visibility: d.visibility,
  origin: d.origin,
  conn: d.conn_uuid,
  sql: d.query,
  labels: Object.fromEntries(d.fields.map((f) => [f.code, f.label])),
  metrics: d.metrics.map(({ metric_uuid, name, expr, unit, rollup }) => metricRow({ metric_uuid, name, expr, unit, rollup })),
});

export const fingerprint = (d: Draft) => JSON.stringify({ ...d, metrics: d.metrics.map((m) => ({ ...m, key: "" })) });

export const sameWriting = (a: Written, b: Written) =>
  a.sql === b.sql && JSON.stringify(a.metrics.map((m) => [m.name, m.expr, m.unit])) === JSON.stringify(b.metrics.map((m) => [m.name, m.expr, m.unit]));

export const sentMetric = ({ metric_uuid, name, expr, unit, rollup }: MetricRow): MetricIn => ({ metric_uuid, name: name.trim(), expr: expr.trim(), unit: unit.trim(), rollup });

export function bodyOf(d: Draft, columns: Pick<DatasetColumn, "name">[]): DatasetIn {
  return {
    name: d.name.trim(),
    visibility: d.visibility,
    origin: d.origin,
    conn_uuid: d.conn,
    query: d.sql,
    fields: columns.map(({ name }) => ({ code: name, label: (d.labels[name] ?? "").trim() })),
    metrics: d.metrics.map(sentMetric),
  };
}

const WORDS = /[\s"`'(),;=<>+*/]+/;

export function namedIn<T extends { name: string }>(sql: string, all: T[]): T[] {
  const words = new Set(sql.split(WORDS));
  return all.filter((one) => words.has(one.name));
}

const WHEN: ColumnType[] = ["date", "time"];

export const exposed = (columns: DatasetColumn[], labels: Record<string, string>) =>
  columns.filter((c) => !WHEN.includes(c.type) && c.name !== TENANT_COLUMN).map((c) => labels[c.name]?.trim() || c.title || c.name);
