"use client";

import { errorText, FormDrawer } from "@atlas/ui";
import { ApiError } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { Alert, App, Button, Collapse, Form, Input, InputNumber, Select } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { useConnectionKinds } from "@/lib/hooks";
import type { Connection, DbKind, SslMode, TestReport } from "@/lib/types";

interface Values {
  name: string;
  kind: DbKind;
  host: string;
  port?: number | null;
  database?: string;
  schema?: string;
  ssl_mode: SslMode;
  account?: string;
  password?: string;
  description?: string;
  timeout_s?: number | null;
  max_concurrent?: number | null;
}

const LIMITS = new Set(["name", "description", "timeout_s", "max_concurrent"]);

function Report({ report, account }: { report: TestReport; account?: string }) {
  if (!report.ok) return <Alert type="error" showIcon message={t("source.connectFailed")} description={report.message} />;
  const seen = [report.version, report.tables !== null && t("source.tableCount", { count: report.tables })].filter(Boolean).join(" · ");
  return (
    <Alert
      type={report.writable ? "warning" : "success"}
      showIcon
      message={t("source.connected")}
      description={
        <>
          {seen}
          {report.writable && <div>{t("source.accountCanWrite", { account })}</div>}
        </>
      }
    />
  );
}

export function ConnectionForm({ conn, onClose }: { conn: Connection | null; onClose: () => void }) {
  const { data: kinds = [] } = useConnectionKinds();
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [form] = Form.useForm<Values>();
  const kind = Form.useWatch("kind", form) ?? conn?.kind ?? "postgresql";
  const account = Form.useWatch("account", form);
  const [report, setReport] = useState<TestReport | null>(null);
  const [testing, setTesting] = useState(false);
  const [saving, setSaving] = useState(false);

  const prom = kind === "prometheus";
  const fe = kind === "starrocks" || kind === "doris";
  const ssl = prom || kind === "postgresql";
  const text = (v?: string) => v?.trim() || null;

  const bodyOf = (v: Values) => ({
    name: v.name.trim(),
    kind: v.kind,
    host: v.host.trim(),
    port: v.port ?? undefined,
    database: prom ? undefined : v.database!.trim(),
    schema: kind === "postgresql" ? text(v.schema) : null,
    ssl_mode: ssl ? v.ssl_mode : "disable",
    account: v.account?.trim() ?? "",
    password: v.password || undefined,
    description: text(v.description),
    timeout_s: v.timeout_s ?? undefined,
    max_concurrent: v.max_concurrent ?? undefined,
    version: conn?.version,
  });

  const test = async () => {
    const v = await form.validateFields().catch(() => null);
    if (!v) return;
    setTesting(true);
    try {
      setReport(await api.post(conn ? `/connections/${conn.conn_uuid}/test` : "/connections/test", bodyOf({ ...form.getFieldsValue(true), ...v })));
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setTesting(false);
    }
  };

  const save = async (v: Values) => {
    setSaving(true);
    const body = bodyOf({ ...form.getFieldsValue(true), ...v });
    try {
      await (conn ? api.put(`/connections/${conn.conn_uuid}`, body) : api.post("/connections", body));
      await qc.invalidateQueries({ queryKey: ["connections"] });
      message.success(t("common.saved"));
      onClose();
    } catch (e) {
      if (e instanceof ApiError && e.code === "CONNECTION_TEST_FAILED" && e.details.report) setReport(e.details.report as TestReport);
      else message.error(errorText(e));
    } finally {
      setSaving(false);
    }
  };

  const required = (label: string) => [{ required: true, whitespace: true, message: t("text.enterField", { label }) }];

  return (
    <FormDrawer
      title={conn ? t("source.edit") : t("source.new")}
      busy={saving}
      onClose={onClose}
      onSubmit={() => form.submit()}
      notice={report && <Report report={report} account={account} />}
      extra={
        <Button loading={testing} onClick={() => void test()}>
          {t("common.testConnection")}
        </Button>
      }
    >
      <Form<Values>
        form={form}
        layout="vertical"
        initialValues={{
          name: conn?.name,
          kind: conn?.kind ?? "postgresql",
          host: conn?.host ?? undefined,
          port: conn?.port,
          database: conn?.database ?? undefined,
          schema: conn?.schema ?? undefined,
          ssl_mode: conn?.ssl_mode ?? "disable",
          account: conn?.account ?? undefined,
          description: conn?.description ?? undefined,
          timeout_s: conn?.timeout_s,
          max_concurrent: conn?.max_concurrent,
        }}
        onValuesChange={(changed: Partial<Values>) => {
          if (Object.keys(changed).some((k) => !LIMITS.has(k))) setReport(null);
        }}
        onFinish={(v) => void save(v)}
      >
        <Form.Item name="name" label={t("common.name")} rules={required(t("common.name"))}>
          <Input maxLength={100} />
        </Form.Item>
        <Form.Item name="kind" label={t("common.type")}>
          <Select
            disabled={!!conn}
            onChange={() => form.setFieldsValue({ port: null })}
            options={kinds.map((k) => ({ value: k.kind as DbKind, label: k.enabled ? k.name : t("source.comingSoon", { name: k.name }), disabled: !k.enabled }))}
          />
        </Form.Item>
        <div className="rp-host">
          <Form.Item name="host" label={fe ? t("source.feAddress") : t("common.address")} rules={required(t("common.address"))}>
            <Input placeholder={t("source.hostHint")} />
          </Form.Item>
          <Form.Item name="port" label={fe ? t("source.queryPort") : t("source.port")}>
            <InputNumber min={1} max={65535} placeholder={String(kinds.find((k) => k.kind === kind)?.port ?? "")} style={{ width: "100%" }} />
          </Form.Item>
        </div>
        {!prom && (
          <Form.Item name="database" label={t("source.database")} rules={required(t("source.database"))}>
            <Input />
          </Form.Item>
        )}
        {kind === "postgresql" && (
          <Form.Item name="schema" label="Schema">
            <Input placeholder="public" />
          </Form.Item>
        )}
        {ssl && (
          <Form.Item name="ssl_mode" label={t("source.encryption")}>
            <Select
              options={[
                { value: "disable", label: t("source.noEncryption") },
                { value: "require", label: prom ? "HTTPS" : "SSL" },
              ]}
            />
          </Form.Item>
        )}
        <Form.Item name="account" label={t("common.username")} tooltip={t("source.preferReadOnly")} rules={prom ? undefined : required(t("common.username"))}>
          <Input autoComplete="off" />
        </Form.Item>
        <Form.Item name="password" label={t("common.password")} rules={[{ required: conn ? !conn.account && !!account : !prom || !!account, message: t("source.enterPassword") }]}>
          <Input.Password autoComplete="new-password" placeholder={conn?.account ? t("source.keepPassword") : undefined} />
        </Form.Item>
        <Form.Item name="description" label={t("common.description")}>
          <Input maxLength={500} />
        </Form.Item>
        <Collapse
          ghost
          size="small"
          style={{ margin: "0 -12px 16px" }}
          items={[
            {
              key: "limits",
              label: t("common.advancedSettings"),
              forceRender: true,
              children: (
                <div className="rp-cols">
                  <Form.Item name="timeout_s" label={t("source.timeout")}>
                    <InputNumber min={1} suffix={t("source.secondUnit")} placeholder={t("text.default")} style={{ width: "100%" }} />
                  </Form.Item>
                  <Form.Item name="max_concurrent" label={t("source.concurrency")}>
                    <InputNumber min={1} placeholder={t("text.default")} style={{ width: "100%" }} />
                  </Form.Item>
                </div>
              ),
            },
          ]}
        />
      </Form>
    </FormDrawer>
  );
}
