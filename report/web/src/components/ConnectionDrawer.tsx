"use client";

import { DataTable, ErrorBox, Icon, ListToolbar, LOCAL_PAGING, NameCell, RowActions, SearchInput } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, Button, Descriptions, Drawer, Spin, Tag } from "antd";
import { useState } from "react";

import { api } from "@/lib/api";
import { useTables } from "@/lib/hooks";
import type { Connection, TableInfo } from "@/lib/types";

const STATUS: Record<Connection["status"], [string, string | undefined]> = {
  ok: ["正常", "success"],
  unreachable: ["连接失败", "error"],
  auth_failed: ["认证失败", "error"],
  revoked: ["已停用", undefined],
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
        { title: "字段", dataIndex: "name", render: (v: string) => <span className="rp-mono">{v}</span> },
        { title: "类型", dataIndex: "db_type", render: (v: string) => <span className="rp-mono rp-xs">{v}</span> },
        { title: "注释", dataIndex: "comment" },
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
            新建数据集
          </Button>
        )
      }
    >
      {conn.status !== "ok" && conn.status_reason && <Alert type="warning" showIcon style={{ marginBottom: 16 }} message={conn.status_reason} />}
      <Descriptions
        column={2}
        items={[
          { key: "kind", label: "类型", children: conn.server_version ?? conn.kind_text },
          { key: "status", label: "状态", children: <ConnectionStatus conn={conn} /> },
          ...(conn.source === "own"
            ? [
                { key: "host", label: "地址", children: <span className="rp-mono">{`${conn.host}:${conn.port}`}</span> },
                { key: "db", label: "数据库", children: <span className="rp-mono">{[conn.database, conn.schema].filter(Boolean).join(" / ") || "—"}</span> },
                {
                  key: "account",
                  label: "账号",
                  children: (
                    <span className="rp-row">
                      <span className="rp-mono">{conn.account || "—"}</span>
                      {conn.writable && (
                        <Tag color="warning" title="建议使用只读账号">
                          有写权限
                        </Tag>
                      )}
                    </span>
                  ),
                },
              ]
            : [{ key: "source", label: "来源", children: "平台提供" }]),
          { key: "timeout", label: "查询超时", children: `${conn.timeout_s} 秒` },
          { key: "concurrent", label: "并发上限", children: conn.max_concurrent },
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
        <SearchInput value={q} onChange={setQ} placeholder="搜索表名、注释" />
      </ListToolbar>
      <DataTable<TableInfo>
        rowKey="name"
        loading={isLoading}
        error={error}
        onRetry={() => void refetch()}
        empty={needle ? "没有符合条件的表" : "暂无数据表"}
        dataSource={tables?.filter((t) => `${t.name} ${t.comment}`.toLowerCase().includes(needle))}
        pagination={LOCAL_PAGING}
        expandable={{ expandedRowRender: (t) => <Columns conn={conn} table={t.name} /> }}
        columns={[
          { title: "数据表", minWidth: 240, render: (_, t) => <NameCell name={<span className="rp-mono">{t.name}</span>} sub={t.comment || undefined} /> },
          { title: "已建数据集", minWidth: 160, render: (_, t) => t.datasets.join("、") || "—" },
          {
            title: "操作",
            width: 120,
            render: (_, t) => <RowActions items={[{ key: "new", label: "新建数据集", primary: true, onClick: () => onNewDataset(t.name) }]} />,
          },
        ]}
      />
    </div>
  );
}
