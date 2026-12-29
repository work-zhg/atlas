"use client";

import { usePathParams } from "@atlas/site";
import { ErrorBox, errorText, Icon, PageHead, RowActions, useDebounced } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Empty, Input, Modal, Result, Select, Spin, Tabs } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState } from "react";

import { t } from "@/i18n";
import { AccessTab, FieldsTab, MetricsTab, PreviewTab, UsageTab } from "@/components/DatasetTabs";
import { api } from "@/lib/api";
import { relTime } from "@/lib/format";
import { useDashboards, useDataset, useMe } from "@/lib/hooks";
import type { DashboardBrief, Dataset } from "@/lib/types";

export default function DatasetPage() {
  const { id } = usePathParams("/datasets/[id]");
  const { data: me } = useMe();
  const { data: ds, error, isLoading } = useDataset(id);
  const qc = useQueryClient();
  const router = useRouter();
  const { message, modal } = App.useApp();
  const [tab, setTab] = useState("fields");
  const [using, setUsing] = useState(false);
  const [editing, setEditing] = useState(false);
  const checked = useRef<string | null>(null);
  const manager = !!me?.manager && !ds?.preset;

  const apply = (d: Dataset) => {
    qc.setQueryData(["dataset", id], d);
    void qc.invalidateQueries({ queryKey: ["datasets"] });
  };

  useEffect(() => {
    if (!manager || ds?.source !== "table" || checked.current === id) return;
    checked.current = id;
    api
      .post(`/datasets/${id}/check`)
      .then(apply)
      .catch(() => undefined);
  }, [manager, ds, id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (isLoading) return <Spin style={{ margin: 40 }} />;
  if (error instanceof ApiError && error.status === 404)
    return <Result status="404" title={t("dataset.missing")} extra={<Link href="/datasets">{t("dataset.backToList")}</Link>} />;
  if (!ds) return <ErrorBox error={error} />;

  const missing = ds.schema.missing;
  const added = ds.schema.added;
  const affected = ds.metrics.filter((m) => m.cols.some((c) => missing.includes(c)) || m.error);

  const remove = () =>
    modal.confirm({
      title: t("common.confirmDelete", { name: ds.name }),
      content: t("dataset.deleteEffect"),
      okText: t("common.delete"),
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await api.del(`/datasets/${id}`);
          await qc.invalidateQueries({ queryKey: ["datasets"] });
          message.success(t("common.deleted"));
          router.push("/datasets");
        } catch (e) {
          message.error(errorText(e));
          if (e instanceof ApiError && e.code === "DATASET_IN_USE") setTab("usage");
        }
      },
    });

  return (
    <>
      <PageHead
        back="/datasets"
        title={ds.name}
        tags={
          <>
            <span className="rp-pill" data-tone={ds.visibility === "public" ? "ok" : undefined}>
              {ds.visibility === "public" ? t("dataset.public") : t("dataset.private")}
            </span>
            {ds.preset && <span className="rp-pill">{t("dataset.preset")}</span>}
            {ds.drifted && (
              <span className="rp-pill" data-tone="warn">
                <Icon name="warn" size={11} />
                {t("dataset.changed")}
              </span>
            )}
            {!ds.readable && (
              <span className="rp-pill">
                <Icon name="lock" size={11} />
                {t("dataset.noAccess")}
              </span>
            )}
          </>
        }
        sub={
          <>
            {ds.description && <div>{ds.description}</div>}
            <div className="rp-xs rp-row" style={{ gap: 6 }}>
              <Icon name="db" size={12} />
              {me?.manager ? <Link href={`/connections?conn=${ds.conn_uuid}`}>{ds.conn_name}</Link> : ds.conn_name}
              <span>/</span>
              <span className="rp-mono">{ds.source === "promql" ? "PromQL" : ds.table}</span>
              {ds.owner_name && !ds.preset && <>· {ds.owner_name}</>}
              <span>{t("dataset.updatedAt", { time: relTime(ds.updated_at) })}</span>
            </div>
          </>
        }
        extra={
          <>
            <RowActions
              items={[
                manager && { key: "edit", label: t("dataset.editNameDescription"), onClick: () => setEditing(true) },
                manager && { key: "del", label: t("common.delete"), danger: true, onClick: remove },
              ]}
            />
            {ds.readable && (
              <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setUsing(true)}>
                {t("chart.new")}
              </Button>
            )}
          </>
        }
      />
      {(missing.length > 0 || (manager && added.length > 0)) && (
        <div className="rp-banner" role="alert">
          <Icon name="warn" size={16} style={{ marginTop: 2 }} />
          <div className="rp-grow">
            <b>{t("dataset.tableChanged")}</b>
            {missing.length > 0 && (
              <>
                {t("dataset.fieldsMissing", { names: missing.map((c) => ds.fields.find((f) => f.code === c)?.label ?? c).join(t("common.listSeparator")) })}
                {affected.length > 0 && <>{t("dataset.metricsAffected", { names: affected.map((m) => m.name).join(t("common.listSeparator")) })}</>}
              </>
            )}
            {added.length > 0 && <>{t("dataset.fieldsAdded", { separator: missing.length > 0 ? t("common.clauseSeparator") : t("dataset.colon"), names: added.join(t("common.listSeparator")) })}</>}
          </div>
          {manager && tab !== "fields" && (
            <Button size="small" onClick={() => setTab("fields")}>
              {t("common.view")}
            </Button>
          )}
        </div>
      )}
      <Tabs
        activeKey={tab}
        onChange={setTab}
        items={[
          { key: "fields", label: t("dataset.fields"), children: <FieldsTab ds={ds} manager={manager} onChange={apply} /> },
          { key: "metrics", label: t("dataset.metrics"), children: <MetricsTab ds={ds} manager={manager} onChange={apply} /> },
          { key: "preview", label: t("dataset.preview"), children: tab === "preview" ? <PreviewTab ds={ds} /> : null },
          { key: "access", label: t("common.visibility"), children: <AccessTab ds={ds} manager={manager} onChange={apply} /> },
          { key: "usage", label: t("dataset.usage"), children: <UsageTab ds={ds} /> },
        ]}
      />
      <UseItModal open={using} dataset={ds} onClose={() => setUsing(false)} />
      <EditInfoModal open={editing} ds={ds} onClose={() => setEditing(false)} onChange={apply} />
    </>
  );
}

