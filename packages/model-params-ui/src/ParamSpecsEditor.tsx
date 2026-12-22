"use client";

/**
 * 登记模型参数：登记了什么，调用方（Atlas 的智能体、Claude Code……）就能传什么，没登记的模型网关去掉。
 *
 *   通用参数   勾上就是登记；枚举可以只留一部分可选值，数值可以收窄范围；默认值 = 调用方没给时
 *              模型平台补的（不填就不传，用厂商自己的默认）。写成厂商的哪个字段由线路的「参数写法」决定
 *   定制参数   厂商私有的能力：自己起 key，填写到上游请求的字段，原样透传；可以只用于某些账号的线路
 *
 * 受控组件（value / onChange），可以直接放进 antd 的 Form.Item。
 */
import { DataTable } from "@atlas/ui";
import { Button, Checkbox, Input, InputNumber, Select, Space, Tag, Tooltip, Typography } from "antd";

import type { GenericKey, ParamSpec, ParamType } from "./types";

export interface ParamSpecsEditorProps {
  value?: ParamSpec[];
  onChange?: (next: ParamSpec[]) => void;
  /** 通用参数的清单（param-catalog 的 generic） */
  generic: GenericKey[];
  /** 定制参数「只用于哪些账号的线路」可选的账号；不给就不显示这一列（市场模型只有一条上游） */
  accountOptions?: { value: string; label: string }[];
  disabled?: boolean;
}

const TYPE_OPTIONS: { value: ParamType; label: string }[] = [
  { value: "bool", label: "开关" },
  { value: "enum", label: "选项" },
  { value: "int", label: "整数" },
  { value: "float", label: "小数" },
  { value: "string", label: "文字" },
];

const CUSTOM_KEY = /^[a-z][a-z0-9_]{0,63}$/;
const FIELD_PATH = /^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*){0,7}$/;

type Scalar = string | number | boolean;

function numeric(type: ParamType | undefined): boolean {
  return type === "int" || type === "float";
}

/** 默认值的输入：按类型给开关、下拉、数字或文字 */
function DefaultInput({
  type,
  choices,
  value,
  onChange,
  disabled,
}: {
  type: ParamType;
  choices: Scalar[];
  value: Scalar | null | undefined;
  onChange: (v: Scalar | null) => void;
  disabled?: boolean;
}) {
  if (type === "bool") {
    return (
      <Select
        size="small"
        allowClear
        disabled={disabled}
        placeholder="不补"
        style={{ width: 110 }}
        value={value === undefined || value === null ? undefined : String(value)}
        onChange={(v: string | undefined) => onChange(v === undefined ? null : v === "true")}
        options={[
          { value: "true", label: "开" },
          { value: "false", label: "关" },
        ]}
      />
    );
  }
  if (type === "enum") {
    return (
      <Select
        size="small"
        allowClear
        disabled={disabled}
        placeholder="不补"
        style={{ width: 130 }}
        value={(value as string | null | undefined) ?? undefined}
        onChange={(v: string | undefined) => onChange(v ?? null)}
        options={choices.map((c) => ({ value: String(c), label: String(c) }))}
      />
    );
  }
  if (numeric(type)) {
    return (
      <InputNumber
        size="small"
        disabled={disabled}
        placeholder="不补"
        style={{ width: 110 }}
        precision={type === "int" ? 0 : undefined}
        value={typeof value === "number" ? value : null}
        onChange={(v) => onChange(v === null ? null : Number(v))}
      />
    );
  }
  return (
    <Input
      size="small"
      disabled={disabled}
      placeholder="不补"
      style={{ width: 130 }}
      value={(value as string | null | undefined) ?? ""}
      onChange={(e) => onChange(e.target.value || null)}
    />
  );
}

