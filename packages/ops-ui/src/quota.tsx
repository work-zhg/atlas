"use client";

import { InputNumber, Modal, Segmented, Space } from "antd";
import { useState } from "react";

import { t } from "./i18n";
import { NO_WRITE, QUOTA_LABEL, quotaFields, quotaText } from "./common";
import { GB } from "./format";
import type { Quota, SystemInfo } from "./types";

export const quotaForm = (q: Quota): Quota => ({ ...q, ...(q.storage_bytes ? { storage_bytes: q.storage_bytes / GB } : {}) });
export const quotaBody = (q: Quota): Quota => ({ ...q, ...(q.storage_bytes ? { storage_bytes: Math.round(q.storage_bytes * GB) } : {}) });

const eachSystem = (convert: (q: Quota) => Quota) => (all: Record<string, Quota>) =>
  Object.fromEntries(Object.entries(all).map(([system, q]) => [system, convert(q)]));
export const quotasForm = eachSystem(quotaForm);
export const quotasBody = eachSystem(quotaBody);

export function QuotaModal({
  title,
  quota,
  readOnly = false,
  onSave,
  onClose,
}: {
  title: string;
  quota: Quota;
  readOnly?: boolean;
  onSave: (body: Quota) => Promise<unknown>;
  onClose: () => void;
}) {
  const [value, setValue] = useState<Quota>(() => quotaForm(quota));
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    try {
      await onSave(quotaBody(value));
      onClose();
    } catch {
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal
      open
      title={title}
      okText={t("common.save")}
      okButtonProps={{ disabled: readOnly, title: readOnly ? NO_WRITE : undefined }}
      confirmLoading={busy}
      onCancel={onClose}
      onOk={() => void save()}
    >
      <Space direction="vertical" style={{ width: "100%" }}>
        {quotaFields(value).map((k) => (
          <div key={k} className="ops-row">
            <span style={{ width: 130 }}>{QUOTA_LABEL[k]}</span>
            <InputNumber
              min={0}
              placeholder={t("quota.emptyIsUnlimited")}
              disabled={readOnly}
              value={value[k]}
              addonAfter={k === "storage_bytes" ? "GB" : undefined}
              onChange={(n) => setValue({ ...value, [k]: n })}
              style={{ flex: 1 }}
            />
          </div>
        ))}
      </Space>
    </Modal>
  );
}

export function QuotaEditor({
  system,
  defaults,
  value,
  onChange,
}: {
  system: SystemInfo;
  defaults: Quota | undefined;
  value: Quota | undefined;
  onChange: (q: Quota | undefined) => void;
}) {
  const fields = quotaFields(defaults ?? {});
  return (
    <div className="ops-quota-row">
      <b style={{ width: 72 }}>{system.name}</b>
      <Segmented
        size="small"
        value={value ? "own" : "default"}
        onChange={(v) => onChange(v === "default" ? undefined : Object.fromEntries(fields.map((f) => [f, null])))}
        options={[
          { value: "default", label: t("quota.default") },
          { value: "own", label: t("common.custom") },
        ]}
      />
      {value ? (
        fields.map((f) => (
          <InputNumber
            key={f}
            size="small"
            min={0}
            placeholder={t("common.unlimited")}
            value={value[f] ?? null}
            addonBefore={QUOTA_LABEL[f]}
            addonAfter={f === "storage_bytes" ? "GB" : undefined}
            onChange={(n) => onChange({ ...value, [f]: n })}
            style={{ width: f === "storage_bytes" ? 190 : 180 }}
          />
        ))
      ) : (
        <span className="ops-sub">{fields.map((f) => `${QUOTA_LABEL[f]} ${quotaText(f, defaults?.[f])}`).join(" · ")}</span>
      )}
    </div>
  );
}
