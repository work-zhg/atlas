"use client";

import { DataTable, errorText, Icon, ListToolbar, Rich, RowActions, usePaging } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { App, Alert, Button, Input, Modal, Radio, Select, Spin, Switch, Tooltip, type TableColumnsType } from "antd";
import Link from "next/link";
import { useEffect, useMemo, useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { TYPE_TEXT } from "@/lib/format";
import { useUsage } from "@/lib/hooks";
import type { Dataset, DatasetField, DatasetMetric, FieldKind, TimeGrain } from "@/lib/types";

import { FailureView, FieldType } from "./common";
import { MetricEditor } from "./MetricEditor";
import { PromqlMetricEditor } from "./PromqlMetricEditor";

type OnChange = (d: Dataset) => void;

const KIND_TEXT: Record<FieldKind, string> = { time: t("common.time"), dimension: t("field.dimension"), number: t("field.number") };

function shortType(t: string): string {
  return t
    .replace("character varying", "varchar")
    .replace("timestamp without time zone", "timestamp")
    .replace("timestamp with time zone", "timestamptz")
    .replace("double precision", "double");
}

interface FieldDraft {
  fields: DatasetField[];
  time_field: string | null;
  time_grain: TimeGrain | null;
}

const draftOf = (ds: Dataset): FieldDraft => ({ fields: ds.fields, time_field: ds.time_field, time_grain: ds.time_grain });

export function FieldsTab({ ds, manager, onChange }: { ds: Dataset; manager: boolean; onChange: OnChange }) {
  const { message } = App.useApp();
  const [draft, setDraft] = useState<FieldDraft>(() => draftOf(ds));
  const [saving, setSaving] = useState(false);
  const [dropping, setDropping] = useState<string | null>(null);
  useEffect(() => setDraft(draftOf(ds)), [ds]);
  const dirty = JSON.stringify(draft) !== JSON.stringify(draftOf(ds));
  const comments = useMemo(() => Object.fromEntries(ds.schema.snapshot.map((c) => [c.name, c.comment])), [ds.schema.snapshot]);
  const editable = manager;
  const promql = ds.source === "promql";

  const setField = (code: string, patch: Partial<DatasetField>) =>
    setDraft((d) => {
      const fields = d.fields.map((f) => (f.code === code ? { ...f, ...patch } : f));
      const tf = d.time_field && fields.find((f) => f.code === d.time_field)?.kind !== "time" ? null : d.time_field;
      return { ...d, fields, time_field: tf, time_grain: tf ? d.time_grain : null };
    });

  const save = async () => {
    setSaving(true);
    try {
      const out = await api.put(`/datasets/${ds.dataset_uuid}`, {
        name: ds.name,
        description: ds.description,
        time_field: draft.time_field,
        time_grain: draft.time_grain,
        fields: draft.fields
          .filter((f) => !f.missing)
          .map((f) => ({ code: f.code, label: f.label, kind: f.kind, hidden: f.hidden, order_by: f.order_by })),
        version: ds.version,
      });
      onChange(out);
      message.success(t("field.saved"));
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  const column = async (col: string, act: "accept" | "ignore") => {
    try {
      onChange(await api.post(`/datasets/${ds.dataset_uuid}/columns/${encodeURIComponent(col)}/${act}`, { version: ds.version }));
      message.success(act === "accept" ? t("field.added", { column: col }) : t("field.ignored", { column: col }));
    } catch (e) {
      message.error(errorText(e));
    }
  };

  const others = (code: string) => draft.fields.filter((f) => f.code !== code && !f.missing).map((f) => ({ value: f.code, label: f.label }));

  const tableOnly: TableColumnsType<DatasetField> = [
    {
      title: t("field.dbType"),
      width: 130,
      render: (_, f) => <span className="rp-mono rp-xs rp-nw">{f.missing ? "—" : shortType(f.db_type)}</span>,
    },
    {
      title: t("source.comment"),
      render: (_, f) => <span className="rp-xs rp-muted">{f.missing ? "—" : comments[f.code] || ""}</span>,
    },
    {
      title: t("field.sortBy"),
      width: 140,
      render: (_, f) =>
        f.kind === "dimension" && !f.missing ? (
          editable ? (
            <Select
              size="small"
              allowClear
              placeholder={t("field.byValue")}
              style={{ width: 120 }}
              value={f.order_by ?? undefined}
              onChange={(v) => setField(f.code, { order_by: v ?? null })}
              options={others(f.code)}
            />
          ) : (
            <span className="rp-xs">{f.order_by ? draft.fields.find((x) => x.code === f.order_by)?.label : ""}</span>
          )
        ) : null,
    },
  ];

  return (
    <>
      <DataTable<DatasetField>
        rowKey="code"
        dataSource={draft.fields}
        rowClassName={(f) => (f.missing ? "rp-row-bad" : "")}
        columns={[
          { title: t("dataset.field"), dataIndex: "code", width: 150, render: (v: string) => <span className="rp-mono rp-sm">{v}</span> },
          {
            title: t("field.displayName"),
            width: 170,
            render: (_, f) =>
              editable && !f.missing ? (
                <Input size="small" value={f.label} maxLength={100} onChange={(e) => setField(f.code, { label: e.target.value })} />
              ) : (
                f.label
              ),
          },
          {
            title: t("common.type"),
            width: 130,
            render: (_, f) =>
              f.missing ? (
                <span className="rp-pill" data-tone="bad">{t("field.gone")}</span>
              ) : editable && !promql ? (
                <Select
                  size="small"
                  style={{ width: 100 }}
                  value={f.kind}
                  onChange={(k) => setField(f.code, { kind: k })}
                  options={(["time", "dimension", "number"] as FieldKind[]).map((k) => ({ value: k, label: KIND_TEXT[k] }))}
                />
              ) : (
                <span className="rp-row" style={{ gap: 4 }}>
                  <FieldType kind={f.kind} /> {KIND_TEXT[f.kind]}
                </span>
              ),
          },
          ...(promql ? [] : tableOnly),
          {
            title: t("common.settings"),
            width: 230,
            render: (_, f) => {
              if (f.missing)
                return editable ? (
                  <Button size="small" danger onClick={() => setDropping(f.code)}>
                    {t("field.delete")}
                  </Button>
                ) : null;
              if (f.kind === "time" && promql) return null;
              if (f.kind === "time")
                return (
                  <span className="rp-row" style={{ gap: 6 }}>
                    <Radio
                      checked={draft.time_field === f.code}
                      disabled={!editable}
                      onChange={() => setDraft((d) => ({ ...d, time_field: f.code, time_grain: d.time_grain ?? "month" }))}
                    >
                      <span className="rp-xs">{t("field.timeField")}</span>
                    </Radio>
                    {draft.time_field === f.code && (
                      <Select
                        size="small"
                        disabled={!editable}
                        value={draft.time_grain ?? "month"}
                        onChange={(g: TimeGrain) => setDraft((d) => ({ ...d, time_grain: g }))}
                        options={[
                          { value: "month", label: t("filter.byMonth") },
                          { value: "day", label: t("filter.byDay") },
                        ]}
                      />
                    )}
                  </span>
                );
              return (
                <Tooltip title={f.hidden ? t("field.hidden") : t("field.selectable")}>
                  <Switch size="small" disabled={!editable} checked={!f.hidden} onChange={(v) => setField(f.code, { hidden: !v })} />
                </Tooltip>
              );
            },
          },
        ]}
      />
      {draft.time_field == null && draft.fields.some((f) => f.kind === "time") && (
        <div className="rp-xs rp-muted" style={{ marginTop: 10 }}>
          {t("field.noTimeField")}
        </div>
      )}
      {ds.schema.added.length > 0 && (
        <div className="rp-panel" style={{ marginTop: 14, padding: 12 }}>
          <div className="rp-sm" style={{ marginBottom: 8 }}>
            <b>{t("field.new")}</b>
          </div>
          {ds.schema.added.map((col) => {
            const c = ds.schema.snapshot.find((x) => x.name === col);
            return (
              <div key={col} className="rp-row" style={{ padding: "4px 0" }}>
                <span className="rp-mono rp-sm" style={{ width: 160 }}>{col}</span>
                <span className="rp-mono rp-xs rp-muted" style={{ width: 110 }}>{c ? shortType(c.db_type) : ""}</span>
                <span className="rp-xs rp-muted rp-grow">{c?.comment}</span>
                {manager && (
                  <>
                    <Button size="small" onClick={() => column(col, "accept")}>
                      {t("field.include")}
                    </Button>
                    <Button size="small" type="text" onClick={() => column(col, "ignore")}>
                      {t("field.ignore")}
                    </Button>
                  </>
                )}
              </div>
            );
          })}
        </div>
      )}
      {editable && dirty && (
        <div className="rp-savebar">
          <span className="rp-sm">{t("field.unsaved")}</span>
          <span className="rp-grow" />
          <Button onClick={() => setDraft(draftOf(ds))}>{t("editor.discard")}</Button>
          <Button type="primary" loading={saving} onClick={save}>
            {t("common.save")}
          </Button>
        </div>
      )}
      <DropFieldModal ds={ds} code={dropping} onClose={() => setDropping(null)} onChange={onChange} />
    </>
  );
}

function DropFieldModal({ ds, code, onClose, onChange }: { ds: Dataset; code: string | null; onClose: () => void; onChange: OnChange }) {
  const { message } = App.useApp();
  const [busy, setBusy] = useState(false);
  const { data, isLoading } = useQuery({
    queryKey: ["impact", ds.dataset_uuid, code],
    queryFn: () => api.get(`/datasets/${ds.dataset_uuid}/fields/${encodeURIComponent(code!)}/impact`),
    enabled: !!code,
  });
  const field = ds.fields.find((f) => f.code === code);
  const drop = async () => {
    setBusy(true);
    try {
      onChange(await api.del(`/datasets/${ds.dataset_uuid}/fields/${encodeURIComponent(code!)}`, { version: ds.version }));
      message.success(t("common.deleted"));
      onClose();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal
      title={t("field.confirmDelete", { label: field?.label ?? code })}
      open={!!code}
      onCancel={onClose}
      onOk={drop}
      okText={t("common.delete")}
      okButtonProps={{ danger: true, loading: busy, disabled: isLoading }}
      destroyOnHidden
    >
      {isLoading || !data ? (
        <Spin />
      ) : (
        <>
          <p className="rp-sm">
            <Rich>{t.rich("field.metricsDeleted", { b: (said) => <b>{said}</b>, metrics: data.metrics.length ? data.metrics.map((m) => m.name).join(t("common.listSeparator")) : t("common.none") })}</Rich>
          </p>
          <div className="rp-sm">
            <b>{t("field.chartsAffected")}</b>
            {data.charts.length === 0 ? (
              t("field.noCharts")
            ) : (
              <ul style={{ margin: "6px 0", paddingLeft: 18 }}>
                {data.charts.map((c) => (
                  <li key={c.chart_uuid}>
                    {c.dashboard_name} · {c.title} <span className="rp-xs rp-muted">{t("field.chartOwner", { owner: c.owner_name, status: c.status === "published" ? t("dashboard.published") : t("common.draft") })}</span>
                  </li>
                ))}
              </ul>
            )}
          </div>
          {data.charts.length > 0 && (
            <Alert type="warning" showIcon message={t("field.ownersMustFix")} />
          )}
        </>
      )}
    </Modal>
  );
}

export function MetricsTab({ ds, manager, onChange }: { ds: Dataset; manager: boolean; onChange: OnChange }) {
  const { message, modal } = App.useApp();
  const [editing, setEditing] = useState<DatasetMetric | "new" | null>(null);
  const remove = (m: DatasetMetric) =>
    modal.confirm({
      title: t("common.confirmDelete", { name: m.name }),
      content: t("metric.deleteEffect"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          onChange(await api.del(`/datasets/${ds.dataset_uuid}/metrics/${m.metric_uuid}`, { version: ds.version }));
          message.success(t("common.deleted"));
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });
  return (
    <>
      {manager && (
        <ListToolbar
          extra={
            <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setEditing("new")}>
              {t("metric.new")}
            </Button>
          }
        />
      )}
      <DataTable<DatasetMetric>
        rowKey="metric_uuid"
        empty={t("metric.none")}
        dataSource={ds.metrics}
        columns={[
          {
            title: t("dataset.metric"),
            width: 180,
            render: (_, m) => (
              <span className="rp-row" style={{ gap: 6 }}>
                <FieldType kind="metric" />
                <b>{m.name}</b>
              </span>
            ),
          },
          { title: t("metric.dataType"), width: 90, render: (_, m) => <span className="rp-sm">{TYPE_TEXT[m.data_type]}</span> },
          {
            title: ds.source === "promql" ? "PromQL" : t("metric.expression"),
            render: (_, m) => (
              <>
                <span className="rp-mono rp-sm" style={{ whiteSpace: "pre-wrap", wordBreak: "break-word" }}>{m.display}</span>
                {m.error && (
                  <div className="rp-xs rp-warn-text">
                    <Icon name="warn" size={12} /> {t("metric.failed", { error: m.error })}
                  </div>
                )}
                {m.warnings.map((w) => (
                  <div key={w} className="rp-xs rp-muted">
                    <span className="rp-pill" data-tone="warn" style={{ fontSize: 11 }}>
                      {t("metric.warning")}
                    </span>{" "}
                    {w}
                  </div>
                ))}
              </>
            ),
          },
          { title: t("common.description"), render: (_, m) => <span className="rp-xs rp-muted">{m.description}</span> },
          {
            title: t("common.actions"),
            width: 120,
            render: (_, m) =>
              manager ? (
                <RowActions
                  items={[
                    { key: "edit", label: t("common.edit"), primary: true, onClick: () => setEditing(m) },
                    { key: "delete", label: t("common.delete"), danger: true, onClick: () => remove(m) },
                  ]}
                />
              ) : null,
          },
        ]}
      />
      {manager && editing !== null && ds.source === "promql" && (
        <PromqlMetricEditor ds={ds} metric={editing === "new" ? null : editing} onClose={() => setEditing(null)} onSaved={onChange} />
      )}
      {manager && editing !== null && ds.source === "table" && (
        <MetricEditor
          open
          ds={ds}
          metric={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={onChange}
        />
      )}
    </>
  );
}

export function PreviewTab({ ds }: { ds: Dataset }) {
  const { data, isLoading, refetch, isFetching } = useQuery({
    queryKey: ["ds-preview", ds.dataset_uuid, ds.version],
    queryFn: () => api.post("/query/preview", { dataset: ds.dataset_uuid }),
    enabled: ds.readable,
    retry: false,
  });
  if (!ds.readable)
    return (
      <div className="rp-panel" style={{ padding: 30 }}>
        <FailureView
          failure={{
            code: "NO_PERMISSION",
            message: t("dataset.privateNote", { name: ds.name }),
            details: {},
          }}
        />
      </div>
    );
  if (isLoading) return <Spin />;
  if (data && !data.ok)
    return (
      <div className="rp-panel" style={{ padding: 30 }}>
        <FailureView failure={data.failure} onRetry={() => void refetch()} retrying={isFetching} />
      </div>
    );
  const cols = data?.columns ?? [];
  const rows = data?.rows ?? [];
  return (
    <>
      <div className="rp-row" style={{ marginBottom: 10 }}>
        <span className="rp-xs rp-muted rp-grow">{t("dataset.first50")}</span>
        <Button size="small" icon={<Icon name="refresh" size={13} />} loading={isFetching} onClick={() => refetch()}>
          {t("common.refresh")}
        </Button>
      </div>
      <DataTable
        inset
        scroll={{ x: "max-content", y: 520 }}
        rowKey="__row"
        dataSource={rows.map((r, n) => ({ __row: n, ...Object.fromEntries(cols.map((c, i) => [c.key, r[i]])) }))}
        columns={cols.map((c) => ({
          title: (
            <span>
              {c.label}
              {c.key !== c.label && <div className="rp-xs rp-muted rp-mono" style={{ fontWeight: 400 }}>{c.key}</div>}
            </span>
          ),
          dataIndex: c.key,
          render: (v: unknown) => (v == null ? <span className="rp-muted">—</span> : String(v)),
        }))}
      />
    </>
  );
}

const UC_DATA_PERM = "/uc-ui/perm/data";

export function AccessTab({ ds, manager, onChange }: { ds: Dataset; manager: boolean; onChange: OnChange }) {
  const { message, modal } = App.useApp();
  const switchTo = (v: "public" | "private") =>
    modal.confirm({
      title: v === "public" ? t("dataset.makePublic") : t("dataset.makePrivate"),
      content: v === "public" ? t("dataset.publicEffect") : t("dataset.privateEffect"),
      okText: t("common.ok"),
      onOk: async () => {
        try {
          onChange(await api.put(`/datasets/${ds.dataset_uuid}/visibility`, { visibility: v, version: ds.version }));
          message.success(v === "public" ? t("dataset.nowPublic") : t("dataset.nowPrivate"));
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });
  return (
    <div style={{ maxWidth: 640 }}>
      {!ds.readable && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 16 }}
          message={t("dataset.noAccessAsk", { more: ds.owner_name ? t("dataset.askOwner", { name: ds.owner_name }) : "" })}
        />
      )}
      <Radio.Group
        value={ds.visibility}
        disabled={!manager}
        onChange={(e) => switchTo(e.target.value)}
        style={{ display: "flex", flexDirection: "column", gap: 14 }}
      >
        <Radio value="public">
          <b>{t("dataset.public")}</b>
          <div className="rp-xs rp-muted">{t("dataset.publicNote")}</div>
        </Radio>
        <Radio value="private">
          <b>{t("dataset.private")}</b>
          <div className="rp-xs rp-muted">{t("dataset.privateNoteShort")}</div>
        </Radio>
      </Radio.Group>
      {ds.visibility === "private" && manager && (
        <a href={UC_DATA_PERM} target="_blank" rel="noreferrer" className="rp-row rp-sm" style={{ marginTop: 18, gap: 4 }}>
          {t("dataset.manageGrants")}
          <Icon name="right" size={13} />
        </a>
      )}
    </div>
  );
}

export function UsageTab({ ds }: { ds: Dataset }) {
  const paging = usePaging();
  const { data, isLoading, error, refetch } = useUsage(ds.dataset_uuid, paging.page);
  return (
    <DataTable
      rowKey="chart_uuid"
      loading={isLoading}
      error={error}
      onRetry={() => void refetch()}
      empty={t("dataset.noCharts")}
      pagination={paging.pagination(data?.total)}
      dataSource={data?.items}
      columns={[
        { title: t("dataset.chart"), dataIndex: "title" },
        {
          title: t("dashboard.one"),
          render: (_, u) =>
            u.dashboard_uuid ? <Link href={`/dashboards/${u.dashboard_uuid}`}>{u.dashboard_name}</Link> : <span className="rp-muted">{u.dashboard_name}</span>,
        },
        { title: t("dashboard.owner"), dataIndex: "owner_name", width: 120 },
        {
          title: t("common.status"),
          width: 90,
          render: (_, u) => (
            <span className="rp-pill" data-tone={u.status === "published" ? "ok" : undefined}>
              {u.status === "published" ? t("dashboard.published") : t("common.draft")}
            </span>
          ),
        },
      ]}
    />
  );
}
