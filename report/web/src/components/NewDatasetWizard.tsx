"use client";

/**
 * 新建数据集（报表管理员）：① 选分析库和表 ② 按库里的类型和注释预填的字段，勾上的数值字段建成 SUM 指标
 * ③ 名称、说明、谁能看（默认私有：口径确认没问题再公开；私有的在用户中心登记，授权在用户中心做）。
 * 选的是指标库（Prometheus）时没有表，只有一步：写 PromQL。
 */
import { DataTable, ErrorBox, errorText, SearchInput } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Alert, Button, Checkbox, Empty, Input, Modal, Radio, Select, Spin, Steps } from "antd";
import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { api } from "@/lib/api";
import { useConnections, useTables } from "@/lib/hooks";
import type { ColumnInfo, Visibility } from "@/lib/types";

import { FieldType } from "./common";
import { NEW_PROMQL_DATASET, PromqlDatasetForm, promqlDatasetReady } from "./PromqlDatasetForm";
import { VisibilityChoice } from "./VisibilityChoice";

type Grain = "month" | "day";

/** 从表名看粒度，只用来预选 */
function grainHint(table: string): Grain | undefined {
  if (/_(d|day|daily)$/i.test(table)) return "day";
  if (/_(m|month|monthly)$/i.test(table)) return "month";
  return undefined;
}

