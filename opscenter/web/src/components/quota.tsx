"use client";

/**
 * 份额：改份额的弹窗（默认份额、某个企业的份额共用），开通时给一个系统单独定份额的一行
 * （开通租户、自助注册的注册方案共用）。存储按 GB 填，存的是字节；留空 = 不限。
 */
import { InputNumber, Modal, Segmented, Space } from "antd";
import { useState } from "react";

import { QUOTA_LABEL, SystemIcon, quotaFields, quotaText } from "@/components/common";
import { GB } from "@/lib/format";
import type { Quota, SystemInfo } from "@/lib/types";

/** 界面上的份额：存储按 GB 填，接口里是字节 */
export const quotaForm = (q: Quota): Quota => ({ ...q, ...(q.storage_bytes ? { storage_bytes: q.storage_bytes / GB } : {}) });
export const quotaBody = (q: Quota): Quota => ({ ...q, ...(q.storage_bytes ? { storage_bytes: Math.round(q.storage_bytes * GB) } : {}) });

/** 各系统单独定的份额 {系统编码: 份额}；没在里面的系统用默认份额 */
const eachSystem = (convert: (q: Quota) => Quota) => (all: Record<string, Quota>) =>
  Object.fromEntries(Object.entries(all).map(([system, q]) => [system, convert(q)]));
export const quotasForm = eachSystem(quotaForm);
export const quotasBody = eachSystem(quotaBody);

export function QuotaModal({
  title,
  quota,
  hint,
  onSave,
  onClose,
}: {
  title: string;
  quota: Quota;
  hint: string;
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
      // 出错提示由 onSave 给；弹窗留着让人改
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open title={title} okText="保存" confirmLoading={busy} onCancel={onClose} onOk={() => void save()}>
      <Space direction="vertical" style={{ width: "100%" }}>
        {quotaFields(value).map((k) => (
          <div key={k} className="ops-row">
            <span style={{ width: 130 }}>{QUOTA_LABEL[k]}</span>
            <InputNumber
              min={0}
              placeholder="不限"
              value={value[k]}
              addonAfter={k === "storage_bytes" ? "GB" : undefined}
              onChange={(n) => setValue({ ...value, [k]: n })}
              style={{ flex: 1 }}
            />
          </div>
        ))}
        <span className="ops-sub">{hint}</span>
      </Space>
    </Modal>
  );
}

/** 一个系统的份额：用默认，或单独定（value 里存储是 GB；提交前换成字节） */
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
      <SystemIcon code={system.code} size={24} />
      <b style={{ width: 72 }}>{system.name}</b>
      <Segmented
        size="small"
        value={value ? "own" : "default"}
        onChange={(v) => onChange(v === "default" ? undefined : Object.fromEntries(fields.map((f) => [f, null])))}
        options={[
          { value: "default", label: "用默认" },
          { value: "own", label: "单独定" },
        ]}
      />
      {value ? (
        fields.map((f) => (
          <InputNumber
            key={f}
            size="small"
            min={0}
            placeholder="不限"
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
