"use client";

import { DataTable, errorText } from "@atlas/ui";
import { EffectTag } from "@atlas/mcp-forms-ui";
import { Button, Input, InputNumber, Modal, Select, Typography } from "antd";
import { useState } from "react";

import { type GwServiceDetail, type GwTool, type GwTried, useToolActions } from "@/api/mcp-gateway";
import { Notice } from "@/components/flow/Flow";
import { t } from "@/i18n";
import { Field } from "./AddressFields";
import styles from "./mcp.module.css";
import { argumentsOf, BadJson, isPlain, type Param, paramsOf, type Values } from "./params";
import { isToolError, resultText, type Shown, shownOf } from "./result";
import { aboutTool } from "./words";

interface TryModalProps {
  service: GwServiceDetail;
  tool: GwTool;
  onClose: () => void;
}

export function TryModal({ service, tool, onClose }: TryModalProps) {
  const { call } = useToolActions(service.name);
  const params = paramsOf(tool);
  const [values, setValues] = useState<Values>({});
  const [badJson, setBadJson] = useState<string>();
  const missing = params.some((one) => one.required && (values[one.name] ?? "") === "");

  const run = () => {
    try {
      const args = argumentsOf(params, values);
      setBadJson(undefined);
      call.mutate({ tool: tool.name, args });
    } catch (e) {
      if (!(e instanceof BadJson)) throw e;
      setBadJson(e.param);
    }
  };

  return (
    <Modal
      open
      width={720}
      title={
        <span className={styles.modalTitle}>
          {t("mcp.try")}
          <span className={styles.mono}>{tool.name}</span>
          <EffectTag effect={tool.effect} />
        </span>
      }
      onCancel={onClose}
      footer={[
        <Button key="close" onClick={onClose}>
          {t("common.close")}
        </Button>,
        <Button key="run" type="primary" disabled={missing} loading={call.isPending} onClick={run}>
          {t("mcp.run")}
        </Button>,
      ]}
    >
      <p className={styles.muted}>{aboutTool(tool)}</p>
      {tool.effect !== "read" && (
        <Notice tone="warn" title={tool.effect === "destructive" ? t("mcp.reallyDeletes") : t("mcp.reallyChanges")}>
          {t("mcp.reallyHint")}
        </Notice>
      )}
      {params.map((one) => (
        <Field
          key={one.name}
          label={
            <>
              {one.about || one.name}
              {one.about && <span className={styles.paramName}>{one.name}</span>}
              {!one.required && <span className={styles.faint}>{t("common.optional")}</span>}
            </>
          }
        >
          <ParamInput param={one} value={values[one.name]} onChange={(value) => setValues({ ...values, [one.name]: value })} />
          {badJson === one.name && <div className={styles.bad}>{t("mcp.badJson")}</div>}
        </Field>
      ))}
      {call.error && <Notice tone="stop" title={errorText(call.error)} />}
      {call.data && !call.isPending && <Outcome tried={call.data} />}
    </Modal>
  );
}

function ParamInput({ param, value, onChange }: { param: Param; value: unknown; onChange: (value: unknown) => void }) {
  const label = param.about || param.name;
  if (param.options || param.type === "boolean") {
    const options = param.options ?? [true, false];
    const named = (one: string | number | boolean) => (typeof one === "boolean" ? (one ? t("description.yes") : t("description.no")) : String(one));
    return (
      <Select
        allowClear
        className={styles.wide}
        aria-label={label}
        value={value === undefined ? undefined : options.indexOf(value as string)}
        onChange={(at: number | undefined) => onChange(at === undefined ? undefined : options[at])}
        options={options.map((one, at) => ({ value: at, label: named(one) }))}
      />
    );
  }
  if (param.type === "integer" || param.type === "number")
    return (
      <InputNumber
        className={styles.wide}
        aria-label={label}
        precision={param.type === "integer" ? 0 : undefined}
        value={value as number | undefined}
        onChange={(next) => onChange(next ?? undefined)}
      />
    );
  const text = (value as string | undefined) ?? "";
  if (isPlain(param)) return <Input value={text} aria-label={label} onChange={(e) => onChange(e.target.value)} />;
  return (
    <Input.TextArea
      rows={3}
      className={styles.mono}
      value={text}
      aria-label={label}
      placeholder={param.type === "array" ? "[]" : "{}"}
      onChange={(e) => onChange(e.target.value)}
    />
  );
}

function Outcome({ tried }: { tried: GwTried }) {
  const failed = !!tried.error || isToolError(tried);
  const seconds = Math.max(tried.elapsed_ms / 1000, 0.1).toFixed(1);
  if (failed)
    return (
      <Notice tone="stop" title={tried.error ? tried.error.message : t("mcp.toolFailed")}>
        {!tried.error && <pre className={styles.pre}>{resultText(tried)}</pre>}
        {tried.trace_id && <Typography.Text copyable={{ text: tried.trace_id }}>{t("mcp.traceId", { id: tried.trace_id })}</Typography.Text>}
      </Notice>
    );
  return (
    <>
      <div className={styles.fieldLabel}>
        {t("common.result")}
        <span className={styles.ok}>{t("mcp.tookSeconds", { seconds })}</span>
      </div>
      <Result shown={shownOf(tried)} />
    </>
  );
}

function Result({ shown }: { shown: Shown }) {
  if ("text" in shown) return <pre className={styles.pre}>{shown.text || t("mcp.emptyResult")}</pre>;
  return (
    <DataTable<Record<string, unknown>>
      inset
      rowKey={(row) => shown.rows.indexOf(row)}
      dataSource={shown.rows}
      scroll={{ x: "max-content", y: 300 }}
      columns={shown.columns.map((name) => ({ title: name, render: (_, row) => String(row[name] ?? "—") }))}
    />
  );
}
