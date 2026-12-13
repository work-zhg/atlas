"use client";

/**
 * 新建数据集（报表管理员）：① 选分析库和表 ② 按库里的类型和注释预填的字段，勾上的数值字段建成 SUM 指标
 * ③ 名称、说明、谁能看（默认私有：口径确认没问题再公开；私有的在用户中心登记，授权在用户中心做）。
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Alert, Button, Checkbox, Empty, Input, Modal, Radio, Select, Spin, Steps, Table } from "antd";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { useConnections, useTables } from "@/lib/hooks";
import type { ColumnInfo, Dataset, Visibility } from "@/lib/types";

import { FieldType, errorText } from "./common";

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
  const { data: conns = [] } = useConnections(open);
  const [step, setStep] = useState(0);
  const [conn, setConn] = useState<string | undefined>(initialConn);
  const [table, setTable] = useState<string | undefined>(initialTable);
  const [q, setQ] = useState("");
  const [metricCols, setMetricCols] = useState<string[] | null>(null);
  const [name, setName] = useState("");
  const [desc, setDesc] = useState("");
  const [vis, setVis] = useState<Visibility>("private");
  const [grain, setGrain] = useState<"month" | "day">("month");
  const [saving, setSaving] = useState(false);
  const { message } = App.useApp();
  const qc = useQueryClient();
  const router = useRouter();
  const { data: tables, isLoading: loadingTables, error: tablesError } = useTables(conn);
  const { data: cols } = useQuery({
    queryKey: ["columns", conn, table],
    queryFn: () => api.get<{ columns: ColumnInfo[] }>(`/connections/${conn}/tables/${table}`),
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
    }
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!conn && conns[0]) setConn(conns[0].conn_uuid);
  }, [conns, conn]);

  const info = tables?.find((t) => t.name === table);
  useEffect(() => {
    if (step === 2 && !name && info) setName(info.comment.replace(/[（(].*?[）)]/g, "").trim() || info.name);
    if (step === 1 && table) setGrain(/(_d|_day|_daily)$/i.test(table) ? "day" : "month");
  }, [step]); // eslint-disable-line react-hooks/exhaustive-deps

  const numeric = (cols?.columns ?? []).filter((c) => c.kind === "number").map((c) => c.name);
  const chosen = metricCols ?? numeric;
  const hasTime = (cols?.columns ?? []).some((c) => c.kind === "time");

  const create = async () => {
    setSaving(true);
    try {
      const ds = await api.post<Dataset>("/datasets", {
        conn_uuid: conn,
        table,
        name: name.trim() || undefined,
        description: desc.trim() || undefined,
        visibility: vis,
        time_grain: hasTime ? grain : undefined,
        metric_columns: chosen,
      });
      await qc.invalidateQueries({ queryKey: ["datasets"] });
      message.success(vis === "private" ? "已创建（私有）：去用户中心授权后别人才能看数" : "已创建（公开）");
      onClose();
      router.push(`/datasets/${ds.dataset_uuid}`);
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  const foot =
    step === 0 ? (
      <>
        <Button onClick={onClose}>取消</Button>
        <Button type="primary" disabled={!table} onClick={() => setStep(1)}>
          下一步
        </Button>
      </>
    ) : step === 1 ? (
      <>
        <Button onClick={() => setStep(0)}>上一步</Button>
        <Button type="primary" disabled={!cols} onClick={() => setStep(2)}>
          下一步
        </Button>
      </>
    ) : (
      <>
        <Button onClick={() => setStep(1)}>上一步</Button>
        <Button type="primary" loading={saving} onClick={create}>
          创建数据集
        </Button>
      </>
    );

  return (
    <Modal title="新建数据集" open={open} onCancel={onClose} width={760} footer={foot} destroyOnHidden>
      <Steps size="small" current={step} items={[{ title: "选一张表" }, { title: "字段和指标" }, { title: "名称和谁能看" }]} style={{ marginBottom: 16 }} />
      {step === 0 &&
        (conns.length === 0 ? (
          <Empty description="还没有分析库：数据集是分析库里的一张表，先添加一个分析库" />
        ) : (
          <>
            <div className="rp-sm rp-muted" style={{ marginBottom: 10 }}>
              一个数据集只对应一张表；需要几张表关联的，先在库里做成宽表。
            </div>
            <div className="rp-row" style={{ marginBottom: 10 }}>
              <Select
                style={{ width: 260 }}
                value={conn}
                onChange={(v) => {
                  setConn(v);
                  setTable(undefined);
                }}
                options={conns.map((c) => ({ value: c.conn_uuid, label: `${c.name}（${c.kind_text}）` }))}
              />
              <Input allowClear placeholder="搜表名、注释" value={q} onChange={(e) => setQ(e.target.value)} />
            </div>
            {tablesError && <Alert type="error" showIcon message={errorText(tablesError)} />}
            {loadingTables ? (
              <Spin />
            ) : (
              <div style={{ maxHeight: 360, overflow: "auto" }} className="rp-panel">
                {(tables ?? [])
                  .filter((t) => !q || t.name.includes(q) || t.comment.includes(q))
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
                          {t.datasets.length > 0 && <> · 已有数据集：{t.datasets.join("、")}</>}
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
          <div className="rp-sm rp-muted" style={{ marginBottom: 10 }}>
            按库里的类型和字段注释先填好，建好后还能改。数值字段只能经指标使用，勾上的会建成 <code>SUM(字段)</code> 指标。
          </div>
          {!cols ? (
            <Spin />
          ) : (
            <Table
              size="small"
              rowKey="name"
              pagination={false}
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
                  title: "建成指标",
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
            <Alert style={{ marginTop: 10 }} type="warning" showIcon message="这张表没有日期字段：看板的时间筛选对它不起作用。" />
          )}
          {cols && hasTime && (
            <div className="rp-row" style={{ marginTop: 12 }}>
              <span className="rp-sm">数据按什么更新</span>
              <Radio.Group value={grain} onChange={(e) => setGrain(e.target.value)}>
                <Radio value="month">按月</Radio>
                <Radio value="day">按日</Radio>
              </Radio.Group>
              <span className="rp-xs rp-muted">决定看板的时间筛选给按月还是按日的范围</span>
            </div>
          )}
        </>
      )}
      {step === 2 && (
        <div style={{ display: "grid", gridTemplateColumns: "80px 1fr", gap: 12, alignItems: "start" }}>
          <span className="rp-sm" style={{ paddingTop: 5 }}>名称</span>
          <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={100} />
          <span className="rp-sm" style={{ paddingTop: 5 }}>说明</span>
          <Input.TextArea rows={2} value={desc} onChange={(e) => setDesc(e.target.value)} placeholder="口径、来源，给出图的人看" maxLength={1000} />
          <span className="rp-sm" style={{ paddingTop: 5 }}>谁能看</span>
          <Radio.Group value={vis} onChange={(e) => setVis(e.target.value)} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
            <Radio value="private">
              <b>私有</b>
              <span className="rp-xs rp-muted" style={{ marginLeft: 8 }}>在用户中心授权给谁，谁能看数</span>
            </Radio>
            <Radio value="public">
              <b>公开</b>
              <span className="rp-xs rp-muted" style={{ marginLeft: 8 }}>企业里所有人都能看数</span>
            </Radio>
          </Radio.Group>
          <span />
          <span className="rp-xs rp-muted">默认私有：口径确认没问题再公开。私有数据集会在用户中心登记成「报表数据集」，你是它的所有者。</span>
        </div>
      )}
    </Modal>
  );
}
