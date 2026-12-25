"use client";

/**
 * 添加 / 修改分析库（报表管理员）：先选类型，再填地址、库、账号；测试连接通过才能保存（服务端再测一次）。
 * Prometheus 不是数据库：没有库名，账号、密码也不一定要。
 * 密码交给 KMS 加密保存，不回显；改的时候不填 = 不改。账号能写数据时提醒换只读账号，不拦。
 */
import { errorText, Icon } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { App, Alert, Button, Input, InputNumber, Modal, Select } from "antd";
import { useEffect, useState } from "react";

import { api } from "@/lib/api";
import { useConnectionKinds } from "@/lib/hooks";
import type { Connection, DbKind, TestReport } from "@/lib/types";


interface Form {
  name: string;
  kind: DbKind;
  host: string;
  port: number | null;
  database: string;
  schema: string;
  ssl_mode: "disable" | "require";
  account: string;
  password: string;
  description: string;
  timeout_s: number | null;
  max_concurrent: number | null;
}

const EMPTY: Form = {
  name: "",
  kind: "postgresql",
  host: "",
  port: null,
  database: "",
  schema: "",
  ssl_mode: "disable",
  account: "",
  password: "",
  description: "",
  timeout_s: null,
  max_concurrent: null,
};

export const KIND_BADGE: Record<string, [string, string]> = {
  postgresql: ["PG", "#336791"],
  doris: ["Doris", "#1677ff"],
  starrocks: ["SR", "#0f766e"],
  mysql: ["MySQL", "#94a3b8"],
  clickhouse: ["CH", "#94a3b8"],
  prometheus: ["Prom", "#c2410c"],
};

export function KindBadge({ kind, size = 34 }: { kind: string; size?: number }) {
  const [text, bg] = KIND_BADGE[kind] ?? [kind.slice(0, 2).toUpperCase(), "#94a3b8"];
  return (
    <span
      style={{ minWidth: size, height: size * 0.8, padding: "0 6px", borderRadius: 6, background: bg, color: "#fff", fontSize: 12, fontWeight: 600, display: "inline-grid", placeItems: "center" }}
    >
      {text}
    </span>
  );
}

function ReportBox({ report, account }: { report: TestReport; account: string }) {
  if (!report.ok) return <Alert type="error" showIcon message="连接失败" description={report.message} />;
  const head = (
    <>
      <b>连接成功</b> · {report.version}
      {report.tables != null && <> · {report.tables} 张表</>}
    </>
  );
  return report.writable ? (
    <Alert type="warning" showIcon message={head} description={`账号「${account}」有写权限，建议使用只读账号`} />
  ) : (
    <Alert type="success" showIcon message={head} />
  );
}

