"use client";

import { Input, Select } from "antd";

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
  { value: "max", label: "最大值" },
  { value: "avg", label: "平均值" },
  { value: "sum", label: "求和" },
];

const TYPES: DataType[] = ["integer", "decimal", "percent", "bytes"];

export function PromqlFields({ value, onChange }: { value: PromqlMetric; onChange: (v: PromqlMetric) => void }) {
  const set = (patch: Partial<PromqlMetric>) => onChange({ ...value, ...patch });
  return (
    <div style={{ display: "grid", gridTemplateColumns: "80px 1fr", gap: 12, alignItems: "start" }}>
      <span className="rp-sm" style={{ paddingTop: 5 }}>指标名称</span>
      <Input value={value.name} maxLength={100} onChange={(e) => set({ name: e.target.value })} placeholder="例如：内存使用率" />
      <span className="rp-sm" style={{ paddingTop: 5 }}>PromQL</span>
      <Input.TextArea
        className="rp-mono"
        value={value.expr}
        onChange={(e) => set({ expr: e.target.value })}
        autoSize={{ minRows: 4, maxRows: 14 }}
        spellCheck={false}
        placeholder={"sum by (service) (rate(http_requests_total[2m]))"}
      />
      <span className="rp-sm" style={{ paddingTop: 5 }}>数据类型</span>
      <span>
        <Seg
          value={value.data_type}
          options={TYPES.map((t) => [t, TYPE_TEXT[t]] as [DataType, string])}
          onChange={(v) => set({ data_type: v })}
        />
      </span>
      <span className="rp-sm rp-row" style={{ paddingTop: 5, gap: 4 }}>
        汇总方式
        <Help text="多条序列合并为一个值时的计算方式" />
      </span>
      <Select value={value.rollup} onChange={(v) => set({ rollup: v })} options={ROLLUPS} style={{ width: 140 }} />
    </div>
  );
}
