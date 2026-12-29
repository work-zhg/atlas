"use client";

import { Input, Select } from "antd";

import { t } from "@/i18n";
import { TYPE_TEXT } from "@/lib/format";
import type { DataType, Rollup } from "@/lib/types";

import { Help } from "./common";
import { Seg } from "./StyleControls";

export interface PromqlMetric {
  name: string;
  data_type: DataType;
  rollup: Rollup;
  expr: string;
}

export const NEW_PROMQL: PromqlMetric = { name: "", data_type: "decimal", rollup: "max", expr: "" };

const ROLLUPS: { value: Rollup; label: string }[] = [
  { value: "max", label: t("promql.max") },
  { value: "avg", label: t("promql.avg") },
  { value: "sum", label: t("promql.sum") },
];

const TYPES: DataType[] = ["integer", "decimal", "percent", "bytes"];

export function PromqlFields({ value, onChange }: { value: PromqlMetric; onChange: (v: PromqlMetric) => void }) {
  const set = (patch: Partial<PromqlMetric>) => onChange({ ...value, ...patch });
  return (
    <div style={{ display: "grid", gridTemplateColumns: "80px 1fr", gap: 12, alignItems: "start" }}>
      <span className="rp-sm" style={{ paddingTop: 5 }}>{t("promql.metricName")}</span>
      <Input value={value.name} maxLength={100} onChange={(e) => set({ name: e.target.value })} placeholder={t("promql.metricExample")} />
      <span className="rp-sm" style={{ paddingTop: 5 }}>PromQL</span>
      <Input.TextArea
        className="rp-mono"
        value={value.expr}
        onChange={(e) => set({ expr: e.target.value })}
        autoSize={{ minRows: 4, maxRows: 14 }}
        spellCheck={false}
        placeholder={"sum by (service) (rate(http_requests_total[2m]))"}
      />
      <span className="rp-sm" style={{ paddingTop: 5 }}>{t("metric.dataType")}</span>
      <span>
        <Seg
          value={value.data_type}
          options={TYPES.map((t) => [t, TYPE_TEXT[t]] as [DataType, string])}
          onChange={(v) => set({ data_type: v })}
        />
      </span>
      <span className="rp-sm rp-row" style={{ paddingTop: 5, gap: 4 }}>
        {t("promql.rollup")}
        <Help text={t("promql.rollupNote")} />
      </span>
      <Select value={value.rollup} onChange={(v) => set({ rollup: v })} options={ROLLUPS} style={{ width: 140 }} />
    </div>
  );
}