export function ConnectionModal({ open, conn, onClose, onSaved }: { open: boolean; conn: Connection | null; onClose: () => void; onSaved: (c: Connection) => void }) {
  const { data: kinds = [] } = useConnectionKinds();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [picking, setPicking] = useState(true);
  const [f, setF] = useState<Form>(EMPTY);
  const [report, setReport] = useState<TestReport | null>(null);
  const [testing, setTesting] = useState(false);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    setReport(null);
    if (conn) {
      setPicking(false);
      setF({
        name: conn.name,
        kind: conn.kind,
        host: conn.host ?? "",
        port: conn.port,
        database: conn.database ?? "",
        schema: conn.schema ?? "",
        ssl_mode: conn.ssl_mode,
        account: conn.account ?? "",
        password: "",
        description: conn.description ?? "",
        timeout_s: conn.timeout_s,
        max_concurrent: conn.max_concurrent,
      });
    } else {
      setPicking(true);
      setF(EMPTY);
    }
  }, [open, conn]);

  const kind = kinds.find((k) => k.kind === f.kind);
  const prom = f.kind === "prometheus";
  // StarRocks、Doris：连的是前端节点
  const fe = f.kind === "starrocks" || f.kind === "doris";
  const ssl = prom || f.kind === "postgresql";
  const set = (patch: Partial<Form>) => {
    setF((x) => ({ ...x, ...patch }));
    if (!("name" in patch || "description" in patch || "timeout_s" in patch || "max_concurrent" in patch)) setReport(null);
  };
  const body = () => ({
    name: f.name.trim(),
    kind: f.kind,
    host: f.host.trim(),
    port: f.port ?? undefined,
    database: prom ? undefined : f.database.trim(),
    schema: f.kind === "postgresql" ? f.schema.trim() || null : null,
    ssl_mode: ssl ? f.ssl_mode : "disable",
    account: f.account.trim(),
    password: f.password || undefined,
    description: f.description.trim() || null,
    timeout_s: f.timeout_s ?? undefined,
    max_concurrent: f.max_concurrent ?? undefined,
    version: conn?.version,
  });
  // Prometheus 填了用户名才要密码
  const login = f.account.trim() ? !!(conn?.account || f.password) : prom;
  const ready = f.name.trim() && f.host.trim() && (prom || f.database.trim()) && login;

  const test = async () => {
    setTesting(true);
    try {
      setReport(await api.post(conn ? `/connections/${conn.conn_uuid}/test` : "/connections/test", body()));
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setTesting(false);
    }
  };

  const save = async () => {
    setSaving(true);
    try {
      const out = conn
        ? await api.put(`/connections/${conn.conn_uuid}`, body())
        : await api.post("/connections", body());
      await qc.invalidateQueries({ queryKey: ["connections"] });
      message.success(conn ? "已保存" : "已添加");
      onSaved(out.connection);
      onClose();
    } catch (e) {
      if (e instanceof ApiError && e.code === "CONNECTION_TEST_FAILED" && e.details.report) setReport(e.details.report as TestReport);
      else message.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  const row = (label: string, el: React.ReactNode, hint?: string) => (
    <>
      <span className="rp-sm" style={{ paddingTop: 5 }}>{label}</span>
      <div>
        {el}
        {hint && <div className="rp-xs rp-muted" style={{ marginTop: 4 }}>{hint}</div>}
      </div>
    </>
  );

  return (
    <Modal
      title={picking ? "选择类型" : `${conn ? "编辑" : "添加"}分析库 · ${kind?.name ?? f.kind}`}
      open={open}
      onCancel={onClose}
      width={720}
      destroyOnHidden
      footer={
        picking ? null : (
          <div className="rp-row">
            <Button icon={<Icon name="refresh" size={13} />} loading={testing} disabled={!ready} onClick={test}>
              测试连接
            </Button>
            <span className="rp-grow" />
            <Button onClick={onClose}>取消</Button>
            <Button type="primary" loading={saving} disabled={!ready} onClick={save}>
              保存
            </Button>
          </div>
        )
      }
    >
      {picking ? (
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 10 }}>
          {kinds.map((k) => (
            <button
              key={k.kind}
              type="button"
              className="rp-panel rp-row"
              disabled={!k.enabled}
              style={{ padding: 14, textAlign: "left", cursor: k.enabled ? "pointer" : "not-allowed", opacity: k.enabled ? 1 : 0.55, background: "var(--bg-1)" }}
              onClick={() => {
                set({ kind: k.kind as DbKind, port: k.port });
                setPicking(false);
              }}
            >
              <KindBadge kind={k.kind} />
              <b className="rp-grow">{k.name}</b>
              {!k.enabled && <span className="rp-pill">即将支持</span>}
            </button>
          ))}
        </div>
      ) : (
        <>
          {!conn && (
            <div className="rp-row rp-sm" style={{ marginBottom: 12, justifyContent: "flex-end" }}>
              <Button type="link" size="small" onClick={() => setPicking(true)}>
                更换类型
              </Button>
            </div>
          )}
          <div style={{ display: "grid", gridTemplateColumns: "100px 1fr", gap: 12, alignItems: "start" }}>
            {row("名称", <Input value={f.name} maxLength={100} onChange={(e) => set({ name: e.target.value })} placeholder="如 经营分析库" />)}
            {row(
              fe ? "FE 地址" : "地址",
              <Input value={f.host} onChange={(e) => set({ host: e.target.value })} placeholder="域名或 IP" />,
            )}
            {row(
              fe ? "查询端口" : "端口",
              <InputNumber min={1} max={65535} value={f.port} onChange={(v) => set({ port: v })} placeholder={String(kind?.port ?? "")} style={{ width: 140 }} />,
            )}
            {!prom && row("数据库", <Input value={f.database} onChange={(e) => set({ database: e.target.value })} />)}
            {f.kind === "postgresql" &&
              row("Schema", <Input value={f.schema} onChange={(e) => set({ schema: e.target.value })} placeholder="public" />)}
            {ssl &&
              row(
                "加密传输",
                <Select
                  value={f.ssl_mode}
                  onChange={(v) => set({ ssl_mode: v })}
                  style={{ width: 200 }}
                  options={[
                    { value: "disable", label: "不加密" },
                    { value: "require", label: prom ? "HTTPS" : "要求加密（SSL）" },
                  ]}
                />,
              )}
            {row("用户名", <Input value={f.account} onChange={(e) => set({ account: e.target.value })} autoComplete="off" placeholder={prom ? "没有登录就不填" : ""} />)}
            {row(
              "密码",
              <Input.Password
                value={f.password}
                onChange={(e) => set({ password: e.target.value })}
                autoComplete="new-password"
                placeholder={conn ? "不修改请留空" : ""}
              />,
            )}
            {row("描述", <Input value={f.description} maxLength={500} onChange={(e) => set({ description: e.target.value })} placeholder="可选" />)}
            {row(
              "查询超时",
              <span className="rp-row rp-sm">
                <InputNumber min={1} value={f.timeout_s} onChange={(v) => set({ timeout_s: v })} placeholder="默认" style={{ width: 100 }} />秒
              </span>,
            )}
            {row(
              "并发上限",
              <InputNumber min={1} value={f.max_concurrent} onChange={(v) => set({ max_concurrent: v })} placeholder="默认" style={{ width: 100 }} />,
            )}
          </div>
          {report && (
            <div style={{ marginTop: 14 }}>
              <ReportBox report={report} account={f.account} />
            </div>
          )}
        </>
      )}
    </Modal>
  );
}
