"use client";

/**
 * 一个指标在这张图里的显示名和格式（概要设计 §6「怎么画」）：数字还是百分比、单位、小数位、千分位、前后缀。
 * 不改就按数据类型的默认格式；只影响这张图。
 */
import { Button, Collapse, Input, Select, Switch } from "antd";

import { TYPE_TEXT, UNIT_TEXT, describeFormat, formatValue, typeFormat } from "@/lib/format";
import type { DataType, MetricProps, NumberFormat } from "@/lib/types";

import { Seg } from "./StyleControls";

const SAMPLE: Record<DataType, number> = { integer: 35788316, decimal: 35788316.1, percent: 0.2923, bytes: 201326592 };

export function MetricFormats({
  metrics,
  props,
  onChange,
}: {
  metrics: { metric_uuid: string; name: string; data_type: DataType }[];
  props: Record<string, MetricProps>;
  onChange: (next: Record<string, MetricProps>) => void;
}) {
  if (!metrics.length) return null;
  return (
    <Collapse
      size="small"
      items={metrics.map((m) => {
        const p = props[m.metric_uuid] ?? {};
        const fmt: NumberFormat = p.fmt ?? typeFormat(m.data_type);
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
                {p.fmt || p.label ? "已改" : "默认"} · 例：{formatValue(SAMPLE[m.data_type], fmt)}
              </span>
            </span>
          ),
          children: (
            <div className="rp-props">
              <span className="k">显示名称</span>
              <Input size="small" placeholder={m.name} value={p.label ?? ""} onChange={(e) => set({ label: e.target.value })} />
              <span className="k">类型</span>
              <Seg
                value={fmt.type}
                options={[["number", "数字"], ["percent", "百分比"], ["bytes", "容量"]]}
                onChange={(v) => setFmt(v === "number" ? { type: v, unit: "auto", dec: 2, sep: true } : { type: v, dec: 1 })}
              />
              {fmt.type === "number" && (
                <>
                  <span className="k">单位</span>
                  <Select size="small" value={fmt.unit ?? "none"} onChange={(v) => setFmt({ unit: v })} options={UNIT_TEXT.map(([v, l]) => ({ value: v, label: l }))} />
                  <span className="k">千分位</span>
                  <Switch size="small" checked={fmt.sep !== false} onChange={(v) => setFmt({ sep: v })} />
                </>
              )}
              <span className="k">小数位</span>
              <Seg value={fmt.dec ?? 2} options={[[0, "0"], [1, "1"], [2, "2"], [3, "3"], [4, "4"]]} onChange={(v) => setFmt({ dec: v })} />
              <span className="k">前后缀</span>
              <span className="rp-row">
                <Input size="small" placeholder="如 ¥" value={fmt.prefix ?? ""} onChange={(e) => setFmt({ prefix: e.target.value || undefined })} />
                <Input size="small" placeholder="如 件" value={fmt.suffix ?? ""} onChange={(e) => setFmt({ suffix: e.target.value || undefined })} />
              </span>
              <span />
              <span className="rp-xs rp-muted">
                {describeFormat(fmt)}{" "}
                <Button size="small" type="link" style={{ padding: 0 }} onClick={() => set({ fmt: undefined, label: undefined })}>
                  恢复默认
                </Button>
              </span>
            </div>
          ),
        };
      })}
    />
  );
}
