"use client";

/**
 * 新建数据集：指标库的只有一步，写第一个指标的 PromQL。结果带哪些标签，数据集就有哪些字段；
 * 其余指标建好以后在详情里加。
 */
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

/** 能不能创建：写得对不对创建时服务端还会再查一次 */
export const promqlDatasetReady = (d: PromqlDataset) => !!(d.name.trim() && d.metric.name.trim() && d.metric.expr.trim());

export function PromqlDatasetForm({ conn, value, onChange }: { conn: string; value: PromqlDataset; onChange: (v: PromqlDataset) => void }) {
  const set = (patch: Partial<PromqlDataset>) => onChange({ ...value, ...patch });
  return (
    <>
      <div style={{ display: "grid", gridTemplateColumns: "80px 1fr", gap: 12, alignItems: "start", marginBottom: 12 }}>
        <span className="rp-sm" style={{ paddingTop: 5 }}>名称</span>
        <Input value={value.name} maxLength={100} onChange={(e) => set({ name: e.target.value })} placeholder="如 容器资源" />
        <span className="rp-sm" style={{ paddingTop: 5 }}>描述</span>
        <Input value={value.description} maxLength={1000} onChange={(e) => set({ description: e.target.value })} placeholder="可选" />
        <span className="rp-sm" style={{ paddingTop: 5 }}>权限</span>
        <VisibilityChoice value={value.visibility} onChange={(v) => set({ visibility: v })} />
      </div>
      <div className="rp-sm" style={{ fontWeight: 600, margin: "16px 0 10px" }}>第一个指标</div>
      <PromqlFields value={value.metric} onChange={(metric) => set({ metric })} />
      <div style={{ margin: "10px 0 0 92px" }}>
        <PromqlCheck conn={conn} expr={value.metric.expr} />
      </div>
    </>
  );
}

/** 查一次：有几条线、带哪些标签；写错了是什么错 */
function PromqlCheck({ conn, expr }: { conn: string; expr: string }) {
  const settled = useDebounced(expr.trim(), 500);
  const { data, error, isFetching } = useQuery({
    queryKey: ["promql", conn, settled],
    queryFn: () => api.post(`/connections/${conn}/promql`, { expr: settled }),
    enabled: !!settled,
    retry: false,
    staleTime: 60_000,
  });
  if (!settled) return <Hint>PromQL 结果里的标签会成为数据集的字段</Hint>;
  if (isFetching) return <Spin size="small" />;
  if (error) return <Hint tone="warn">{errorText(error)}</Hint>;
  if (!data) return null;
  if (!data.series) return <Hint tone="warn">现在查不到数据：可以先建，但这时还不知道有哪些标签，查得到以后重新保存指标就会加上</Hint>;
  return (
    <Hint tone="ok">
      查到 {data.series} 条线，
      {data.labels.length === 0 ? (
        "没有标签"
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