function UseItModal({ open, dataset, onClose }: { open: boolean; dataset: Dataset; onClose: () => void }) {
  const router = useRouter();
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), 300);
  const { data, isLoading, isFetching } = useDashboards({ editable: true, q, sort: "updated", size: 50 }, open);
  const found = data?.items ?? [];
  const [picked, setPicked] = useState<DashboardBrief>();
  const board = picked ?? (q ? undefined : (found.find((d) => d.mine) ?? found[0]));
  const options = board && !found.some((d) => d.dashboard_uuid === board.dashboard_uuid) ? [board, ...found] : found;
  return (
    <Modal
      title={t("chart.new")}
      open={open}
      onCancel={onClose}
      okText={t("text.next")}
      okButtonProps={{ disabled: !board }}
      onOk={() => board && router.push(`/editor/${board.dashboard_uuid}/new?dataset=${dataset.dataset_uuid}`)}
      destroyOnHidden
    >
      {isLoading ? (
        <Spin />
      ) : options.length === 0 && !typed ? (
        <Empty description={t("dashboard.noneEditable")}>
          <Link href="/dashboards">{t("dashboard.new")}</Link>
        </Empty>
      ) : (
        <>
          <div className="rp-sm" style={{ marginBottom: 8 }}>{t("dashboard.addTo")}</div>
          <Select
            style={{ width: "100%" }}
            value={board?.dashboard_uuid}
            onChange={(id: string) => {
              setPicked(options.find((d) => d.dashboard_uuid === id));
              setTyped("");
            }}
            showSearch
            filterOption={false}
            onSearch={setTyped}
            loading={isFetching}
            notFoundContent={t("dashboard.noMatch")}
            options={options.map((d) => ({ value: d.dashboard_uuid, label: `${d.name}${d.status === "draft" ? t("dashboard.draftMark") : ""}` }))}
          />
        </>
      )}
    </Modal>
  );
}

function EditInfoModal({ open, ds, onClose, onChange }: { open: boolean; ds: Dataset; onClose: () => void; onChange: (d: Dataset) => void }) {
  const { message } = App.useApp();
  const [name, setName] = useState(ds.name);
  const [desc, setDesc] = useState(ds.description ?? "");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    if (open) {
      setName(ds.name);
      setDesc(ds.description ?? "");
    }
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps
  const save = async () => {
    setBusy(true);
    try {
      onChange(
        await api.put(`/datasets/${ds.dataset_uuid}`, {
          name,
          description: desc || null,
          time_field: ds.time_field,
          time_grain: ds.time_grain,
          version: ds.version,
        }),
      );
      message.success(t("common.saved"));
      onClose();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal title={t("dataset.editNameDescription")} open={open} onCancel={onClose} onOk={save} okButtonProps={{ loading: busy, disabled: !name.trim() }} destroyOnHidden>
      <div className="rp-sm" style={{ marginBottom: 4 }}>{t("common.name")}</div>
      <Input value={name} maxLength={100} onChange={(e) => setName(e.target.value)} style={{ marginBottom: 12 }} />
      <div className="rp-sm" style={{ marginBottom: 4 }}>{t("common.description")}</div>
      <Input.TextArea rows={3} value={desc} maxLength={1000} onChange={(e) => setDesc(e.target.value)} />
    </Modal>
  );
}
