"use client";

import { DataTable } from "@atlas/ui";
import { Button, Checkbox, Input, InputNumber, Select, Space, Tag, Tooltip, Typography } from "antd";

import { t } from "./i18n";
import type { GenericKey, ParamSpec, ParamType } from "./types";

export interface ParamSpecsEditorProps {
  value?: ParamSpec[];
  onChange?: (next: ParamSpec[]) => void;
  generic: GenericKey[];
  accountOptions?: { value: string; label: string }[];
  disabled?: boolean;
}

const TYPE_OPTIONS: { value: ParamType; label: string }[] = [
  { value: "bool", label: t("kind.boolean") },
  { value: "enum", label: t("kind.enum") },
  { value: "int", label: t("kind.integer") },
  { value: "float", label: t("kind.decimal") },
  { value: "string", label: t("kind.string") },
];

const CUSTOM_KEY = /^[a-z][a-z0-9_]{0,63}$/;
const FIELD_PATH = /^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*){0,7}$/;

type Scalar = string | number | boolean;

function numeric(type: ParamType | undefined): boolean {
  return type === "int" || type === "float";
}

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
        placeholder={t("common.none")}
        style={{ width: 110 }}
        value={value === undefined || value === null ? undefined : String(value)}
        onChange={(v: string | undefined) => onChange(v === undefined ? null : v === "true")}
        options={[
          { value: "true", label: t("switch.on") },
          { value: "false", label: t("switch.off") },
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
        placeholder={t("common.none")}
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
        placeholder={t("common.none")}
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
      placeholder={t("common.none")}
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
            title: t("param.common"),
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
            title: t("param.options"),
            render: (_, g) => {
              const spec = byKey.get(g.key);
              if (!spec) return <Typography.Text type="secondary">{t("common.unsupported")}</Typography.Text>;
              if (g.type === "enum") {
                return (
                  <Select
                    size="small"
                    mode="multiple"
                    disabled={disabled}
                    style={{ minWidth: 220 }}
                    placeholder={t("common.all")}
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
                    placeholder={g.minimum === null || g.minimum === undefined ? t("param.min") : String(g.minimum)}
                    value={spec.minimum ?? null}
                    onChange={(v) => setGeneric(g.key, { minimum: v === null ? null : Number(v) })}
                  />
                  –
                  <InputNumber
                    size="small"
                    disabled={disabled}
                    placeholder={g.maximum === null || g.maximum === undefined ? t("param.max") : String(g.maximum)}
                    value={spec.maximum ?? null}
                    onChange={(v) => setGeneric(g.key, { maximum: v === null ? null : Number(v) })}
                  />
                </Space>
              );
            },
          },
          {
            title: t("common.defaultValue"),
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

      <div style={{ marginTop: 12, marginBottom: 8, fontWeight: 500 }}>{t("param.custom")}</div>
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
              placeholder={t("param.nameExample")}
              value={p.key}
              onChange={(e) => setCustom(i, { key: e.target.value.trim() })}
            />
            <Input
              size="small"
              disabled={disabled}
              style={{ width: 110 }}
              placeholder={t("common.displayName")}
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
              placeholder={t("param.upstreamName")}
              value={p.field ?? ""}
              onChange={(e) => setCustom(i, { field: e.target.value.trim() })}
            />
            {type === "enum" && (
              <Select
                size="small"
                mode="tags"
                disabled={disabled}
                style={{ minWidth: 160 }}
                placeholder={t("param.optionsHint")}
                value={choices.map(String)}
                onChange={(cs: string[]) => setCustom(i, { choices: cs })}
              />
            )}
            {numeric(type) && (
              <Space size={4}>
                <InputNumber
                  size="small"
                  disabled={disabled}
                  placeholder={t("param.min")}
                  value={p.minimum ?? null}
                  onChange={(v) => setCustom(i, { minimum: v === null ? null : Number(v) })}
                />
                –
                <InputNumber
                  size="small"
                  disabled={disabled}
                  placeholder={t("param.max")}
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
                placeholder={t("param.allRoutes")}
                value={p.accounts ?? []}
                onChange={(accounts: string[]) => setCustom(i, { accounts })}
                options={accountOptions}
              />
            )}
            <Button size="small" type="text" danger disabled={disabled} onClick={() => setCustom(i, null)}>
              {t("common.delete")}
            </Button>
          </Space>
        );
      })}
      <Button
        size="small"
        disabled={disabled}
        onClick={() => emit([...value, { key: "", custom: true, type: "bool", field: "" }])}
      >
        {t("param.addCustom")}
      </Button>
    </div>
  );
}
