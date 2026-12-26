"use client";

import { DataTable, Icon, ListToolbar, NameCell, PageHead, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Button, Select, Tag, Tooltip } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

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
        title="数据集"
        extra={
          me?.manager && (
            <Button type="primary" icon={<Icon name="plus" />} onClick={() => setCreating(true)}>
              新建数据集
            </Button>
          )
        }
      />
      <ListToolbar>
        <SearchInput value={typed} onChange={setTyped} placeholder="搜索名称、描述、表名" />
        <Select
          allowClear
          showSearch
          optionFilterProp="label"
          placeholder="全部数据源"
          style={{ width: 180 }}
          value={conn}
          onChange={setConn}
          options={summary.data?.connections.map((c) => ({ value: c.conn_uuid, label: c.name }))}
        />
        <Select
          allowClear
          placeholder="全部可见范围"
          style={{ width: 150 }}
          value={access}
          onChange={setAccess}
          options={[
            { value: "public", label: "公开" },
            { value: "private", label: "私有" },
            { value: "readable", label: "我可查看" },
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
        empty={summary.data?.total ? "没有符合条件的数据集" : "暂无数据集"}
        onOpen={(d) => router.push(`/datasets/${d.dataset_uuid}`)}
        columns={[
          {
            title: "数据集",
            minWidth: 240,
            render: (_, d) => (
              <NameCell
                name={d.name}
                sub={d.description || undefined}
                tags={
                  <>
                    {d.preset && <Tag>系统预置</Tag>}
                    {d.drifted && (
                      <Tag color="warning" title="数据表结构已变更">
                        字段变更
                      </Tag>
                    )}
                  </>
                }
              />
            ),
          },
          {
            title: "数据源",
            width: 260,
            render: (_, d) => <NameCell mono name={d.conn_name} sub={d.source === "promql" ? "PromQL" : d.table} />,
          },
          {
            title: "可见范围",
            width: 110,
            render: (_, d) =>
              d.visibility === "public" ? (
                <Tag color="success">公开</Tag>
              ) : (
                <Tooltip title={d.readable ? undefined : "无查看权限"}>
                  <Tag icon={d.readable ? undefined : <Icon name="lock" size={11} style={{ marginRight: 3 }} />}>私有</Tag>
                </Tooltip>
              ),
          },
          {
            title: "更新时间",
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
