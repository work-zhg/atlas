"use client";

import { UC_UI_BASE } from "@atlas/shell-ui";
import { DataTable, date, EmptyState, ErrorBox, Icon, LOCAL_PAGING, PageHead } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { Alert, Button, Result, Select, Spin, Tabs, Tag } from "antd";
import { useState } from "react";

import { type Cell, type DataView, type ViewColumn, useCompanies, useView, useViewRows } from "./api";
import { cellText } from "./cell";
import { t } from "./i18n";
import { KIND, TYPE } from "./labels";
import styles from "./query.module.css";
import { ColumnTitle } from "./ResultPane";
import type { CreateFromView } from "./ViewsPage";
import { refusal } from "./ViewsPage";
import { isLocked, lastDays, TENANT_COLUMN } from "./views";

const LIST = "/views";
const DAYS_SHOWN = 14;

export interface ViewPageProps {
  endpoint: string;
  name: string;
  platform: boolean;
  create: CreateFromView;
}

export function ViewPage({ endpoint, name, platform, create }: ViewPageProps) {
  const { data: view, error, isLoadingError, refetch } = useView(endpoint, name);
  if (error instanceof ApiError && error.status === 404) {
    return (
      <>
        <PageHead back={LIST} title={t("view.list")} />
        <Result status="404" title={t("view.missing")} />
      </>
    );
  }
  if (isLoadingError) {
    return (
      <>
        <PageHead back={LIST} title={t("view.list")} />
        <ErrorBox error={error} onRetry={() => void refetch()} />
      </>
    );
  }
  if (!view) return <Spin style={{ display: "block", marginTop: 120 }} />;
  const hint = refusal(view) ?? create.hint;
  return (
    <>
      <PageHead
        back={LIST}
        title={view.title}
        tags={platform && <Tag>{KIND[view.kind]}</Tag>}
        sub={<span className={styles.code}>{view.name}</span>}
        extra={
          <>
            {view.level === "OWNER" && <Button href={`${UC_UI_BASE}/perm/data?type=DataView&q=${encodeURIComponent(view.name)}`}>{t("view.manageAccess")}</Button>}
            <Button type="primary" disabled={!!hint} title={hint} onClick={() => create.run(view.name)}>
              {create.label}
            </Button>
          </>
        }
      />
      <Tabs
        items={[
          { key: "data", label: t("view.data"), children: view.readable ? <Data endpoint={endpoint} view={view} /> : <Denied view={view} /> },
          { key: "fields", label: t("field.list"), children: <Fields view={view} /> },
        ]}
      />
    </>
  );
}

function Denied({ view }: { view: DataView }) {
  return <Result status="403" title={t("view.noDataAccess")} subTitle={view.owners.length ? t("view.askOwners", { owners: view.owners.join(t("common.listSeparator")) }) : t("view.askAdmin")} />;
}

function Data({ endpoint, view }: { endpoint: string; view: DataView }) {
  const days = view.data_until ? lastDays(view.data_until, DAYS_SHOWN) : [];
  const [picked, setPicked] = useState<string>();
  const [company, setCompany] = useState("");
  const day = picked ?? days[0];
  const everyone = view.kind === "platform";
  const { data, error, isLoading, isFetching, refetch } = useViewRows(endpoint, view.name, day ? { day, company } : null);
  const companies = useCompanies(endpoint, view.name, everyone);
  if (!day) return <EmptyState>{t("view.noDataYet")}</EmptyState>;

  const columns = view.columns.flatMap((column) => {
    const at = data ? data.columns.indexOf(column.name) : -1;
    return at < 0 && data ? [] : [{ column, at }];
  });

  return (
    <>
      {view.late && <Alert className={styles.notice} type="warning" showIcon message={t("view.lateUntil", { at: date(view.data_until) })} />}
      <div className={styles.where}>
        <span className={styles.keyword}>WHERE</span>
        {everyone ? (
          <>
            <span className={styles.code}>{TENANT_COLUMN} =</span>
            <Select
              showSearch
              optionFilterProp="label"
              value={company}
              onChange={setCompany}
              loading={companies.isFetching}
              aria-label={t("common.organization")}
              popupMatchSelectWidth={false}
              style={{ minWidth: 160 }}
              options={[{ value: "", label: t("view.everyCompany") }, ...(companies.data?.data.map((c) => ({ value: c.tenant_uuid, label: c.name })) ?? [])]}
            />
          </>
        ) : (
          <span className={styles.locked} title={t("view.addedBySystem")}>
            <Icon name="lock" size={13} />
            {t("view.thisCompany", { column: TENANT_COLUMN })}
          </span>
        )}
        <span className={styles.keyword}>AND</span>
        <span className={styles.code}>{view.date_column} =</span>
        <Select value={day} onChange={setPicked} aria-label={t("view.day")} popupMatchSelectWidth={false} options={days.map((value) => ({ value, label: value }))} />
        <span className={styles.summary}>{t("view.rowsMost", { count: ROWS_MOST })}</span>
      </div>
      <DataTable<Row>
        rowKey="at"
        className={styles.raw}
        dataSource={data?.data.map((cells, at) => ({ at, cells }))}
        loading={isLoading || isFetching}
        error={error}
        onRetry={() => void refetch()}
        empty={t("list.empty")}
        pagination={LOCAL_PAGING}
        scroll={{ x: "max-content" }}
        columns={columns.map(({ column, at }) => ({
          title: <ColumnTitle column={column} />,
          key: column.name,
          align: column.type === "number" ? "right" : undefined,
          render: (_, row) => cellText(column.name, row.cells[at] ?? null),
        }))}
      />
    </>
  );
}

interface Row {
  at: number;
  cells: Cell[];
}

const ROWS_MOST = 100;

function Fields({ view }: { view: DataView }) {
  return (
    <DataTable<ViewColumn>
      rowKey="name"
      dataSource={view.columns}
      pagination={false}
      columns={[
        {
          title: t("field.one"),
          minWidth: 200,
          render: (_, c) => (
            <>
              <span className={styles.code}>{c.name}</span> {isLocked(view, c.name) && <Tag color="processing">{t("field.filtered")}</Tag>}
            </>
          ),
        },
        { title: t("common.name"), dataIndex: "title" },
        { title: t("common.type"), width: 120, render: (_, c) => TYPE[c.type] },
        { title: t("field.unit"), width: 120, render: (_, c) => c.unit || "—" },
      ]}
    />
  );
}
