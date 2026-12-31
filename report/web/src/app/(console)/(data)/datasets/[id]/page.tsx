"use client";

import { usePathParams } from "@atlas/site";
import { DataTable, LOCAL_PAGING, PageHead, RowActions } from "@atlas/ui";
import { cellText, ColumnTitle } from "@atlas/views-ui";
import { Button, Spin, Tabs, Tag } from "antd";
import { useRouter } from "next/navigation";

import { FailureView } from "@/components/common";
import styles from "@/components/data.module.css";
import { sourceText, VisibilityTag } from "@/components/DatasetTag";
import { DatasetUnavailable } from "@/components/DatasetUnavailable";
import { useDatasetActions } from "@/components/useDatasetActions";
import { t } from "@/i18n";
import { formatValue, typeFormat } from "@/lib/format";
import { useDataset, useDatasetRows } from "@/lib/hooks";
import type { Dataset, FieldKind } from "@/lib/types";

const KIND: Record<FieldKind, string> = { time: t("common.time"), dimension: t("field.text"), number: t("field.number") };

export default function DatasetPage() {
  const { id } = usePathParams("/datasets/[id]");
  const router = useRouter();
  const { data: ds, error, refetch } = useDataset(id);
  const actions = useDatasetActions(() => router.push("/datasets"));
  if (error && !ds) return <DatasetUnavailable error={error} onRetry={() => void refetch()} />;
  if (!ds) return <Spin style={{ display: "block", marginTop: 120 }} />;
  const more = actions(ds).filter(Boolean);
  return (
    <>
      <PageHead
        back="/datasets"
        title={ds.name}
        tags={
          <>
            <VisibilityTag {...ds} />
            {ds.preset && <Tag>{t("common.builtIn")}</Tag>}
            <span className={styles.sub}>{sourceText(ds)}</span>
          </>
        }
        sub={ds.description}
        extra={
          <>
            <Button disabled={!!ds.locked} title={ds.locked ?? undefined} onClick={() => router.push(`/datasets/${id}/edit`)}>
              {t("common.edit")}
            </Button>
            {more.length > 0 && <RowActions items={more} />}
          </>
        }
      />
      <Tabs
        items={[
          { key: "data", label: t("dataset.data"), children: <Rows ds={ds} /> },
          ...(ds.promql ? [] : [{ key: "fields", label: t("dataset.fields"), children: <Fields ds={ds} /> }]),
          { key: "metrics", label: t("dataset.metrics"), children: <Metrics ds={ds} /> },
        ]}
      />
    </>
  );
}

function Rows({ ds }: { ds: Dataset }) {
  const { data, error, isLoading, isFetching, refetch } = useDatasetRows(ds.dataset_uuid, ds.version);
  const retry = () => void refetch();
  if (data && !data.ok) return <FailureView failure={data.failure} onRetry={retry} retrying={isFetching} />;
  if (ds.promql) {
    return (
      <DataTable
        rowKey="at"
        dataSource={data?.current.map((one, at) => ({ ...one, at }))}
        loading={isLoading}
        error={error}
        onRetry={retry}
        empty={t("chart.noData")}
        pagination={LOCAL_PAGING}
        columns={[
          { title: t("metric.object"), minWidth: 200, render: (_, one) => one.object || "—" },
          { title: t("dataset.metric"), minWidth: 160, dataIndex: "metric" },
          { title: t("metric.now"), width: 180, align: "right", render: (_, one) => formatValue(one.value, typeFormat(one.data_type, one.unit)) },
        ]}
      />
    );
  }
  return (
    <DataTable
      rowKey="at"
      className={styles.raw}
      dataSource={data?.rows.map((cells, at) => ({ at, cells }))}
      loading={isLoading}
      error={error}
      onRetry={retry}
      empty={t("chart.noData")}
      pagination={LOCAL_PAGING}
      scroll={{ x: "max-content" }}
      columns={(data?.columns ?? []).map((c, i) => ({
        key: c.name,
        title: <ColumnTitle column={{ ...c, title: ds.fields.find((f) => f.code === c.name)?.label ?? c.title }} />,
        align: c.type === "number" ? ("right" as const) : undefined,
        render: (_: unknown, row: { cells: (string | number | null)[] }) => cellText(c.name, row.cells[i] ?? null),
      }))}
    />
  );
}

function Fields({ ds }: { ds: Dataset }) {
  return (
    <DataTable
      rowKey="code"
      dataSource={ds.fields}
      empty={t("field.none")}
      pagination={LOCAL_PAGING}
      columns={[
        { title: t("common.name"), minWidth: 160, render: (_, f) => <b>{f.label}</b> },
        { title: t("dataset.field"), minWidth: 160, render: (_, f) => <span className={styles.code}>{f.code}</span> },
        { title: t("common.type"), width: 120, render: (_, f) => (/^date(v2)?$/i.test(f.db_type) ? t("field.date") : KIND[f.kind]) },
      ]}
    />
  );
}

function Metrics({ ds }: { ds: Dataset }) {
  return (
    <DataTable
      rowKey="metric_uuid"
      dataSource={ds.metrics}
      empty={t("metric.none")}
      columns={[
        { title: t("dataset.metric"), minWidth: 160, render: (_, m) => <b>{m.name}</b> },
        { title: t("field.unit"), width: 100, render: (_, m) => m.unit || "—" },
        {
          title: ds.promql ? t("query.title") : t("metric.expression"),
          minWidth: 280,
          render: (_, m) => (
            <>
              <div className={`${styles.code} ${styles.written}`}>{m.expr}</div>
              {m.error && <div className={styles.bad}>{m.error}</div>}
            </>
          ),
        },
      ]}
    />
  );
}
