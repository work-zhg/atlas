"use client";

import { errorText, useDebounced } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Input, Spin } from "antd";

import { api } from "@/lib/api";
import type { Visibility } from "@/lib/types";

import { Hint } from "./common";
import { NEW_PROMQL, PromqlFields, type PromqlMetric } from "./PromqlFields";
import { VisibilityChoice } from "./VisibilityChoice";

export interface PromqlDataset {
  name: string;
  description: string;
  visibility: Visibility;
  metric: PromqlMetric;
}

export const NEW_PROMQL_DATASET: PromqlDataset = { name: "", description: "", visibility: "private", metric: NEW_PROMQL };

export const promqlDatasetReady = (d: PromqlDataset) => !!(d.name.trim() && d.metric.name.trim() && d.metric.expr.trim());

export function PromqlDatasetForm({ conn, value, onChange }: { conn: string; value: PromqlDataset; onChange: (v: PromqlDataset) => void }) {
  const set = (patch: Partial<PromqlDataset>) => onChange({ ...value, ...patch });
  return (
    <>
      <div style={{ display: "grid", gridTemplateColumns: "80px 1fr", gap: 12, alignItems: "start", marginBottom: 12 }}>
        <span className="rp-sm" style={{ paddingTop: 5 }}>名称</span>
        <Input value={value.name} maxLength={100} onChange={(e) => set({ name: e.target.value })} placeholder="例如：容器资源" />
        <span className="rp-sm" style={{ paddingTop: 5 }}>描述</span>
        <Input value={value.description} maxLength={1000} onChange={(e) => set({ description: e.target.value })} placeholder="可选" />
        <span className="rp-sm" style={{ paddingTop: 5 }}>可见范围</span>
        <VisibilityChoice value={value.visibility} onChange={(v) => set({ visibility: v })} />
      </div>
      <div className="rp-sm" style={{ fontWeight: 600, margin: "16px 0 10px" }}>指标</div>
      <PromqlFields value={value.metric} onChange={(metric) => set({ metric })} />
      <div style={{ margin: "10px 0 0 92px" }}>
        <PromqlCheck conn={conn} expr={value.metric.expr} />
      </div>
    </>
  );
}

function PromqlCheck({ conn, expr }: { conn: string; expr: string }) {
  const settled = useDebounced(expr.trim(), 500);
  const { data, error, isFetching } = useQuery({
    queryKey: ["promql", conn, settled],
    queryFn: () => api.post(`/connections/${conn}/promql`, { expr: settled }),
    enabled: !!settled,
    retry: false,
    staleTime: 60_000,
  });
  if (!settled) return null;
  if (isFetching) return <Spin size="small" />;
  if (error) return <Hint tone="warn">{errorText(error)}</Hint>;
  if (!data) return null;
  if (!data.series) return <Hint tone="warn">查询结果为空，暂时无法识别标签；有数据后重新保存指标即可</Hint>;
  return (
    <Hint tone="ok">
      查询成功，返回 {data.series} 条序列，
      {data.labels.length === 0 ? (
        "无标签"
      ) : (
        <>
          标签：
          {data.labels.map((l, i) => (
            <span key={l.name}>
              {i > 0 && "、"}
              <span className="rp-mono">{l.name}</span>
              <span className="rp-muted">（{l.examples.join("、")}）</span>
            </span>
          ))}
        </>
      )}
    </Hint>
  );
}
