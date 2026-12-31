"use client";

import { dateTime, systemName, useSystems } from "@atlas/ops-ui";
import { DataTable, ListToolbar, LOCAL_PAGING, NameCell, SearchInput } from "@atlas/ui";
import { Drawer, Tabs, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { EVERY, LAYER, VIEW, type Source, type TableRow, useSources, useTables } from "@/lib/pipeline";

export const SOURCE: Record<Source["status"], [string, string]> = {
  ok: [t("common.normal"), "success"],
  unreachable: [t("source.connectFailed"), "error"],
  auth_failed: [t("source.authFailed"), "error"],
};

export function TablesDrawer({ initial, onClose }: { initial: "tables" | "sources"; onClose: () => void }) {
  return (
    <Drawer open width={960} title={t("table.title")} onClose={onClose}>
      <Tabs
        defaultActiveKey={initial}
        items={[
          { key: "tables", label: t("table.title"), children: <Tables /> },
          { key: "sources", label: t("source.title"), children: <Sources /> },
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
        <SearchInput value={keyword} onChange={setKeyword} placeholder={t("table.search")} />
      </ListToolbar>
      <DataTable<TableRow>
        inset
        rowKey="code"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={all.filter((t) => t.code.includes(kw) || t.title.toLowerCase().includes(kw))}
        pagination={LOCAL_PAGING}
        empty={kw ? t("table.noMatch") : t("table.none")}
        columns={[
          { title: t("table.one"), minWidth: 240, render: (_, one) => <NameCell name={<span title={one.description}>{one.title}</span>} sub={one.code} mono tags={one.view && <Tag color="success">{VIEW[one.view]}</Tag>} /> },
          { title: t("table.layer"), width: 80, render: (_, t) => LAYER[t.layer] },
          { title: t("table.upstream"), minWidth: 220, render: (_, one) => (one.upstreams.length ? one.upstreams.map(title).join(t("common.listSeparator")) : t("source.title")) },
          { title: t("table.refresh"), width: 120, render: (_, t) => EVERY[t.every] },
          { title: t("table.dataDate"), width: 120, render: (_, t) => t.latest ?? "—" },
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
      empty={t("source.none")}
      columns={[
        { title: t("source.one"), width: 180, render: (_, s) => systemName(systems, s.code) },
        { title: t("source.connection"), width: 110, render: (_, s) => <Tag color={SOURCE[s.status][1]}>{SOURCE[s.status][0]}</Tag> },
        { title: t("run.detail"), minWidth: 260, render: (_, s) => s.reason || "—" },
        { title: t("source.checkedAt"), width: 180, render: (_, s) => dateTime(s.checked_at) },
      ]}
    />
  );
}
