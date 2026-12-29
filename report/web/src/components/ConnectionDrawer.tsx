"use client";

import { DataTable, ErrorBox, Icon, ListToolbar, LOCAL_PAGING, NameCell, RowActions, SearchInput } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Descriptions, Drawer, Spin, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { useTables } from "@/lib/hooks";
import type { Connection, TableInfo } from "@/lib/types";

const STATUS: Record<Connection["status"], [string, string | undefined]> = {
  ok: [t("common.normal"), "success"],
  unreachable: [t("source.connectFailed"), "error"],
  auth_failed: [t("source.authFailed"), "error"],
  revoked: [t("common.disabled"), undefined],
};

export function ConnectionStatus({ conn }: { conn: Connection }) {
  const [text, color] = STATUS[conn.status];
  return <Tag color={color}>{text}</Tag>;
}

function Columns({ conn, table }: { conn: string; table: string }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["columns", conn, table],
    queryFn: () => api.get(`/connections/${conn}/tables/${encodeURIComponent(table)}`),
  });
  if (isLoading) return <Spin size="small" />;
  if (error) return <ErrorBox error={error} />;
  return (
    <DataTable
      inset
      rowKey="name"
      dataSource={data?.columns ?? []}
      columns={[
        { title: t("dataset.field"), dataIndex: "name", render: (v: string) => <span className="rp-mono">{v}</span> },
        { title: t("common.type"), dataIndex: "db_type", render: (v: string) => <span className="rp-mono rp-xs">{v}</span> },
        { title: t("source.comment"), dataIndex: "comment" },
      ]}
    />
  );
}

export function ConnectionDrawer({ conn, onClose, onNewDataset }: { conn: Connection; onClose: () => void; onNewDataset: (table?: string) => void }) {
  const prom = conn.kind === "prometheus";
  const revoked = conn.status === "revoked";
  return (
    <Drawer
      open
      width={880}
      title={conn.name}
      onClose={onClose}
      extra={
        !revoked && (
          <Button type="primary" icon={<Icon name="plus" />} onClick={() => onNewDataset()}>
            {t("dataset.new")}
          </Button>
        )
      }
    >
      {conn.status !== "ok" && conn.status_reason && <Alert type="warning" showIcon style={{ marginBottom: 16 }} message={conn.status_reason} />}
      <Descriptions
        column={2}
        items={[
          { key: "kind", label: t("common.type"), children: conn.server_version ?? conn.kind_text },
          { key: "status", label: t("common.status"), children: <ConnectionStatus conn={conn} /> },
          ...(conn.source === "own"
            ? [
                { key: "host", label: t("common.address"), children: <span className="rp-mono">{`${conn.host}:${conn.port}`}</span> },
                { key: "db", label: t("source.database"), children: <span className="rp-mono">{[conn.database, conn.schema].filter(Boolean).join(" / ") || "—"}</span> },
                {
                  key: "account",
                  label: t("common.account"),
                  children: (
                    <span className="rp-row">
                      <span className="rp-mono">{conn.account || "—"}</span>
                      {conn.writable && (
                        <Tag color="warning" title={t("source.preferReadOnly")}>
                          {t("source.canWrite")}
                        </Tag>
                      )}
                    </span>
                  ),
                },
              ]
            : [{ key: "source", label: t("common.source"), children: t("source.platform") }]),
          { key: "timeout", label: t("source.timeout"), children: t("source.seconds", { count: conn.timeout_s }) },
          { key: "concurrent", label: t("source.concurrency"), children: conn.max_concurrent },
        ]}
      />
      {!prom && !revoked && <Tables conn={conn.conn_uuid} onNewDataset={onNewDataset} />}
    </Drawer>
  );
}

function Tables({ conn, onNewDataset }: { conn: string; onNewDataset: (table: string) => void }) {
  const [q, setQ] = useState("");
  const { data: tables, isLoading, error, refetch } = useTables(conn);
  const needle = q.trim().toLowerCase();
  return (
    <div style={{ marginTop: 20 }}>
      <ListToolbar>
        <SearchInput value={q} onChange={setQ} placeholder={t("source.searchTables")} />
      </ListToolbar>
      <DataTable<TableInfo>
        rowKey="name"
        loading={isLoading}
        error={error}
        onRetry={() => void refetch()}
        empty={needle ? t("source.noTableMatch") : t("source.noTables")}
        dataSource={tables?.filter((t) => `${t.name} ${t.comment}`.toLowerCase().includes(needle))}
        pagination={LOCAL_PAGING}
        expandable={{ expandedRowRender: (t) => <Columns conn={conn} table={t.name} /> }}
        columns={[
          { title: t("source.table"), minWidth: 240, render: (_, t) => <NameCell name={<span className="rp-mono">{t.name}</span>} sub={t.comment || undefined} /> },
          { title: t("source.datasets"), minWidth: 160, render: (_, one) => one.datasets.join(t("common.listSeparator")) || "—" },
          {
            title: t("common.actions"),
            width: 120,
            render: (_, one) => <RowActions items={[{ key: "new", label: t("dataset.new"), primary: true, onClick: () => onNewDataset(one.name) }]} />,
          },
        ]}
      />
    </div>
  );
}
