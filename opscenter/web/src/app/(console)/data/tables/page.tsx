"use client";

/**
 * 数据平台 · 表与业务库：分析库里有哪些表、从哪张来、数据到哪天；要读的几个业务库连不连得上。
 * 表和加工规则写在代码里，随版本发布，这里只看。
 */
import { DataTable, ListToolbar, PageHead, SearchInput } from "@atlas/ui";
import { Tag } from "antd";
import { useMemo, useState } from "react";

import { dateTime } from "@/lib/format";
import { LAYER, useSources, useTables, type Source, type TableRow } from "@/lib/pipeline";
import { systemName, useSystems } from "@/lib/session";

const SOURCE: Record<Source["status"], [string, string]> = {
  ok: ["正常", "success"],
  unreachable: ["连不上", "error"],
  auth_failed: ["账号不对", "error"],
};

export default function TablesPage() {
  const tables = useTables();
  const sources = useSources();
  const { data: systems } = useSystems();
  const [q, setQ] = useState("");
  const titles = useMemo(() => new Map(tables.data?.data.map((t) => [t.code, t.title])), [tables.data]);
  const needle = q.trim().toLowerCase();
  const rows = tables.data?.data.filter((t) => t.code.includes(needle) || t.title.toLowerCase().includes(needle));

  return (
    <>
      <PageHead title="表与业务库" sub="有哪些表、怎么加工，写在代码里随版本发布；这里只看" />
      <div style={{ marginBottom: 20 }}>
        <DataTable<Source>
          rowKey="source_uuid"
          loading={sources.isLoading}
          error={sources.error}
          onRetry={() => void sources.refetch()}
          dataSource={sources.data?.data}
          empty="还没有登记业务库。部署时用命令 sources register 登记"
          columns={[
            { title: "业务库", render: (_, s) => systemName(systems, s.code) },
            {
              title: "状态",
              render: (_, s) => (
                <>
                  <Tag color={SOURCE[s.status][1]}>{SOURCE[s.status][0]}</Tag>
                  {s.reason && <div className="ops-sub">{s.reason}</div>}
                </>
              ),
            },
            { title: "最近检查", width: 200, render: (_, s) => <span className="ops-muted ops-nw">{dateTime(s.checked_at)}</span> },
          ]}
        />
      </div>
      <ListToolbar>
        <SearchInput value={q} onChange={setQ} placeholder="搜表名" />
      </ListToolbar>
      <DataTable<TableRow>
        rowKey="code"
        loading={tables.isLoading}
        error={tables.error}
        onRetry={() => void tables.refetch()}
        dataSource={rows}
        empty={q ? "没有匹配的表" : "还没有表"}
        columns={[
          {
            title: "表",
            render: (_, t) => (
              <>
                <div>
                  {t.title} {t.published && <Tag color="success">企业可用</Tag>}
                </div>
                <div className="ops-sub ops-mono">{t.code}</div>
              </>
            ),
          },
          { title: "分层", width: 80, render: (_, t) => LAYER[t.layer] },
          { title: "说明", render: (_, t) => <span className="ops-muted">{t.description}</span> },
          { title: "来自", render: (_, t) => (t.upstreams.length ? t.upstreams.map((u) => titles.get(u) ?? u).join("、") : "业务库") },
          { title: "数据到", width: 120, render: (_, t) => t.latest ?? "—" },
        ]}
      />
    </>
  );
}
