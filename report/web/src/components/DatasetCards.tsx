"use client";

import { DataTable, Icon } from "@atlas/ui";
import { Button, Card, Input, Select } from "antd";
import type { ReactNode } from "react";

import { t } from "@/i18n";
import { type MetricRow, metricRow } from "@/lib/dataset";
import { formatValue, typeFormat } from "@/lib/format";
import { useMe } from "@/lib/hooks";
import type { DatasetColumn, Measured, Rollup } from "@/lib/types";

import { Help } from "./common";
import styles from "./data.module.css";

const NAME_MOST = 100;
const UNIT_MOST = 20;
const ROLLUPS: { value: Rollup; label: string }[] = [
  { value: "max", label: t("promql.max") },
  { value: "avg", label: t("promql.avg") },
  { value: "sum", label: t("promql.sum") },
];

export const TYPE: Record<DatasetColumn["type"], string> = { text: t("field.text"), number: t("field.number"), date: t("field.date"), time: t("common.time") };

export interface MetricsCardProps {
  rows: MetricRow[];
  promql: boolean;
  editing: number;
  measured: Map<string, Measured> | undefined;
  ready: boolean;
  tried: boolean;
  onChange: (rows: MetricRow[]) => void;
  onEdit: (at: number, rows: MetricRow[]) => void;
}

export function MetricsCard({ rows, promql, editing, measured, ready, tried, onChange, onEdit }: MetricsCardProps) {
  const { data: me } = useMe();
  const full = me && rows.length >= me.max_metrics ? t("metric.full", { count: me.max_metrics }) : undefined;
  const set = (key: string, patch: Partial<MetricRow>) => onChange(rows.map((m) => (m.key === key ? { ...m, ...patch } : m)));
  const add = () => {
    const next = [...rows, metricRow({ rollup: promql ? "max" : null })];
    onChange(next);
    if (promql) onEdit(rows.length, next);
  };
  const remove = (at: number) => {
    const next = rows.filter((_, i) => i !== at);
    onChange(next);
    if (promql) onEdit(at === editing ? 0 : editing - (at < editing ? 1 : 0), next);
  };
  const cell = (key: "name" | "expr" | "unit", label: string, most?: number, placeholder?: string) => (_: unknown, m: MetricRow) => (
    <Input
      value={m[key]}
      maxLength={most}
      placeholder={placeholder}
      status={tried && key !== "unit" && !m[key].trim() ? "error" : undefined}
      aria-label={m.name && key !== "name" ? t("metric.partOf", { name: m.name, part: label }) : label}
      onChange={(e) => set(m.key, { [key]: e.target.value })}
    />
  );
  return (
    <Card
      title={t("dataset.metrics")}
      extra={
        <Button icon={<Icon name="plus" size={13} />} disabled={!!full} title={full} onClick={add}>
          {t("metric.add")}
        </Button>
      }
    >
      <DataTable<MetricRow>
        inset
        rowKey="key"
        dataSource={rows}
        columns={[
          { title: t("common.name"), minWidth: 130, render: cell("name", t("promql.metricName"), NAME_MOST) },
          ...(promql
            ? [
                {
                  title: (
                    <span className={styles.head}>
                      {t("promql.rollup")}
                      <Help text={t("promql.rollupNote")} />
                    </span>
                  ),
                  width: 120,
                  render: (_: unknown, m: MetricRow) => (
                    <Select<Rollup> value={m.rollup ?? "max"} onChange={(rollup) => set(m.key, { rollup })} options={ROLLUPS} popupMatchSelectWidth={false} aria-label={t("promql.rollup")} style={{ width: "100%" }} />
                  ),
                },
              ]
            : [{ title: t("metric.expression"), minWidth: 200, className: styles.expr, render: cell("expr", t("metric.expression"), undefined, "SUM(cost)") }]),
          { title: t("field.unit"), width: 88, render: cell("unit", t("field.unit"), UNIT_MOST) },
          { title: promql ? t("metric.now") : t("common.result"), minWidth: 120, render: (_, m) => (ready ? <Value row={m} promql={promql} found={measured?.get(m.key)} /> : "—") },
          {
            title: "",
            key: "actions",
            align: "right",
            render: (_, _m, at) => (
              <span className={styles.head}>
                {promql && (
                  <Button type="link" size="small" disabled={at === editing} title={at === editing ? t("metric.inEditor") : undefined} onClick={() => onEdit(at, rows)}>
                    {t("metric.editQuery")}
                  </Button>
                )}
                {rows.length > 1 && <Button type="text" size="small" icon={<Icon name="x" size={13} />} aria-label={t("metric.remove")} title={t("metric.remove")} onClick={() => remove(at)} />}
              </span>
            ),
          },
        ]}
      />
    </Card>
  );
}

function Value({ row, promql, found }: { row: MetricRow; promql: boolean; found: Measured | undefined }): ReactNode {
  if (!row.expr.trim()) return <span className={styles.sub}>{promql ? t("metric.enterPromql") : t("metric.example")}</span>;
  if (!found) return <span className="rp-spin" />;
  if (found.error) return <span className={styles.bad}>{found.error}</span>;
  if (found.objects !== null && found.objects !== 1) return <span className={styles.value}>{t("metric.objects", { count: found.objects })}</span>;
  return <span className={styles.value}>{formatValue(found.value, typeFormat(found.data_type, row.unit))}</span>;
}

export function FieldsCard({ columns, labels, onChange }: { columns: DatasetColumn[] | null; labels: Record<string, string>; onChange: (labels: Record<string, string>) => void }) {
  return (
    <Card title={t("dataset.fields")}>
      {!columns ? (
        <span className={styles.sub}>{t("field.runToShow")}</span>
      ) : (
        <DataTable<DatasetColumn>
          inset
          rowKey="name"
          dataSource={columns}
          empty={t("field.none")}
          columns={[
            { title: t("dataset.field"), render: (_, c) => <span className={styles.code}>{c.name}</span> },
            { title: t("common.type"), width: 72, render: (_, c) => TYPE[c.type] },
            {
              title: t("common.displayName"),
              render: (_, c) => (
                <Input
                  value={labels[c.name] ?? c.title}
                  maxLength={NAME_MOST}
                  placeholder={c.title || c.name}
                  aria-label={t("field.nameOf", { name: c.name })}
                  onChange={(e) => onChange({ ...labels, [c.name]: e.target.value })}
                />
              ),
            },
          ]}
        />
      )}
    </Card>
  );
}
