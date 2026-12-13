"use client";

/**
 * 分析库（报表管理员）：企业自己添加的数据库连接；上面是卡片，选中一个看详情和库里的表，
 * 表能展开看字段，「用它建数据集」直接进新建数据集向导的第二步。
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Empty, Input, Popconfirm, Result, Spin, Table } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { ConnectionModal, KindBadge } from "@/components/ConnectionModal";
import { ErrorBox, errorText } from "@/components/common";
import { Icon } from "@/components/Icon";
import { NewDatasetWizard } from "@/components/NewDatasetWizard";
import { api } from "@/lib/api";
import { timeAgo } from "@/lib/format";
import { useConnections, useMe, useTables } from "@/lib/hooks";
import type { ColumnInfo, Connection, TableInfo, TestReport } from "@/lib/types";

const STATUS: Record<Connection["status"], [string, string]> = {
  ok: ["连接正常", "var(--success)"],
  unreachable: ["连不上", "var(--danger)"],
  auth_failed: ["账号或密码不对", "var(--danger)"],
};

function Status({ c }: { c: Connection }) {
  const [text, color] = STATUS[c.status];
  return (
    <span className="rp-row rp-sm" style={{ gap: 6, color }} title={c.status_reason ?? undefined}>
      <span className="rp-dot" style={{ background: color }} />
      {text}
    </span>
  );
}

function Columns({ conn, table }: { conn: string; table: string }) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["columns", conn, table],
    queryFn: () => api.get<{ columns: ColumnInfo[] }>(`/connections/${conn}/tables/${encodeURIComponent(table)}`),
  });
  if (isLoading) return <Spin size="small" />;
  if (error) return <ErrorBox error={error} />;
  return (
    <Table
      size="small"
      rowKey="name"
      pagination={false}
      dataSource={data?.columns ?? []}
      style={{ maxWidth: 760 }}
      columns={[
        { title: "字段", dataIndex: "name", render: (v: string) => <span className="rp-mono">{v}</span> },
        { title: "类型", dataIndex: "db_type", render: (v: string) => <span className="rp-mono rp-xs">{v}</span> },
        { title: "注释", dataIndex: "comment" },
      ]}
    />
  );
}

/** useSearchParams 要包在 Suspense 里，静态导出才不报错 */
export default function Page() {
  return (
    <Suspense>
      <ConnectionsPage />
    </Suspense>
  );
}