export function ParamSpecsEditor({ value = [], onChange, generic, accountOptions, disabled }: ParamSpecsEditorProps) {
  const byKey = new Map(value.filter((p) => !p.custom).map((p) => [p.key, p]));
  const custom = value.filter((p) => p.custom);
  const emit = (next: ParamSpec[]) => onChange?.(next);

  const setGeneric = (key: string, patch: Partial<ParamSpec> | null) => {
    const rest = value.filter((p) => p.custom || p.key !== key);
    if (patch === null) return emit(rest);
    const current = byKey.get(key) ?? { key };
    // 保持通用参数在前、顺序跟清单一致
    const order = generic.map((g) => g.key);
    const merged = [...rest.filter((p) => !p.custom), { ...current, ...patch }].sort(
      (a, b) => order.indexOf(a.key) - order.indexOf(b.key),
    );
    emit([...merged, ...custom]);
  };
  const setCustom = (index: number, patch: Partial<ParamSpec> | null) => {
    const next = custom.map((p, i) => (i === index ? (patch === null ? null : { ...p, ...patch }) : p)).filter(
      (p): p is ParamSpec => p !== null,
    );
    emit([...value.filter((p) => !p.custom), ...next]);
  };

  return (
    <div>
      <DataTable<GenericKey>
        inset
        rowKey="key"
        dataSource={generic}
        columns={[
          {
            title: "通用参数",
            render: (_, g) => (
              <Checkbox
                disabled={disabled}
                checked={byKey.has(g.key)}
                onChange={(e) => setGeneric(g.key, e.target.checked ? {} : null)}
              >
                <Tooltip title={g.description}>
                  <span>{g.label}</span>
                </Tooltip>{" "}
                <Tag style={{ marginInlineStart: 4 }}>{g.key}</Tag>
              </Checkbox>
            ),
          },
          {
            title: "可选值 / 范围",
            render: (_, g) => {
              const spec = byKey.get(g.key);
              if (!spec) return <Typography.Text type="secondary">没登记，不传</Typography.Text>;
              if (g.type === "enum") {
                return (
                  <Select
                    size="small"
                    mode="multiple"
                    disabled={disabled}
                    style={{ minWidth: 220 }}
                    placeholder="全部"
                    value={(spec.choices as string[] | undefined) ?? []}
                    onChange={(choices: string[]) => {
                      const keep = spec.default !== undefined && spec.default !== null && choices.length > 0;
                      setGeneric(g.key, {
                        choices,
                        default: keep && !choices.includes(String(spec.default)) ? null : spec.default,
                      });
                    }}
                    options={(g.choices ?? []).map((c) => ({ value: c, label: g.choice_labels?.[c] ?? c }))}
                  />
                );
              }
              return (
                <Space size={4}>
                  <InputNumber
                    size="small"
                    disabled={disabled}
                    placeholder={g.minimum === null || g.minimum === undefined ? "最小" : String(g.minimum)}
                    value={spec.minimum ?? null}
                    onChange={(v) => setGeneric(g.key, { minimum: v === null ? null : Number(v) })}
                  />
                  –
                  <InputNumber
                    size="small"
                    disabled={disabled}
                    placeholder={g.maximum === null || g.maximum === undefined ? "最大" : String(g.maximum)}
                    value={spec.maximum ?? null}
                    onChange={(v) => setGeneric(g.key, { maximum: v === null ? null : Number(v) })}
                  />
                </Space>
              );
            },
          },
          {
            title: "默认值",
            width: 150,
            render: (_, g) => {
              const spec = byKey.get(g.key);
              if (!spec) return null;
              const choices = (spec.choices?.length ? spec.choices : g.choices ?? []) as Scalar[];
              return (
                <DefaultInput
                  type={g.type}
                  choices={choices}
                  disabled={disabled}
                  value={spec.default}
                  onChange={(v) => setGeneric(g.key, { default: v })}
                />
              );
            },
          },
        ]}
      />

      <div style={{ marginTop: 12, marginBottom: 4, fontWeight: 500 }}>定制参数</div>
      <Typography.Paragraph type="secondary" style={{ marginBottom: 8 }}>
        厂商私有的能力（如通义的联网搜索 enable_search）：按登记的字段原样写进上游请求。
      </Typography.Paragraph>
      {custom.map((p, i) => {
        const type = p.type ?? "bool";
        const choices = (p.choices ?? []) as Scalar[];
        const keyBad = !!p.key && !CUSTOM_KEY.test(p.key);
        const fieldBad = !!p.field && !FIELD_PATH.test(p.field);
        return (
          <Space key={i} wrap align="start" style={{ display: "flex", marginBottom: 8 }}>
            <Input
              size="small"
              disabled={disabled}
              status={keyBad ? "error" : undefined}
              style={{ width: 140 }}
              placeholder="key，如 enable_search"
              value={p.key}
              onChange={(e) => setCustom(i, { key: e.target.value.trim() })}
            />
            <Input
              size="small"
              disabled={disabled}
              style={{ width: 110 }}
              placeholder="显示名"
              value={p.label ?? ""}
              onChange={(e) => setCustom(i, { label: e.target.value })}
            />
            <Select
              size="small"
              disabled={disabled}
              style={{ width: 80 }}
              value={type}
              onChange={(t: ParamType) => setCustom(i, { type: t, choices: [], minimum: null, maximum: null, default: null })}
              options={TYPE_OPTIONS}
            />
            <Input
              size="small"
              disabled={disabled}
              status={fieldBad ? "error" : undefined}
              style={{ width: 170 }}
              placeholder="写到上游的字段"
              value={p.field ?? ""}
              onChange={(e) => setCustom(i, { field: e.target.value.trim() })}
            />
            {type === "enum" && (
              <Select
                size="small"
                mode="tags"
                disabled={disabled}
                style={{ minWidth: 160 }}
                placeholder="可选值（回车加一个）"
                value={choices.map(String)}
                onChange={(cs: string[]) => setCustom(i, { choices: cs })}
              />
            )}
            {numeric(type) && (
              <Space size={4}>
                <InputNumber
                  size="small"
                  disabled={disabled}
                  placeholder="最小"
                  value={p.minimum ?? null}
                  onChange={(v) => setCustom(i, { minimum: v === null ? null : Number(v) })}
                />
                –
                <InputNumber
                  size="small"
                  disabled={disabled}
                  placeholder="最大"
                  value={p.maximum ?? null}
                  onChange={(v) => setCustom(i, { maximum: v === null ? null : Number(v) })}
                />
              </Space>
            )}
            <DefaultInput
              type={type}
              choices={choices}
              disabled={disabled}
              value={p.default}
              onChange={(v) => setCustom(i, { default: v })}
            />
            {accountOptions && (
              <Select
                size="small"
                mode="multiple"
                disabled={disabled}
                style={{ minWidth: 180 }}
                placeholder="全部线路"
                value={p.accounts ?? []}
                onChange={(accounts: string[]) => setCustom(i, { accounts })}
                options={accountOptions}
              />
            )}
            <Button size="small" type="text" danger disabled={disabled} onClick={() => setCustom(i, null)}>
              删除
            </Button>
          </Space>
        );
      })}
      <Button
        size="small"
        disabled={disabled}
        onClick={() => emit([...value, { key: "", custom: true, type: "bool", field: "" }])}
      >
        加一个定制参数
      </Button>
    </div>
  );
}
