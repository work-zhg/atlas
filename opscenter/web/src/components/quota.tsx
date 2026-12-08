"use client";

/**
 * 份额：改份额的弹窗（默认份额、某个企业的份额共用），开通时给一个系统单独定份额的一行
 * （开通租户、自助注册的注册方案共用）。存储按 GB 填，存的是字节；留空 = 不限。
 */
import { InputNumber, Modal, Segmented, Space } from "antd";
import { useState } from "react";

import { QUOTA_LABEL, SystemIcon, quotaText } from "@/components/common";
import { GB } from "@/lib/format";
import type { Quota, SystemInfo } from "@/lib/types";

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
  onSave: (body: Record<string, number | null>) => Promise<unknown>;
  onClose: () => void;
}) {
  const [value, setValue] = useState<Record<string, number | null>>(() =>
    Object.fromEntries(
      Object.entries(quota).map(([k, v]) => [k, k === "storage_bytes" && v !== null && v !== undefined ? v / GB : (v ?? null)]),
    ),
  );
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    try {
      await onSave(Object.fromEntries(Object.entries(value).map(([k, v]) => [k, v === null ? null : k === "storage_bytes" ? Math.round(v * GB) : v])));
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
        {Object.entries(value).map(([k, v]) => (
          <div key={k} className="ops-row">
            <span style={{ width: 130 }}>{QUOTA_LABEL[k] ?? k}</span>
            <InputNumber
              min={0}
              placeholder="不限"
              value={v}
              addonAfter={k === "storage_bytes" ? "GB" : undefined}
              onChange={(n) => setValue({ ...value, [k]: (n as number | null) ?? null })}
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
  value: Record<string, number | null> | undefined;
  onChange: (q: Record<string, number | null> | undefined) => void;
}) {
  const fields = Object.keys(defaults ?? {});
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
            addonBefore={QUOTA_LABEL[f] ?? f}
            addonAfter={f === "storage_bytes" ? "GB" : undefined}
            onChange={(n) => onChange({ ...value, [f]: n as number | null })}
            style={{ width: f === "storage_bytes" ? 190 : 180 }}
          />
        ))
      ) : (
        <span className="ops-sub">{fields.map((f) => `${QUOTA_LABEL[f] ?? f} ${quotaText(f, defaults?.[f as keyof Quota])}`).join(" · ")}</span>
      )}
    </div>
  );
}