function ConnectionsPage() {
  const { data: me, isLoading: meLoading } = useMe();
  const { data: conns = [], isLoading, error } = useConnections(!!me?.manager);
  const qc = useQueryClient();
  const router = useRouter();
  const params = useSearchParams();
  const { message } = App.useApp();
  const [sel, setSel] = useState<string | null>(params.get("conn"));
  const [editing, setEditing] = useState<Connection | "new" | null>(null);
  const [q, setQ] = useState("");
  const [newDs, setNewDs] = useState<string | null>(null);
  const [testing, setTesting] = useState(false);

  useEffect(() => {
    if (conns.length && !conns.some((c) => c.conn_uuid === sel)) setSel(conns[0]!.conn_uuid);
  }, [conns, sel]);
  const cur = conns.find((c) => c.conn_uuid === sel);
  const { data: tables, isLoading: loadingTables, error: tablesError } = useTables(cur?.conn_uuid);

  if (meLoading) return <Spin style={{ margin: 40 }} />;
  if (!me?.manager) return <Result status="403" title="分析库只有报表管理员能管理" subTitle="要用数据，去「数据集」里看有哪些、该申请什么" />;

  const test = async (c: Connection) => {
    setTesting(true);
    try {
      const r = await api.post<TestReport>(`/connections/${c.conn_uuid}/test`);
      if (r.ok) message.success(`连上了 · ${r.version} · 能读 ${r.tables ?? 0} 张表${r.writable ? "（账号能写数据，建议换只读账号）" : ""}`);
      else message.error(r.message);
      await qc.invalidateQueries({ queryKey: ["connections"] });
      await qc.invalidateQueries({ queryKey: ["tables", c.conn_uuid] });
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setTesting(false);
    }
  };

  const remove = async (c: Connection) => {
    try {
      await api.delete(`/connections/${c.conn_uuid}`);
      await qc.invalidateQueries({ queryKey: ["connections"] });
      message.success(`已删掉 ${c.name}`);
    } catch (e) {
      message.error(errorText(e));
    }
  };

  return (
    <div className="rp-page">
      <div className="rp-page-head">
        <div className="rp-grow">
          <h1>分析库</h1>
          <div className="sub">图表从这里的库取数。按类型添加（PostgreSQL、Doris……）；报表平台只读：只发查询，不建表、不改数据。</div>
        </div>
        <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setEditing("new")}>
          添加分析库
        </Button>
      </div>
      <ErrorBox error={error} />
      {isLoading ? (
        <Spin />
      ) : conns.length === 0 ? (
        <div className="rp-panel" style={{ padding: 40 }}>
          <Empty description="还没有分析库：添加一个，就能用它的表建数据集" />
        </div>
      ) : (
        <>
          <div className="rp-conn-cards">
            {conns.map((c) => (
              <div key={c.conn_uuid} className="rp-panel rp-conn-card" aria-current={c.conn_uuid === sel} onClick={() => setSel(c.conn_uuid)}>
                <div className="rp-row">
                  <KindBadge kind={c.kind} />
                  <div className="rp-grow">
                    <b>{c.name}</b>
                    <div className="rp-xs rp-muted">{c.server_version ?? c.kind_text}</div>
                  </div>
                  <Status c={c} />
                </div>
                <div className="rp-xs rp-mono rp-muted">
                  {c.host}:{c.port} / {c.database}
                  {c.schema && <> · {c.schema}</>}
                </div>
                <div className="rp-xs rp-muted">
                  账号 <span className="rp-mono">{c.account}</span> ·{" "}
                  {c.writable == null ? "" : c.writable ? <span className="rp-warn-text">能写数据</span> : <span className="rp-ok">只读</span>}
                  {c.writable != null && " · "}
                  {c.datasets ?? 0} 个数据集
                </div>
              </div>
            ))}
          </div>
          {cur && (
            <>
              <div className="rp-panel rp-row" style={{ padding: 16, marginBottom: 18, alignItems: "flex-start" }}>
                <KindBadge kind={cur.kind} />
                <div className="rp-grow">
                  <div className="rp-row">
                    <b>{cur.name}</b>
                    <Status c={cur} />
                  </div>
                  <div className="rp-xs rp-muted" style={{ marginTop: 4, lineHeight: 1.8 }}>
                    {cur.kind_text} · <span className="rp-mono">{cur.host}:{cur.port}</span> · 库 <span className="rp-mono">{cur.database}</span>
                    {cur.schema && (
                      <>
                        {" "}
                        · Schema <span className="rp-mono">{cur.schema}</span>
                      </>
                    )}{" "}
                    · 账号 <span className="rp-mono">{cur.account}</span> · 查询超时 {cur.timeout_s} 秒 · 同时查询最多 {cur.max_concurrent} 条
                    {cur.checked_at && <> · {timeAgo(cur.checked_at)} 检查</>}
                  </div>
                  {cur.status !== "ok" && cur.status_reason && <div className="rp-xs rp-warn-text">{cur.status_reason}</div>}
                  {cur.description && <div className="rp-xs rp-muted">{cur.description}</div>}
                </div>
                <Button icon={<Icon name="refresh" size={13} />} loading={testing} onClick={() => test(cur)}>
                  测试连接
                </Button>
                <Button icon={<Icon name="pencil" size={13} />} onClick={() => setEditing(cur)}>
                  编辑
                </Button>
                <Popconfirm
                  title={`删掉分析库「${cur.name}」？`}
                  description="有数据集在用的库删不了：先删掉或换掉这些数据集。"
                  okText="删掉"
                  okButtonProps={{ danger: true }}
                  onConfirm={() => remove(cur)}
                >
                  <Button type="text" danger icon={<Icon name="trash" size={15} />} aria-label="删掉" />
                </Popconfirm>
              </div>
              <div className="rp-row" style={{ marginBottom: 10 }}>
                <b>表</b>
                <span className="rp-xs rp-muted rp-grow">
                  {tables ? `${tables.length} 张` : ""}
                  {cur.schema ? `，只列 Schema「${cur.schema}」里的` : ""}
                </span>
                <Input allowClear placeholder="搜表名、注释" style={{ width: 240 }} value={q} onChange={(e) => setQ(e.target.value)} />
              </div>
              <ErrorBox error={tablesError} />
              <Table<TableInfo>
                rowKey="name"
                loading={loadingTables}
                pagination={false}
                dataSource={(tables ?? []).filter((t) => !q || t.name.includes(q) || t.comment.includes(q))}
                expandable={{ expandedRowRender: (t) => <Columns conn={cur.conn_uuid} table={t.name} /> }}
                columns={[
                  { title: "表", dataIndex: "name", render: (v: string) => <span className="rp-mono">{v}</span> },
                  { title: "表注释", dataIndex: "comment" },
                  { title: "行数（估算）", dataIndex: "rows", width: 120, render: (v: number | null) => (v == null ? "—" : v.toLocaleString()) },
                  {
                    title: "数据集",
                    render: (_, t) => (
                      <span className="rp-row" style={{ gap: 4, flexWrap: "wrap" }}>
                        {t.datasets.map((n) => (
                          <span key={n} className="rp-pill">
                            {n}
                          </span>
                        ))}
                      </span>
                    ),
                  },
                  {
                    title: "",
                    width: 140,
                    render: (_, t) => (
                      <Button size="small" onClick={() => setNewDs(t.name)}>
                        用它建数据集
                      </Button>
                    ),
                  },
                ]}
              />
            </>
          )}
        </>
      )}
      <ConnectionModal
        open={editing !== null}
        conn={editing === "new" ? null : editing}
        onClose={() => setEditing(null)}
        onSaved={(c) => {
          setSel(c.conn_uuid);
          router.replace(`/connections?conn=${c.conn_uuid}`);
        }}
      />
      <NewDatasetWizard open={newDs !== null} conn={cur?.conn_uuid} table={newDs ?? undefined} onClose={() => setNewDs(null)} />
    </div>
  );
}
