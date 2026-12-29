"use client";

import { errorText, Icon, Rich, useDebounced } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { App, Input, Modal, Select } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { formatValue, typeFormat } from "@/lib/format";
import type { Dataset, DatasetMetric } from "@/lib/types";

import { NEW_PROMQL, PromqlFields, type PromqlMetric } from "./PromqlFields";
import { TrialGroups } from "./TrialGroups";

export function PromqlMetricEditor({
  ds,
  metric,
  onClose,
  onSaved,
}: {
  ds: Dataset;
  metric: DatasetMetric | null;
  onClose: () => void;
  onSaved: (d: Dataset) => void;
}) {
  const { message } = App.useApp();
  const [v, setV] = useState<PromqlMetric>(() =>
    metric ? { name: metric.name, data_type: metric.data_type, rollup: metric.rollup ?? "max", expr: metric.display } : NEW_PROMQL,
  );
  const [desc, setDesc] = useState(metric?.description ?? "");
  const groupable = ds.fields.filter((f) => f.kind === "dimension");
  const [by, setBy] = useState(groupable[0]?.code ?? "");
  const [saving, setSaving] = useState(false);
  const settled = useDebounced(v.expr.trim(), 500);
  const { data: trial, isFetching } = useQuery({
    queryKey: ["trial", ds.dataset_uuid, settled, v.rollup, by],
    queryFn: () => api.post("/query/trial", { dataset: ds.dataset_uuid, expr: settled, rollup: v.rollup, by: by || undefined }),
    enabled: ds.readable && !!settled,
    staleTime: 15_000,
    retry: false,
  });
  const fmt = typeFormat(v.data_type);

  const save = async () => {
    setSaving(true);
    try {
      const body = { ...v, name: v.name.trim(), expr: v.expr.trim(), description: desc.trim() || null, version: ds.version };
      const out = metric
        ? await api.put(`/datasets/${ds.dataset_uuid}/metrics/${metric.metric_uuid}`, body)
        : await api.post(`/datasets/${ds.dataset_uuid}/metrics`, body);
      message.success(t("common.saved"));
      onSaved(out);
      onClose();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      title={metric ? t("metric.edit") : t("metric.new")}
      open
      onCancel={onClose}
      width={760}
      keyboard={false}
      maskClosable={false}
      okText={t("common.save")}
      onOk={save}
      okButtonProps={{ loading: saving, disabled: !v.name.trim() || !v.expr.trim() }}
    >
      <PromqlFields value={v} onChange={setV} />
      <div style={{ display: "grid", gridTemplateColumns: "80px 1fr", gap: 12, alignItems: "start", marginTop: 12 }}>
        <span className="rp-sm" style={{ paddingTop: 5 }}>{t("common.description")}</span>
        <Input value={desc} maxLength={500} onChange={(e) => setDesc(e.target.value)} placeholder={t("text.optional")} />
        {ds.readable && !!settled && (
          <>
            <span className="rp-sm" style={{ paddingTop: 5 }}>{t("promql.try")}</span>
            <div>
              {trial && !trial.ok ? (
                <div className="rp-sm rp-warn-text" style={{ paddingTop: 5 }}>
                  <Icon name="warn" size={13} /> {"error" in trial ? trial.error : trial.failure.message}
                </div>
              ) : (
                <>
                  <div className="rp-row rp-sm" style={{ marginBottom: 6 }}>
                    <Rich>{t.rich("promql.overall", { value: <b>{trial ? formatValue(trial.value, fmt) : "…"}</b> })}</Rich>
                    <span className="rp-grow" />
                    {isFetching && <span className="rp-spin" />}
                    {groupable.length > 0 && (
                      <Select
                        size="small"
                        style={{ width: 160 }}
                        value={by}
                        onChange={setBy}
                        options={[{ value: "", label: t("promql.noGroup") }, ...groupable.map((f) => ({ value: f.code, label: t("promql.by", { label: f.label }) }))]}
                      />
                    )}
                  </div>
                  <TrialGroups groups={trial?.groups ?? []} fmt={fmt} />
                </>
              )}
            </div>
          </>
        )}
      </div>
    </Modal>
  );
}
