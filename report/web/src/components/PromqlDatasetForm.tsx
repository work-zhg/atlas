"use client";

import { errorText, useDebounced } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Input, Spin } from "antd";

import { t } from "@/i18n";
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
        <span className="rp-sm" style={{ paddingTop: 5 }}>{t("common.name")}</span>
        <Input value={value.name} maxLength={100} onChange={(e) => set({ name: e.target.value })} placeholder={t("promql.nameExample")} />
        <span className="rp-sm" style={{ paddingTop: 5 }}>{t("common.description")}</span>
        <Input value={value.description} maxLength={1000} onChange={(e) => set({ description: e.target.value })} placeholder={t("text.optional")} />
        <span className="rp-sm" style={{ paddingTop: 5 }}>{t("common.visibility")}</span>
        <VisibilityChoice value={value.visibility} onChange={(v) => set({ visibility: v })} />
      </div>
      <div className="rp-sm" style={{ fontWeight: 600, margin: "16px 0 10px" }}>{t("dataset.metrics")}</div>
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
  if (!data.series) return <Hint tone="warn">{t("promql.emptyResult")}</Hint>;
  return (
    <Hint tone="ok">
      {t("promql.found", { count: data.series })}
      {data.labels.length === 0 ? (
        t("promql.noLabels")
      ) : (
        <>
          {t("promql.labels")}
          {data.labels.map((l, i) => (
            <span key={l.name}>
              {i > 0 && t("common.listSeparator")}
              <span className="rp-mono">{l.name}</span>
              <span className="rp-muted">{t("promql.examples", { examples: l.examples.join(t("common.listSeparator")) })}</span>
            </span>
          ))}
        </>
      )}
    </Hint>
  );
}
