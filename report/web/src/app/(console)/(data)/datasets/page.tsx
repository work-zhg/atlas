"use client";

/** 数据集列表：能搜，按分析库、权限筛；新建只有报表管理员能做。 */
import { DataTable, Icon, ListToolbar, PageHead, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Button, Select, Tooltip } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { NewDatasetWizard } from "@/components/NewDatasetWizard";
import { relTime } from "@/lib/format";
import { useDatasets, useDatasetSummary, useMe } from "@/lib/hooks";
import type { DatasetBrief, Visibility } from "@/lib/types";

/** 按权限筛：公开、私有是数据集自己的设置，「我可查看」看我有没有权限 */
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
    <div className="rp-page">
      <PageHead
        title="数据集"
        sub="一张表（或指标库的几句 PromQL）加上字段含义和指标口径，图表都从数据集取数。每个人都能看到有哪些数据集，能不能看到数据看权限"
        extra={
          me?.manager && (
            <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setCreating(true)}>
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
          placeholder="分析库"
          style={{ width: 180 }}
          value={conn}
          onChange={setConn}
          options={summary.data?.connections.map((c) => ({ value: c.conn_uuid, label: c.name }))}
        />
        <Select
          allowClear
          placeholder="权限"
          style={{ width: 140 }}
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
        empty={summary.data?.total ? "没有匹配的数据集" : "还没有数据集。由报表管理员从分析库新建"}
        onOpen={(d) => router.push(`/datasets/${d.dataset_uuid}`)}
        columns={[
          {
            title: "名称",
            render: (_, d) => (
              <div>
                <span className="rp-row" style={{ gap: 8 }}>
                  <b style={{ fontWeight: 600 }}>{d.name}</b>
                  {d.preset && <span className="rp-pill">系统预置</span>}
                  {d.drifted && (
                    <Tooltip title="表结构有变化">
                      <span className="rp-pill" data-tone="warn">
                        <Icon name="warn" size={11} />
                        字段已变
                      </span>
                    </Tooltip>
                  )}
                </span>
                {d.description && <div className="rp-xs rp-muted rp-ellipsis">{d.description}</div>}
              </div>
            ),
          },
          {
            title: "来源",
            width: 260,
            render: (_, d) => (
              <span className="rp-sm">
                {d.conn_name} <span className="rp-muted">/</span> <span className="rp-mono rp-xs">{d.source === "promql" ? "PromQL" : d.table}</span>
              </span>
            ),
          },
          { title: "字段", dataIndex: "fields", width: 70, align: "right" },
          { title: "指标", dataIndex: "metrics", width: 70, align: "right" },
          {
            title: "权限",
            width: 100,
            render: (_, d) =>
              d.visibility === "public" ? (
                <span className="rp-pill" data-tone="ok">公开</span>
              ) : (
                <Tooltip title={d.readable ? "你有查看权限" : "你没有查看权限"}>
                  <span className="rp-pill">
                    {!d.readable && <Icon name="lock" size={11} />}
                    私有
                  </span>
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
    </div>
  );
}
