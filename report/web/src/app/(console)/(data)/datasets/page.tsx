"use client";

/**
 * 数据集列表：谁都能看到有哪些数据集、每个字段和指标是什么（方便知道该申请什么），看不到的是数据。
 * 能搜、按分析库和谁能看筛；新建只有报表管理员能做。
 */
import { Button, Empty, Input, Pagination, Select, Spin } from "antd";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { Icon } from "@/components/Icon";
import { NewDatasetWizard } from "@/components/NewDatasetWizard";
import { timeAgo } from "@/lib/format";
import { useDatasets, useMe } from "@/lib/hooks";

const PAGE = 20;

export default function DatasetsPage() {
  const { data: me } = useMe();
  const { data = [], isLoading } = useDatasets();
  const router = useRouter();
  const [q, setQ] = useState("");
  const [conn, setConn] = useState<string>("all");
  const [vis, setVis] = useState<string>("all");
  const [page, setPage] = useState(1);
  const [creating, setCreating] = useState(false);
  const conns = useMemo(() => [...new Map(data.map((d) => [d.conn_uuid, d.conn_name ?? d.conn_uuid])).entries()], [data]);
  const shown = data.filter(
    (d) =>
      (!q || `${d.name} ${d.description ?? ""} ${d.table}`.toLowerCase().includes(q.toLowerCase())) &&
      (conn === "all" || d.conn_uuid === conn) &&
      (vis === "all" || (vis === "readable" ? d.readable : d.visibility === vis)),
  );
  return (
    <div className="rp-page">
      <div className="rp-page-head">
        <div className="rp-grow">
          <h1>数据集</h1>
          <div className="sub">分析库里的一张表 + 字段含义 + 指标口径 + 谁能看。图表只能从数据集取数。</div>
        </div>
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
          placeholder="搜名称、说明、表名"
          style={{ width: 280 }}
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setPage(1);
          }}
        />
        <Select
          style={{ width: 180 }}
          value={conn}
          onChange={(v) => {
            setConn(v);
            setPage(1);
          }}
          options={[{ value: "all", label: "全部分析库" }, ...conns.map(([v, l]) => ({ value: v, label: l }))]}
        />
        <Select
          style={{ width: 150 }}
          value={vis}
          onChange={(v) => {
            setVis(v);
            setPage(1);
          }}
          options={[
            { value: "all", label: "谁能看：全部" },
            { value: "public", label: "公开" },
            { value: "private", label: "私有" },
            { value: "readable", label: "我能看数据的" },
          ]}
        />
        <span className="rp-grow" />
        <span className="rp-sm rp-muted">{shown.length} 个</span>
      </div>
      {isLoading ? (
        <Spin />
      ) : shown.length === 0 ? (
        <div className="rp-panel" style={{ padding: 40 }}>
          <Empty description={data.length ? "没有符合条件的数据集" : "还没有数据集"} />
        </div>
      ) : (
        <div className="rp-panel">
          {shown.slice((page - 1) * PAGE, page * PAGE).map((d) => (
            <div key={d.dataset_uuid} className="rp-ds-row" onClick={() => router.push(`/datasets/${d.dataset_uuid}`)}>
              <Icon name="table" size={18} style={{ color: "var(--fg-3)" }} />
              <div className="rp-grow">
                <div className="rp-row">
                  <b>{d.name}</b>
                  <span className="rp-pill" data-tone={d.visibility === "public" ? "ok" : undefined}>
                    {d.visibility === "public" ? "公开" : "私有"}
                  </span>
                  {!d.readable && (
                    <span className="rp-pill">
                      <Icon name="lock" size={11} />
                      看不了数据
                    </span>
                  )}
                  {d.drifted && <span className="rp-pill" data-tone="warn">字段已变</span>}
                </div>
                <div className="rp-xs rp-muted" style={{ marginTop: 2 }}>
                  {d.conn_name} · <span className="rp-mono">{d.table}</span> · {d.fields} 个字段 · {d.metrics} 个指标
                  {d.description && <> · {d.description}</>}
                </div>
              </div>
              <span className="rp-xs rp-muted rp-nw">{timeAgo(d.updated_at)}</span>
            </div>
          ))}
        </div>
      )}
      {shown.length > PAGE && (
        <Pagination style={{ marginTop: 12, textAlign: "right" }} size="small" current={page} pageSize={PAGE} total={shown.length} onChange={setPage} />
      )}
      <NewDatasetWizard open={creating} onClose={() => setCreating(false)} />
    </div>
  );
}
