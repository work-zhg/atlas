"use client";

/**
 * 流程表单字段的输入和显示：发起弹窗、流程概览的表单卡片、步骤页的交付表单、编排器的预览共用。
 *
 * ★ 值都是接口的写法（读表单的 input）：成员写账号、是否写「是 / 否」、文件写流程空间里的路径。
 * ★ onChange 每次变都调；onDone 是「填完了」：选择类的控件选了就调，打字的失焦时调（步骤页据此保存）。
 */
import { Button, Checkbox, Input, InputNumber, Radio, Select } from "antd";
import { useState } from "react";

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
  /** 选文件要从这条流程的文件里选；没有（发起时、编排器预览）就不能选 */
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
          placeholder={f.type === "url" ? "https://" : "请填写"}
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
          placeholder="请填写"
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
          placeholder="请选择"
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
          <Radio.Button value="是">是</Radio.Button>
          <Radio.Button value="否">否</Radio.Button>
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
          placeholder="选团队里的人"
          style={{ width: "100%", maxWidth: 360 }}
          optionFilterProp="label"
          options={members.map((m) => ({ value: m.account, label: `${m.name}（${m.account}）` }))}
          onChange={(v) => pick(v === undefined || (Array.isArray(v) && !v.length) ? null : v)}
        />
      );
    case "file": {
      const paths = Array.isArray(value) ? (value as string[]) : emptyValue(value) ? [] : [str(value)];
      if (!processId) return <div className="sm faint">{disabled ? "从流程文件里选" : "发起后才能选：那时流程里还没有文件"}</div>;
      return (
        <div className="row" style={{ flexWrap: "wrap", gap: 4 }}>
          {paths.map((p) => (
            <span key={p} className="row" style={{ gap: 0 }}>
              <FileChip processId={processId} path={p} />
              {!disabled && (
                <a className="xs faint" title="去掉" onClick={() => pick(f.multiple ? paths.filter((x) => x !== p) : null)}>
                  <Icon name="x" size={12} />
                </a>
              )}
            </span>
          ))}
          {!disabled && (
            <Button size="small" icon={<Icon name="folder" size={13} />} onClick={() => setPicking(true)}>
              {paths.length ? "换文件" : "从流程文件里选"}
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

/** 一个字段的值（只读）：文件画成可点的文件，链接可点，多行文本保留换行 */
export function FieldText({ field: f, processId }: { field: FormFieldView; processId: string }) {
  if (emptyValue(f.value)) return <span className="faint">未填</span>;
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
