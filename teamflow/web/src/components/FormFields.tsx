"use client";

import { Button, Checkbox, Input, InputNumber, Radio, Select } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { emptyValue, FIELD_TYPES } from "@/lib/form";
import type { FieldType, FormField, FormFieldView } from "@/lib/types";

import { PickFilesModal } from "./PickFilesModal";
import { FileChip, Icon, type IconName } from "./ui";

export interface MemberOption {
  account: string;
  name: string;
}

const TYPING: FieldType[] = ["text", "textarea", "url", "number"];

export function FieldIcon({ type, size = 13 }: { type: FieldType; size?: number }) {
  return <Icon name={(FIELD_TYPES[type]?.icon ?? "pencil") as IconName} size={size} />;
}

export function FieldInput({
  field: f,
  value,
  onChange,
  onDone,
  members = [],
  processId,
  disabled,
  invalid,
}: {
  field: FormField;
  value: unknown;
  onChange?: (v: unknown) => void;
  onDone?: (v: unknown) => void;
  members?: MemberOption[];
  processId?: string;
  disabled?: boolean;
  invalid?: boolean;
}) {
  const [picking, setPicking] = useState(false);
  const status = invalid ? ("error" as const) : undefined;
  const pick = (v: unknown) => {
    onChange?.(v);
    onDone?.(v);
  };
  const typed = (v: unknown) => onChange?.(v);
  const blur = () => onDone?.(value);
  const str = (v: unknown) => (typeof v === "string" ? v : v === null || v === undefined ? "" : String(v));
  switch (f.type) {
    case "text":
    case "url":
      return (
        <Input
          value={str(value)}
          disabled={disabled}
          status={status}
          maxLength={f.type === "text" ? f.max_length : undefined}
          placeholder={f.type === "url" ? "https://" : t("form.pleaseFill")}
          onChange={(e) => typed(e.target.value || null)}
          onBlur={blur}
        />
      );
    case "textarea":
      return (
        <Input.TextArea
          value={str(value)}
          disabled={disabled}
          status={status}
          maxLength={f.max_length}
          autoSize={{ minRows: 2, maxRows: 8 }}
          placeholder={t("form.pleaseFill")}
          onChange={(e) => typed(e.target.value || null)}
          onBlur={blur}
        />
      );
    case "number":
      return (
        <span className="row" style={{ gap: 8 }}>
          <InputNumber
            value={typeof value === "number" ? value : value === null || value === undefined || value === "" ? null : Number(value)}
            disabled={disabled}
            status={status}
            min={f.min ?? undefined}
            max={f.max ?? undefined}
            precision={f.precision ?? 0}
            style={{ width: 180 }}
            onChange={(v) => typed(v)}
            onBlur={blur}
          />
          {f.unit && <span className="sm muted">{f.unit}</span>}
        </span>
      );
    case "date":
      return <Input type="date" value={str(value)} disabled={disabled} status={status} style={{ width: 200 }} onChange={(e) => pick(e.target.value || null)} />;
    case "select":
      return (
        <Select
          value={emptyValue(value) ? undefined : str(value)}
          disabled={disabled}
          status={status}
          allowClear
          placeholder={t("form.pleaseChoose")}
          style={{ width: "100%", maxWidth: 360 }}
          options={(f.options ?? []).map((o) => ({ value: o, label: o }))}
          onChange={(v) => pick(v ?? null)}
        />
      );
    case "multiselect":
      return (
        <Checkbox.Group
          value={Array.isArray(value) ? (value as string[]) : []}
          disabled={disabled}
          options={(f.options ?? []).map((o) => ({ value: o, label: o }))}
          onChange={(v) => pick(v.length ? v : null)}
        />
      );
    case "boolean":
      return (
        <Radio.Group value={emptyValue(value) ? undefined : value} disabled={disabled} onChange={(e) => pick(e.target.value)}>
          <Radio.Button value={t("form.yes")}>{t("form.yes")}</Radio.Button>
          <Radio.Button value={t("form.no")}>{t("form.no")}</Radio.Button>
        </Radio.Group>
      );
    case "member":
      return (
        <Select
          mode={f.multiple ? "multiple" : undefined}
          value={emptyValue(value) ? undefined : (value as string | string[])}
          disabled={disabled}
          status={status}
          allowClear
          showSearch
          placeholder={t("form.choosePeople")}
          style={{ width: "100%", maxWidth: 360 }}
          optionFilterProp="label"
          options={members.map((m) => ({ value: m.account, label: t("common.nameWithAccount", { name: m.name, account: m.account }) }))}
          onChange={(v) => pick(v === undefined || (Array.isArray(v) && !v.length) ? null : v)}
        />
      );
    case "file": {
      const paths = Array.isArray(value) ? (value as string[]) : emptyValue(value) ? [] : [str(value)];
      if (!processId) return <div className="sm faint">{disabled ? t("form.chooseFromFlow") : t("form.filesAfterStart")}</div>;
      return (
        <div className="row" style={{ flexWrap: "wrap", gap: 4 }}>
          {paths.map((p) => (
            <span key={p} className="row" style={{ gap: 0 }}>
              <FileChip processId={processId} path={p} />
              {!disabled && (
                <a className="xs faint" title={t("form.removeItem")} onClick={() => pick(f.multiple ? paths.filter((x) => x !== p) : null)}>
                  <Icon name="x" size={12} />
                </a>
              )}
            </span>
          ))}
          {!disabled && (
            <Button size="small" icon={<Icon name="folder" size={13} />} onClick={() => setPicking(true)}>
              {paths.length ? t("form.changeFile") : t("form.chooseFromFlow")}
            </Button>
          )}
          {picking && (
            <PickFilesModal
              processId={processId}
              startDir=""
              picked={paths}
              onClose={() => setPicking(false)}
              onPick={(got) => {
                setPicking(false);
                if (!got.length) return;
                pick(f.multiple ? [...new Set([...paths, ...got])] : got[got.length - 1]!);
              }}
            />
          )}
        </div>
      );
    }
  }
}

export function FieldText({ field: f, processId }: { field: FormFieldView; processId: string }) {
  if (emptyValue(f.value)) return <span className="faint">{t("form.empty")}</span>;
  if (f.type === "file") {
    const paths = Array.isArray(f.value) ? (f.value as string[]) : [String(f.value)];
    return (
      <span className="row" style={{ flexWrap: "wrap", gap: 4 }}>
        {paths.map((p) => (
          <FileChip key={p} processId={processId} path={p} />
        ))}
      </span>
    );
  }
  if (f.type === "url")
    return (
      <a href={String(f.value)} target="_blank" rel="noopener noreferrer">
        {String(f.value)}
      </a>
    );
  if (f.type === "multiselect")
    return (
      <span className="row" style={{ flexWrap: "wrap", gap: 4 }}>
        {(f.value as string[]).map((x) => (
          <span key={x} className="rtag">
            {x}
          </span>
        ))}
      </span>
    );
  return <span style={f.type === "textarea" ? { whiteSpace: "pre-wrap" } : undefined}>{f.text}</span>;
}

export const isTyping = (t: FieldType) => TYPING.includes(t);
