"use client";

import { Button, Collapse, Input, Select, Switch } from "antd";

import { t } from "@/i18n";
import { TYPE_TEXT, UNIT_TEXT, describeFormat, formatValue, typeFormat } from "@/lib/format";
import type { DatasetMetric, DataType, MetricProps, NumberFormat } from "@/lib/types";

import { Seg } from "./StyleControls";

const SAMPLE: Record<DataType, number> = { integer: 35788316, decimal: 35788316.1, percent: 0.2923, bytes: 201326592 };

export function MetricFormats({
  metrics,
  props,
  onChange,
}: {
  metrics: Pick<DatasetMetric, "metric_uuid" | "name" | "data_type" | "unit">[];
  props: Record<string, MetricProps>;
  onChange: (next: Record<string, MetricProps>) => void;
}) {
  if (!metrics.length) return null;
  return (
    <Collapse
      size="small"
      items={metrics.map((m) => {
        const p = props[m.metric_uuid] ?? {};
        const fmt: NumberFormat = p.fmt ?? typeFormat(m.data_type, m.unit);
        const set = (patch: Partial<MetricProps>) => {
          const next = { ...p, ...patch };
          if (!next.label) delete next.label;
          if (!next.fmt) delete next.fmt;
          const all = { ...props };
          if (Object.keys(next).length) all[m.metric_uuid] = next;
          else delete all[m.metric_uuid];
          onChange(all);
        };
        const setFmt = (patch: Partial<NumberFormat>) => set({ fmt: { ...fmt, ...patch } });
        return {
          key: m.metric_uuid,
          label: (
            <span className="rp-row" style={{ gap: 6 }}>
              <b>{p.label || m.name}</b>
              <span className="rp-xs rp-muted">{TYPE_TEXT[m.data_type]}</span>
              <span className="rp-xs rp-muted" style={{ marginLeft: "auto" }}>
                {t("format.example", { state: p.fmt || p.label ? t("format.changed") : t("text.default"), value: formatValue(SAMPLE[m.data_type], fmt) })}
              </span>
            </span>
          ),
          children: (
            <div className="rp-props">
              <span className="k">{t("common.displayName")}</span>
              <Input size="small" placeholder={m.name} value={p.label ?? ""} onChange={(e) => set({ label: e.target.value })} />
              <span className="k">{t("common.type")}</span>
              <Seg
                value={fmt.type}
                options={[["number", t("format.number")], ["percent", t("format.percent")], ["bytes", t("format.bytes")]]}
                onChange={(v) => setFmt(v === "number" ? { type: v, unit: "auto", dec: 2, sep: true } : { type: v, dec: 1 })}
              />
              {fmt.type === "number" && (
                <>
                  <span className="k">{t("format.unit")}</span>
                  <Select size="small" value={fmt.unit ?? "none"} onChange={(v) => setFmt({ unit: v })} options={UNIT_TEXT.map(([v, l]) => ({ value: v, label: l }))} />
                  <span className="k">{t("format.thousands")}</span>
                  <Switch size="small" checked={fmt.sep !== false} onChange={(v) => setFmt({ sep: v })} />
                </>
              )}
              <span className="k">{t("format.decimals")}</span>
              <Seg value={fmt.dec ?? 2} options={[[0, "0"], [1, "1"], [2, "2"], [3, "3"], [4, "4"]]} onChange={(v) => setFmt({ dec: v })} />
              <span className="k">{t("format.affixes")}</span>
              <span className="rp-row">
                <Input size="small" placeholder={t("format.prefixExample")} value={fmt.prefix ?? ""} onChange={(e) => setFmt({ prefix: e.target.value || undefined })} />
                <Input size="small" placeholder={t("format.suffixExample")} value={fmt.suffix ?? ""} onChange={(e) => setFmt({ suffix: e.target.value || undefined })} />
              </span>
              <span />
              <span className="rp-xs rp-muted">
                {describeFormat(fmt)}{" "}
                <Button size="small" type="link" style={{ padding: 0 }} onClick={() => set({ fmt: undefined, label: undefined })}>
                  {t("format.restore")}
                </Button>
              </span>
            </div>
          ),
        };
      })}
    />
  );
}
