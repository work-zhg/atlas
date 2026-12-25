"use client";

/**
 * 分析库（报表管理员）：左边是连接，右边是选中的那个：连接信息、操作、库里的表；
 * 表能展开看字段，「新建数据集」直接进向导的第二步。指标库（Prometheus）没有表，数据集从 PromQL 建。
 * 平台提供的连接只能看表、建数据集：没有编辑和删除，也不显示地址和账号。
 */
import { DataTable, EmptyState, ErrorBox, errorText, Icon, ListToolbar, LOCAL_PAGING, PageHead, RowActions, SearchInput } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button, Result, Spin, Tooltip } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { ConnectionModal, KindBadge } from "@/components/ConnectionModal";
import { NewDatasetWizard } from "@/components/NewDatasetWizard";
import { api } from "@/lib/api";
import { useConnections, useMe, useTables } from "@/lib/hooks";
import type { Connection, TableInfo } from "@/lib/types";

const STATUS: Record<Connection["status"], [string, string]> = {
  ok: ["连接正常", "var(--success)"],
  unreachable: ["无法连接", "var(--danger)"],
  auth_failed: ["认证失败", "var(--danger)"],
  revoked: ["已停用", "var(--fg-3)"],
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
    queryFn: () => api.get(`/connections/${conn}/tables/${encodeURIComponent(table)}`),
  });
  if (isLoading) return <Spin size="small" />;
  if (error) return <ErrorBox error={error} />;
  return (
    <DataTable
      inset
      rowKey="name"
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
  const { data: conns = [], isLoading, isLoadingError, error, refetch } = useConnections(!!me?.manager);
  const qc = useQueryClient();
  const router = useRouter();
  const params = useSearchParams();
  const { message, modal } = App.useApp();
  const [sel, setSel] = useState<string | null>(params.get("conn"));
  const [editing, setEditing] = useState<Connection | "new" | null>(null);
  const [q, setQ] = useState("");
  // 新建数据集：从哪张表；指标库没有表
  const [newDs, setNewDs] = useState<{ table?: string } | null>(null);
  const [testing, setTesting] = useState(false);

  useEffect(() => {
    if (conns.length && !conns.some((c) => c.conn_uuid === sel)) setSel(conns[0]!.conn_uuid);
  }, [conns, sel]);
  const cur = conns.find((c) => c.conn_uuid === sel);
  const { data: tables, isLoading: loadingTables, error: tablesError, refetch: reloadTables } = useTables(cur && cur.kind !== "prometheus" && cur.status !== "revoked" ? cur.conn_uuid : undefined);
  const needle = q.trim().toLowerCase();

  if (meLoading) return <Spin style={{ margin: 40 }} />;
  if (!me?.manager) return <Result status="403" title="仅报表管理员可访问" />;

  const test = async (c: Connection) => {
    setTesting(true);
    try {
      const r = await api.post(`/connections/${c.conn_uuid}/test`);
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

  const confirmRemove = (c: Connection) =>
    modal.confirm({
      title: `删除「${c.name}」？`,
      content: "只删掉这里的连接信息，不影响库里的数据。",
      okText: "删除",
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await api.del(`/connections/${c.conn_uuid}`);
          await qc.invalidateQueries({ queryKey: ["connections"] });
          message.success("已删除");
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });

  return (
    <div className="rp-page">
      <PageHead
        title="分析库"
        sub="数据集从这里取数。只读，不往库里写"
        extra={
          <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setEditing("new")}>
            添加分析库
          </Button>
        }
      />
      <ErrorBox error={error} onRetry={() => void refetch()} />
      {isLoading ? (
        <Spin />
      ) : isLoadingError ? null : conns.length === 0 ? (
        <div className="rp-panel">
          <EmptyState action={<Button onClick={() => setEditing("new")}>添加分析库</Button>}>
            还没有分析库。填地址和一个只读账号就能接上
          </EmptyState>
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
                  <span className="rp-xs rp-muted">
                    {c.source === "provided" && "平台提供 · "}
                    {c.datasets ?? 0} 个数据集
                  </span>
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
                      {cur.source === "provided" && <span className="rp-pill">平台提供</span>}
                      <Status c={cur} />
                    </div>
                    {cur.description && <div className="rp-sm rp-muted" style={{ marginTop: 2 }}>{cur.description}</div>}
                  </div>
                  <RowActions
                    items={[
                      cur.status !== "revoked" && { key: "test", label: "测试连接", primary: true, loading: testing, onClick: () => void test(cur) },
                      cur.source === "own" && { key: "edit", label: "编辑", primary: true, onClick: () => setEditing(cur) },
                      cur.source === "own" && {
                        key: "delete",
                        label: "删除",
                        danger: true,
                        disabled: !!cur.datasets,
                        hint: cur.datasets ? `有 ${cur.datasets} 个数据集在用，先删掉它们` : undefined,
                        onClick: () => confirmRemove(cur),
                      },
                    ]}
                  />
                </div>
                {cur.status !== "ok" && cur.status_reason && (
                  <div className="rp-xs rp-warn-text" style={{ marginTop: 6 }}>{cur.status_reason}</div>
                )}
                <dl className="rp-meta">
                  <div><dt>类型</dt><dd>{cur.server_version ?? cur.kind_text}</dd></div>
                  {cur.source === "own" && (
                    <>
                      <div><dt>地址</dt><dd className="rp-mono">{cur.host}:{cur.port}</dd></div>
                      {cur.database && (
                        <div><dt>数据库</dt><dd className="rp-mono">{cur.database}{cur.schema && ` / ${cur.schema}`}</dd></div>
                      )}
                      <div>
                        <dt>账号</dt>
                        <dd>
                          <span className="rp-mono">{cur.account || "—"}</span>
                          {cur.writable && (
                            <Tooltip title="该账号有写权限，建议使用只读账号">
                              <span className="rp-pill" data-tone="warn" style={{ marginLeft: 6 }}>可写</span>
                            </Tooltip>
                          )}
                        </dd>
                      </div>
                    </>
                  )}
                  <div><dt>查询超时</dt><dd>{cur.timeout_s} 秒</dd></div>
                  <div><dt>并发上限</dt><dd>{cur.max_concurrent}</dd></div>
                </dl>
              </div>
              {cur.kind === "prometheus" ? (
                <div className="rp-panel">
                  <EmptyState
                    action={
                      cur.status !== "revoked" && (
                        <Button icon={<Icon name="plus" size={14} />} onClick={() => setNewDs({})}>
                          新建数据集
                        </Button>
                      )
                    }
                  >
                    指标库没有表，数据集用 PromQL 建
                  </EmptyState>
                </div>
              ) : (
              <>
              <ListToolbar extra={<SearchInput value={q} onChange={setQ} placeholder="搜索表名、注释" />}>
                <b>表</b>
                <span className="rp-xs rp-muted">{tables?.length}</span>
              </ListToolbar>
              <DataTable<TableInfo>
                rowKey="name"
                loading={loadingTables}
                error={tablesError}
                onRetry={() => void reloadTables()}
                empty={q ? "没有匹配的表" : cur.status === "revoked" ? "已停用，看不到表" : "这个库里没有表，或账号看不到"}
                dataSource={(tables ?? []).filter((t) => t.name.toLowerCase().includes(needle) || t.comment.toLowerCase().includes(needle))}
                // 库里的表一次读全（information_schema 一条查询，服务端缓存 1 分钟），搜索和翻页在本地
                pagination={LOCAL_PAGING}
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
                      <RowActions items={[{ key: "new", label: "新建数据集", primary: true, onClick: () => setNewDs({ table: t.name }) }]} />
                    ),
                  },
                ]}
              />
              </>
              )}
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
      <NewDatasetWizard open={newDs !== null} conn={cur?.conn_uuid} table={newDs?.table} onClose={() => setNewDs(null)} />
    </div>
  );
}
