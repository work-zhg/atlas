"use client";

/**
 * 分析库（报表管理员）：左边是企业添加的连接，右边是选中的那个：连接信息、操作、库里的表；
 * 表能展开看字段，「新建数据集」直接进向导的第二步。
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Empty, Input, Popconfirm, Result, Spin, Table, Tooltip } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { ConnectionModal, KindBadge } from "@/components/ConnectionModal";
import { ErrorBox, errorText } from "@/components/common";
import { Icon } from "@/components/Icon";
import { NewDatasetWizard } from "@/components/NewDatasetWizard";
import { api } from "@/lib/api";
import { useConnections, useMe, useTables } from "@/lib/hooks";
import type { ColumnInfo, Connection, TableInfo, TestReport } from "@/lib/types";

const STATUS: Record<Connection["status"], [string, string]> = {
  ok: ["连接正常", "var(--success)"],
  unreachable: ["无法连接", "var(--danger)"],
  auth_failed: ["认证失败", "var(--danger)"],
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
  if (!me?.manager) return <Result status="403" title="仅报表管理员可访问" />;

  const test = async (c: Connection) => {
    setTesting(true);
    try {
      const r = await api.post<TestReport>(`/connections/${c.conn_uuid}/test`);
      if (r.ok) message.success(`连接成功 · ${r.version}`);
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
      message.success("已删除");
    } catch (e) {
      message.error(errorText(e));
    }
  };

  return (
    <div className="rp-page">
      <div className="rp-page-head">
        <h1 className="rp-grow">分析库</h1>
        <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setEditing("new")}>
          添加分析库
        </Button>
      </div>
      <ErrorBox error={error} />
      {isLoading ? (
        <Spin />
      ) : conns.length === 0 ? (
        <div className="rp-panel" style={{ padding: 48 }}>
          <Empty description="还没有分析库">
            <Button type="primary" onClick={() => setEditing("new")}>
              添加分析库
            </Button>
          </Empty>
        </div>
      ) : (
        <div className="rp-master">
          <nav className="rp-panel rp-master-list" aria-label="分析库">
            {conns.map((c) => (
              <button
                key={c.conn_uuid}
                type="button"
                className="rp-master-item"
                aria-current={c.conn_uuid === sel}
                onClick={() => setSel(c.conn_uuid)}
              >
                <KindBadge kind={c.kind} size={28} />
                <span className="rp-grow" style={{ minWidth: 0 }}>
                  <b className="rp-ellipsis" style={{ display: "block" }}>{c.name}</b>
                  <span className="rp-xs rp-muted">{c.datasets ?? 0} 个数据集</span>
                </span>
                <span className="rp-dot" style={{ background: STATUS[c.status][1] }} title={STATUS[c.status][0]} />
              </button>
            ))}
          </nav>
          {cur && (
            <section style={{ minWidth: 0 }}>
              <div className="rp-panel" style={{ padding: 16, marginBottom: 16 }}>
                <div className="rp-row" style={{ alignItems: "flex-start" }}>
                  <div className="rp-grow" style={{ minWidth: 0 }}>
                    <div className="rp-row">
                      <b style={{ fontSize: 16 }}>{cur.name}</b>
                      <Status c={cur} />
                    </div>
                    {cur.description && <div className="rp-sm rp-muted" style={{ marginTop: 2 }}>{cur.description}</div>}
                  </div>
                  <Button icon={<Icon name="refresh" size={13} />} loading={testing} onClick={() => test(cur)}>
                    测试连接
                  </Button>
                  <Button icon={<Icon name="pencil" size={13} />} onClick={() => setEditing(cur)}>
                    编辑
                  </Button>
                  <Popconfirm
                    title={`删除「${cur.name}」？`}
                    description={cur.datasets ? "有数据集在使用，需先删除这些数据集" : undefined}
                    okText="删除"
                    okButtonProps={{ danger: true }}
                    onConfirm={() => remove(cur)}
                  >
                    <Button type="text" danger icon={<Icon name="trash" size={15} />} aria-label="删除" />
                  </Popconfirm>
                </div>
                {cur.status !== "ok" && cur.status_reason && (
                  <div className="rp-xs rp-warn-text" style={{ marginTop: 6 }}>{cur.status_reason}</div>
                )}
                <dl className="rp-meta">
                  <div><dt>类型</dt><dd>{cur.server_version ?? cur.kind_text}</dd></div>
                  <div><dt>地址</dt><dd className="rp-mono">{cur.host}:{cur.port}</dd></div>
                  <div><dt>数据库</dt><dd className="rp-mono">{cur.database}{cur.schema && ` / ${cur.schema}`}</dd></div>
                  <div>
                    <dt>账号</dt>
                    <dd>
                      <span className="rp-mono">{cur.account}</span>
                      {cur.writable && (
                        <Tooltip title="该账号有写权限，建议使用只读账号">
                          <span className="rp-pill" data-tone="warn" style={{ marginLeft: 6 }}>可写</span>
                        </Tooltip>
                      )}
                    </dd>
                  </div>
                  <div><dt>查询超时</dt><dd>{cur.timeout_s} 秒</dd></div>
                  <div><dt>并发上限</dt><dd>{cur.max_concurrent}</dd></div>
                </dl>
              </div>
              <div className="rp-row" style={{ marginBottom: 10 }}>
                <b>表</b>
                <span className="rp-xs rp-muted rp-grow">{tables ? tables.length : ""}</span>
                <Input allowClear prefix={<Icon name="search" size={13} />} placeholder="搜索表" style={{ width: 240 }} value={q} onChange={(e) => setQ(e.target.value)} />
              </div>
              <ErrorBox error={tablesError} />
              <Table<TableInfo>
                rowKey="name"
                loading={loadingTables}
                pagination={false}
                dataSource={(tables ?? []).filter((t) => !q || t.name.includes(q) || t.comment.includes(q))}
                expandable={{ expandedRowRender: (t) => <Columns conn={cur.conn_uuid} table={t.name} /> }}
                columns={[
                  { title: "表名", dataIndex: "name", render: (v: string) => <span className="rp-mono">{v}</span> },
                  { title: "注释", dataIndex: "comment" },
                  { title: "行数", dataIndex: "rows", width: 100, align: "right", render: (v: number | null) => (v == null ? "—" : v.toLocaleString()) },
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
                    width: 120,
                    render: (_, t) => (
                      <Button size="small" type="link" onClick={() => setNewDs(t.name)}>
                        新建数据集
                      </Button>
                    ),
                  },
                ]}
              />
            </section>
          )}
        </div>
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
