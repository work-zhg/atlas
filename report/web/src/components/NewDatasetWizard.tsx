"use client";

import { DataTable, ErrorBox, errorText, SearchInput } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Alert, Button, Checkbox, Empty, Input, Modal, Radio, Select, Spin, Steps } from "antd";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { useConnections, useTables } from "@/lib/hooks";
import type { ColumnInfo, Visibility } from "@/lib/types";

import { FieldType } from "./common";
import { NEW_PROMQL_DATASET, PromqlDatasetForm, promqlDatasetReady } from "./PromqlDatasetForm";
import { VisibilityChoice } from "./VisibilityChoice";

type Grain = "month" | "day";

function grainHint(table: string): Grain | undefined {
  if (/_(d|day|daily)$/i.test(table)) return "day";
  if (/_(m|month|monthly)$/i.test(table)) return "month";
  return undefined;
}

export function NewDatasetWizard({
  open,
  onClose,
  conn: initialConn,
  table: initialTable,
}: {
  open: boolean;
  onClose: () => void;
  conn?: string;
  table?: string;
}) {
  const { data: all = [], isLoadingError, error: connsError, refetch: refetchConns } = useConnections(open);
  const conns = useMemo(() => all.filter((c) => c.status !== "revoked"), [all]);
  const [step, setStep] = useState(0);
  const [conn, setConn] = useState<string | undefined>(initialConn);
  const [table, setTable] = useState<string | undefined>(initialTable);
  const [q, setQ] = useState("");
  const [metricCols, setMetricCols] = useState<string[] | null>(null);
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [vis, setVis] = useState<Visibility>("private");
  const [grain, setGrain] = useState<Grain>();
  const [saving, setSaving] = useState(false);
  const [promql, setPromql] = useState(NEW_PROMQL_DATASET);
  const { message } = App.useApp();
  const qc = useQueryClient();
  const router = useRouter();
  const prom = conns.find((c) => c.conn_uuid === conn)?.kind === "prometheus";
  const { data: tables, isLoading: loadingTables, error: tablesError } = useTables(prom ? undefined : conn);
  const { data: cols } = useQuery({
    queryKey: ["columns", conn, table],
    queryFn: () => api.get(`/connections/${conn}/tables/${table}`),
    enabled: !!conn && !!table && step >= 1,
  });

  useEffect(() => {
    if (open) {
      setStep(initialTable ? 1 : 0);
      setConn(initialConn ?? conns[0]?.conn_uuid);
      setTable(initialTable);
      setMetricCols(null);
      setName("");
      setDesc("");
      setVis("private");
      setPromql(NEW_PROMQL_DATASET);
    }
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!conn && conns[0]) setConn(conns[0].conn_uuid);
  }, [conns, conn]);
  useEffect(() => setGrain(table ? grainHint(table) : undefined), [table]);

  const needle = q.trim().toLowerCase();
  const info = tables?.find((t) => t.name === table);
  useEffect(() => {
    if (step === 2 && !name && info) setName(info.comment.replace(/[（(].*?[）)]/g, "").trim() || info.name);
  }, [step]); // eslint-disable-line react-hooks/exhaustive-deps

  const numeric = (cols?.columns ?? []).filter((c) => c.kind === "number").map((c) => c.name);
  const chosen = metricCols ?? numeric;
  const hasTime = (cols?.columns ?? []).some((c) => c.kind === "time");
  const needGrain = hasTime && !grain;

  const post = () =>
    prom
      ? api.post("/datasets/promql", { ...promql, conn_uuid: conn!, description: promql.description.trim() || null })
      : api.post("/datasets", {
          conn_uuid: conn!,
          table: table!,
          name: name.trim() || undefined,
          description: desc.trim() || undefined,
          visibility: vis,
          time_grain: hasTime ? grain : undefined,
          metric_columns: chosen,
        });
  const create = async () => {
    setSaving(true);
    try {
      const ds = await post();
      await qc.invalidateQueries({ queryKey: ["datasets"] });
      message.success(t("common.created"));
      onClose();
      router.push(`/datasets/${ds.dataset_uuid}`);
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  const foot =
    prom ? (
      <>
        <Button onClick={onClose}>{t("common.cancel")}</Button>
        <Button type="primary" loading={saving} disabled={!promqlDatasetReady(promql)} onClick={create}>
          {t("common.create")}
        </Button>
      </>
    ) : step === 0 ? (
      <>
        <Button onClick={onClose}>{t("common.cancel")}</Button>
        <Button type="primary" disabled={!table} onClick={() => setStep(1)}>
          {t("text.next")}
        </Button>
      </>
    ) : step === 1 ? (
      <>
        <Button onClick={() => setStep(0)}>{t("wizard.back")}</Button>
        <Button type="primary" disabled={!cols || needGrain} onClick={() => setStep(2)}>
          {t("text.next")}
        </Button>
      </>
    ) : (
      <>
        <Button onClick={() => setStep(1)}>{t("wizard.back")}</Button>
        <Button type="primary" loading={saving} onClick={create}>
          {t("common.create")}
        </Button>
      </>
    );

  return (
    <Modal title={t("dataset.new")} open={open} onCancel={onClose} width={760} footer={foot} destroyOnHidden>
      {!prom && (
        <Steps size="small" current={step} items={[{ title: t("wizard.chooseTables") }, { title: t("wizard.fieldsMetrics") }, { title: t("common.basicInfo") }]} style={{ marginBottom: 16 }} />
      )}
      {step === 0 &&
        (isLoadingError ? (
          <ErrorBox error={connsError} onRetry={() => void refetchConns()} />
        ) : conns.length === 0 ? (
          <Empty description={t("source.none")} />
        ) : (
          <>
            <div className="rp-row" style={{ marginBottom: prom ? 16 : 10 }}>
              <Select
                style={{ width: 260 }}
                aria-label={t("source.title")}
                value={conn}
                onChange={(v) => {
                  setConn(v);
                  setTable(undefined);
                }}
                options={conns.map((c) => ({ value: c.conn_uuid, label: t("wizard.sourceOption", { name: c.name, kind: c.kind_text }) }))}
              />
              {!prom && <SearchInput value={q} onChange={setQ} placeholder={t("source.searchTables")} />}
            </div>
            {prom && <PromqlDatasetForm conn={conn!} value={promql} onChange={setPromql} />}
            {tablesError && <Alert type="error" showIcon message={errorText(tablesError)} />}
            {prom ? null : loadingTables ? (
              <Spin />
            ) : (
              <div style={{ maxHeight: 360, overflow: "auto" }} className="rp-panel">
                {(tables ?? [])
                  .filter((t) => t.name.toLowerCase().includes(needle) || t.comment.toLowerCase().includes(needle))
                  .map((one) => (
                    <div
                      key={one.name}
                      className="rp-ds-row"
                      style={{ background: table === one.name ? "var(--primary-soft)" : undefined }}
                      onClick={() => setTable(one.name)}
                    >
                      <Radio checked={table === one.name} />
                      <div className="rp-grow">
                        <b className="rp-mono">{one.name}</b>
                        <span className="rp-muted rp-sm" style={{ marginLeft: 8 }}>
                          {one.comment}
                        </span>
                        <div className="rp-xs rp-muted">
                          {one.rows != null && <>{t("wizard.aboutRows", { rows: one.rows.toLocaleString() })}</>}
                          {one.datasets.length > 0 && <> {t("wizard.usedBy", { datasets: one.datasets.join(t("common.listSeparator")) })}</>}
                        </div>
                      </div>
                    </div>
                  ))}
              </div>
            )}
          </>
        ))}
      {step === 1 && (
        <>
          {!cols ? (
            <Spin />
          ) : (
            <DataTable
              inset
              rowKey="name"
              scroll={{ y: 320 }}
              dataSource={cols.columns}
              columns={[
                { title: t("dataset.field"), dataIndex: "name", render: (v: string) => <span className="rp-mono">{v}</span> },
                { title: t("field.displayName"), dataIndex: "label" },
                {
                  title: t("common.type"),
                  dataIndex: "kind",
                  render: (k: ColumnInfo["kind"]) => (
                    <span className="rp-row">
                      <FieldType kind={k} />
                      {k === "time" ? t("common.time") : k === "number" ? t("field.number") : t("field.dimension")}
                    </span>
                  ),
                },
                {
                  title: t("wizard.makeSums"),
                  render: (_: unknown, c: ColumnInfo) =>
                    c.kind === "number" ? (
                      <Checkbox
                        checked={chosen.includes(c.name)}
                        onChange={(e) =>
                          setMetricCols(e.target.checked ? [...chosen, c.name] : chosen.filter((x) => x !== c.name))
                        }
                      >
                        <span className="rp-mono rp-xs">SUM({c.name})</span>
                      </Checkbox>
                    ) : null,
                },
              ]}
            />
          )}
          {cols && !hasTime && (
            <Alert style={{ marginTop: 10 }} type="warning" showIcon message={t("wizard.noDateField")} />
          )}
          {cols && hasTime && (
            <div className="rp-row" style={{ marginTop: 12 }}>
              <span className="rp-sm">{t("wizard.timeGrain")}</span>
              <Radio.Group value={grain} onChange={(e) => setGrain(e.target.value)}>
                <Radio value="month">{t("filter.byMonth")}</Radio>
                <Radio value="day">{t("filter.byDay")}</Radio>
              </Radio.Group>
            </div>
          )}
        </>
      )}
      {step === 2 && (
        <div style={{ display: "grid", gridTemplateColumns: "80px 1fr", gap: 12, alignItems: "start" }}>
          <span className="rp-sm" style={{ paddingTop: 5 }}>{t("common.name")}</span>
          <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} />
          <span className="rp-sm" style={{ paddingTop: 5 }}>{t("common.description")}</span>
          <Input.TextArea rows={2} value={desc} onChange={(e) => setDesc(e.target.value)} placeholder={t("text.optional")} maxLength={1000} />
          <span className="rp-sm" style={{ paddingTop: 5 }}>{t("common.visibility")}</span>
          <VisibilityChoice value={vis} onChange={setVis} />
        </div>
      )}
    </Modal>
  );
}