export function NewDatasetWizard({
  open,
  onClose,
  conn: initialConn,
  table: initialTable,
}: {
  open: boolean;
  onClose: () => void;
  conn?: string;
  table?: string;
}) {
  const { data: all = [], isLoadingError, error: connsError, refetch: refetchConns } = useConnections(open);
  const conns = useMemo(() => all.filter((c) => c.status !== "revoked"), [all]);
  const [step, setStep] = useState(0);
  const [conn, setConn] = useState<string | undefined>(initialConn);
  const [table, setTable] = useState<string | undefined>(initialTable);
  const [q, setQ] = useState("");
  const [metricCols, setMetricCols] = useState<string[] | null>(null);
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [vis, setVis] = useState<Visibility>("private");
  const [grain, setGrain] = useState<Grain>();
  const [saving, setSaving] = useState(false);
  const [promql, setPromql] = useState(NEW_PROMQL_DATASET);
  const { message } = App.useApp();
  const qc = useQueryClient();
  const router = useRouter();
  const prom = conns.find((c) => c.conn_uuid === conn)?.kind === "prometheus";
  const { data: tables, isLoading: loadingTables, error: tablesError } = useTables(prom ? undefined : conn);
  const { data: cols } = useQuery({
    queryKey: ["columns", conn, table],
    queryFn: () => api.get(`/connections/${conn}/tables/${table}`),
    enabled: !!conn && !!table && step >= 1,
  });

  useEffect(() => {
    if (open) {
      setStep(initialTable ? 1 : 0);
      setConn(initialConn ?? conns[0]?.conn_uuid);
      setTable(initialTable);
      setMetricCols(null);
      setName("");
      setDesc("");
      setVis("private");
      setPromql(NEW_PROMQL_DATASET);
    }
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!conn && conns[0]) setConn(conns[0].conn_uuid);
  }, [conns, conn]);
  // 换了表：按表名预选，看不出来的不选，让人自己定
  useEffect(() => setGrain(table ? grainHint(table) : undefined), [table]);

  const needle = q.trim().toLowerCase();
  const info = tables?.find((t) => t.name === table);
  useEffect(() => {
    if (step === 2 && !name && info) setName(info.comment.replace(/[（(].*?[）)]/g, "").trim() || info.name);
  }, [step]); // eslint-disable-line react-hooks/exhaustive-deps

  const numeric = (cols?.columns ?? []).filter((c) => c.kind === "number").map((c) => c.name);
  const chosen = metricCols ?? numeric;
  const hasTime = (cols?.columns ?? []).some((c) => c.kind === "time");
  const needGrain = hasTime && !grain;

  const post = () =>
    prom
      ? api.post("/datasets/promql", { ...promql, conn_uuid: conn!, description: promql.description.trim() || null })
      : api.post("/datasets", {
          conn_uuid: conn!,
          table: table!,
          name: name.trim() || undefined,
          description: desc.trim() || undefined,
          visibility: vis,
          time_grain: hasTime ? grain : undefined,
          metric_columns: chosen,
        });
  const create = async () => {
    setSaving(true);
    try {
      const ds = await post();
      await qc.invalidateQueries({ queryKey: ["datasets"] });
      message.success("已创建");
      onClose();
      router.push(`/datasets/${ds.dataset_uuid}`);
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  const foot =
    prom ? (
      <>
        <Button onClick={onClose}>取消</Button>
        <Button type="primary" loading={saving} disabled={!promqlDatasetReady(promql)} onClick={create}>
          创建
        </Button>
      </>
    ) : step === 0 ? (
      <>
        <Button onClick={onClose}>取消</Button>
        <Button type="primary" disabled={!table} onClick={() => setStep(1)}>
          下一步
        </Button>
      </>
    ) : step === 1 ? (
      <>
        <Button onClick={() => setStep(0)}>上一步</Button>
        <Button type="primary" disabled={!cols || needGrain} onClick={() => setStep(2)}>
          下一步
        </Button>
      </>
    ) : (
      <>
        <Button onClick={() => setStep(1)}>上一步</Button>
        <Button type="primary" loading={saving} onClick={create}>
          创建
        </Button>
      </>
    );

  return (
    <Modal title="新建数据集" open={open} onCancel={onClose} width={760} footer={foot} destroyOnHidden>
      {!prom && (
        <Steps size="small" current={step} items={[{ title: "选择表" }, { title: "字段和指标" }, { title: "名称和权限" }]} style={{ marginBottom: 16 }} />
      )}
      {step === 0 &&
        (isLoadingError ? (
          <ErrorBox error={connsError} onRetry={() => void refetchConns()} />
        ) : conns.length === 0 ? (
          <Empty description="还没有分析库" />
        ) : (
          <>
            <div className="rp-row" style={{ marginBottom: prom ? 16 : 10 }}>
              <Select
                style={{ width: 260 }}
                aria-label="分析库"
                value={conn}
                onChange={(v) => {
                  setConn(v);
                  setTable(undefined);
                }}
                options={conns.map((c) => ({ value: c.conn_uuid, label: `${c.name}（${c.kind_text}）` }))}
              />
              {!prom && <SearchInput value={q} onChange={setQ} placeholder="搜索表名、注释" />}
            </div>
            {prom && <PromqlDatasetForm conn={conn!} value={promql} onChange={setPromql} />}
            {tablesError && <Alert type="error" showIcon message={errorText(tablesError)} />}
            {prom ? null : loadingTables ? (
              <Spin />
            ) : (
              <div style={{ maxHeight: 360, overflow: "auto" }} className="rp-panel">
                {(tables ?? [])
                  .filter((t) => t.name.toLowerCase().includes(needle) || t.comment.toLowerCase().includes(needle))
                  .map((t) => (
                    <div
                      key={t.name}
                      className="rp-ds-row"
                      style={{ background: table === t.name ? "var(--primary-soft)" : undefined }}
                      onClick={() => setTable(t.name)}
                    >
                      <Radio checked={table === t.name} />
                      <div className="rp-grow">
                        <b className="rp-mono">{t.name}</b>
                        <span className="rp-muted rp-sm" style={{ marginLeft: 8 }}>
                          {t.comment}
                        </span>
                        <div className="rp-xs rp-muted">
                          {t.rows != null && <>约 {t.rows.toLocaleString()} 行</>}
                          {t.datasets.length > 0 && <> · 已建：{t.datasets.join("、")}</>}
                        </div>
                      </div>
                    </div>
                  ))}
              </div>
            )}
          </>
        ))}
      {step === 1 && (
        <>
          {!cols ? (
            <Spin />
          ) : (
            <DataTable
              inset
              rowKey="name"
              scroll={{ y: 320 }}
              dataSource={cols.columns}
              columns={[
                { title: "字段", dataIndex: "name", render: (v: string) => <span className="rp-mono">{v}</span> },
                { title: "显示名", dataIndex: "label" },
                {
                  title: "类型",
                  dataIndex: "kind",
                  render: (k: ColumnInfo["kind"]) => (
                    <span className="rp-row">
                      <FieldType kind={k} />
                      {k === "time" ? "时间" : k === "number" ? "数值" : "维度"}
                    </span>
                  ),
                },
                {
                  title: "生成求和指标",
                  render: (_: unknown, c: ColumnInfo) =>
                    c.kind === "number" ? (
                      <Checkbox
                        checked={chosen.includes(c.name)}
                        onChange={(e) =>
                          setMetricCols(e.target.checked ? [...chosen, c.name] : chosen.filter((x) => x !== c.name))
                        }
                      >
                        <span className="rp-mono rp-xs">SUM({c.name})</span>
                      </Checkbox>
                    ) : null,
                },
              ]}
            />
          )}
          {cols && !hasTime && (
            <Alert style={{ marginTop: 10 }} type="warning" showIcon message="没有日期字段，时间筛选不会生效" />
          )}
          {cols && hasTime && (
            <div className="rp-row" style={{ marginTop: 12 }}>
              <span className="rp-sm">这张表是</span>
              <Radio.Group value={grain} onChange={(e) => setGrain(e.target.value)}>
                <Radio value="month">按月的</Radio>
                <Radio value="day">按日的</Radio>
              </Radio.Group>
              {needGrain && <span className="rp-xs rp-muted">从表名看不出来，选一个再下一步：选错了图表会按错的粒度汇总</span>}
            </div>
          )}
        </>
      )}
      {step === 2 && (
        <div style={{ display: "grid", gridTemplateColumns: "80px 1fr", gap: 12, alignItems: "start" }}>
          <span className="rp-sm" style={{ paddingTop: 5 }}>名称</span>
          <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} />
          <span className="rp-sm" style={{ paddingTop: 5 }}>描述</span>
          <Input.TextArea rows={2} value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="可选" maxLength={1000} />
          <span className="rp-sm" style={{ paddingTop: 5 }}>权限</span>
          <VisibilityChoice value={vis} onChange={setVis} />
        </div>
      )}
    </Modal>
  );
}
