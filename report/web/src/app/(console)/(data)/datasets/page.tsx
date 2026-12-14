"use client";

/** 数据集列表：能搜，按分析库、权限筛；新建只有报表管理员能做。 */
import { Button, Empty, Input, Select, Table, Tooltip } from "antd";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { Icon } from "@/components/Icon";
import { NewDatasetWizard } from "@/components/NewDatasetWizard";
import { relTime } from "@/lib/format";
import { useDatasets, useMe } from "@/lib/hooks";
import type { DatasetBrief } from "@/lib/types";

export default function DatasetsPage() {
  const { data: me } = useMe();
  const { data = [], isLoading } = useDatasets();
  const router = useRouter();
  const [q, setQ] = useState("");
  const [conn, setConn] = useState<string>();
  const [vis, setVis] = useState<string>();
  const [creating, setCreating] = useState(false);
  const conns = useMemo(() => [...new Map(data.map((d) => [d.conn_uuid, d.conn_name ?? d.conn_uuid])).entries()], [data]);
  const shown = data.filter(
    (d) =>
      (!q || `${d.name} ${d.description ?? ""} ${d.table}`.toLowerCase().includes(q.toLowerCase())) &&
      (!conn || d.conn_uuid === conn) &&
      (!vis || (vis === "readable" ? d.readable : d.visibility === vis)),
  );
  return (
    <div className="rp-page">
      <div className="rp-page-head">
        <h1 className="rp-grow">数据集</h1>
        {me?.manager && (
          <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setCreating(true)}>
            新建数据集
          </Button>
        )}
      </div>
      <div className="rp-row" style={{ marginBottom: 12 }}>
        <Input
          allowClear
          prefix={<Icon name="search" size={14} />}
          placeholder="搜索名称、描述、表名"
          style={{ width: 280 }}
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <Select allowClear placeholder="分析库" style={{ width: 180 }} value={conn} onChange={setConn} options={conns.map(([v, l]) => ({ value: v, label: l }))} />
        <Select
          allowClear
          placeholder="权限"
          style={{ width: 140 }}
          value={vis}
          onChange={setVis}
          options={[
            { value: "public", label: "公开" },
            { value: "private", label: "私有" },
            { value: "readable", label: "我可查看" },
          ]}
        />
      </div>
      <Table<DatasetBrief>
        rowKey="dataset_uuid"
        loading={isLoading}
        dataSource={shown}
        pagination={shown.length > 20 ? { pageSize: 20, size: "small" } : false}
        locale={{ emptyText: <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={data.length ? "没有匹配的数据集" : "还没有数据集"} /> }}
        onRow={(d) => ({ onClick: () => router.push(`/datasets/${d.dataset_uuid}`), style: { cursor: "pointer" } })}
        columns={[
          {
            title: "名称",
            render: (_, d) => (
              <div>
                <span className="rp-row" style={{ gap: 8 }}>
                  <b style={{ fontWeight: 600 }}>{d.name}</b>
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
                {d.conn_name} <span className="rp-muted">/</span> <span className="rp-mono rp-xs">{d.table}</span>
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
            sorter: (a, b) => a.updated_at.localeCompare(b.updated_at),
            render: (t: string) => <span title={t}>{relTime(t)}</span>,
          },
        ]}
      />
      <NewDatasetWizard open={creating} onClose={() => setCreating(false)} />
    </div>
  );
}
