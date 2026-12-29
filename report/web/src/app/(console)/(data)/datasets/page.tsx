"use client";

import { DataTable, Icon, ListToolbar, NameCell, PageHead, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Button, Select, Tag, Tooltip } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { NewDatasetWizard } from "@/components/NewDatasetWizard";
import { relTime } from "@/lib/format";
import { useDatasets, useDatasetSummary, useMe } from "@/lib/hooks";
import type { DatasetBrief, Visibility } from "@/lib/types";

type Access = Visibility | "readable";

export default function DatasetsPage() {
  const { data: me } = useMe();
  const router = useRouter();
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), 300);
  const [conn, setConn] = useState<string>();
  const [access, setAccess] = useState<Access>();
  const [creating, setCreating] = useState(false);
  const paging = usePaging(JSON.stringify([conn, access, q]));
  const summary = useDatasetSummary();
  const list = useDatasets({
    conn,
    q,
    visibility: access === "readable" ? undefined : access,
    readable: access === "readable" ? "yes" : undefined,
    sort: "updated",
    page: paging.page,
  });
  return (
    <>
      <PageHead
        title={t("dataset.title")}
        extra={
          me?.manager && (
            <Button type="primary" icon={<Icon name="plus" />} onClick={() => setCreating(true)}>
              {t("dataset.new")}
            </Button>
          )
        }
      />
      <ListToolbar>
        <SearchInput value={typed} onChange={setTyped} placeholder={t("dataset.search")} />
        <Select
          allowClear
          showSearch
          optionFilterProp="label"
          placeholder={t("source.all")}
          style={{ width: 180 }}
          value={conn}
          onChange={setConn}
          options={summary.data?.connections.map((c) => ({ value: c.conn_uuid, label: c.name }))}
        />
        <Select
          allowClear
          placeholder={t("dataset.allVisibility")}
          style={{ width: 150 }}
          value={access}
          onChange={setAccess}
          options={[
            { value: "public", label: t("dataset.public") },
            { value: "private", label: t("dataset.private") },
            { value: "readable", label: t("dataset.viewable") },
          ]}
        />
      </ListToolbar>
      <DataTable<DatasetBrief>
        rowKey="dataset_uuid"
        loading={list.isLoading}
        error={list.error}
        onRetry={() => void list.refetch()}
        dataSource={list.data?.items}
        pagination={paging.pagination(list.data?.total)}
        empty={summary.data?.total ? t("dataset.noMatch") : t("dataset.none")}
        onOpen={(d) => router.push(`/datasets/${d.dataset_uuid}`)}
        columns={[
          {
            title: t("dataset.one"),
            minWidth: 240,
            render: (_, d) => (
              <NameCell
                name={d.name}
                sub={d.description || undefined}
                tags={
                  <>
                    {d.preset && <Tag>{t("dataset.preset")}</Tag>}
                    {d.drifted && (
                      <Tag color="warning" title={t("dataset.tableChanged")}>
                        {t("dataset.changed")}
                      </Tag>
                    )}
                  </>
                }
              />
            ),
          },
          {
            title: t("source.one"),
            width: 260,
            render: (_, d) => <NameCell mono name={d.conn_name} sub={d.source === "promql" ? "PromQL" : d.table} />,
          },
          {
            title: t("common.visibility"),
            width: 110,
            render: (_, d) =>
              d.visibility === "public" ? (
                <Tag color="success">{t("dataset.public")}</Tag>
              ) : (
                <Tooltip title={d.readable ? undefined : t("dataset.noAccess")}>
                  <Tag icon={d.readable ? undefined : <Icon name="lock" size={11} style={{ marginRight: 3 }} />}>{t("dataset.private")}</Tag>
                </Tooltip>
              ),
          },
          {
            title: t("common.updatedAt"),
            dataIndex: "updated_at",
            width: 120,
            render: (t: string) => <span title={t}>{relTime(t)}</span>,
          },
        ]}
      />
      <NewDatasetWizard open={creating} onClose={() => setCreating(false)} />
    </>
  );
}
