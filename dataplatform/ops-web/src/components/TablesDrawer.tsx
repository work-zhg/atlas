"use client";

import { dateTime, systemName, useSystems } from "@atlas/ops-ui";
import { DataTable, ListToolbar, LOCAL_PAGING, NameCell, SearchInput } from "@atlas/ui";
import { Drawer, Tabs, Tag } from "antd";
import { useState } from "react";

import { LAYER, type Source, type TableRow, useSources, useTables } from "@/lib/pipeline";

export const SOURCE: Record<Source["status"], [string, string]> = {
  ok: ["正常", "success"],
  unreachable: ["连接失败", "error"],
  auth_failed: ["认证失败", "error"],
};

export function TablesDrawer({ initial, onClose }: { initial: "tables" | "sources"; onClose: () => void }) {
  return (
    <Drawer open width={960} title="数据表" onClose={onClose}>
      <Tabs
        defaultActiveKey={initial}
        items={[
          { key: "tables", label: "数据表", children: <Tables /> },
          { key: "sources", label: "业务库", children: <Sources /> },
        ]}
      />
    </Drawer>
  );
}

function Tables() {
  const q = useTables();
  const [keyword, setKeyword] = useState("");
  const kw = keyword.trim().toLowerCase();
  const all = q.data?.data ?? [];
  const title = (code: string) => all.find((t) => t.code === code)?.title ?? code;
  return (
    <>
      <ListToolbar>
        <SearchInput value={keyword} onChange={setKeyword} placeholder="搜索数据表" />
      </ListToolbar>
      <DataTable<TableRow>
        inset
        rowKey="code"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={all.filter((t) => t.code.includes(kw) || t.title.toLowerCase().includes(kw))}
        pagination={LOCAL_PAGING}
        empty={kw ? "没有符合条件的数据表" : "暂无数据表"}
        columns={[
          { title: "数据表", minWidth: 240, render: (_, t) => <NameCell name={<span title={t.description}>{t.title}</span>} sub={t.code} mono tags={t.published && <Tag color="success">企业可用</Tag>} /> },
          { title: "分层", width: 80, render: (_, t) => LAYER[t.layer] },
          { title: "上游", minWidth: 220, render: (_, t) => (t.upstreams.length ? t.upstreams.map(title).join("、") : "业务库") },
          { title: "数据日期", width: 120, render: (_, t) => t.latest ?? "—" },
        ]}
      />
    </>
  );
}

function Sources() {
  const q = useSources();
  const { data: systems } = useSystems();
  return (
    <DataTable<Source>
      inset
      rowKey="source_uuid"
      loading={q.isLoading}
      error={q.error}
      onRetry={() => void q.refetch()}
      dataSource={q.data?.data}
      pagination={LOCAL_PAGING}
      empty="暂无业务库"
      columns={[
        { title: "业务库", width: 180, render: (_, s) => systemName(systems, s.code) },
        { title: "连接", width: 110, render: (_, s) => <Tag color={SOURCE[s.status][1]}>{SOURCE[s.status][0]}</Tag> },
        { title: "详情", minWidth: 260, render: (_, s) => s.reason || "—" },
        { title: "检查时间", width: 180, render: (_, s) => dateTime(s.checked_at) },
      ]}
    />
  );
}
