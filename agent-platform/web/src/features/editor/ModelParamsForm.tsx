"use client";

import { t } from "@/i18n";
import type { ModelInfo, ModelSpecIn } from "@/api/types";
import { Input, InputNumber, Select, Space, Tooltip } from "antd";

import styles from "./studio.module.css";

type Param = ModelInfo["params"][number];
type Params = ModelSpecIn["params"];
type Scalar = Params[string];

function defaultText(p: Param): string {
  if (p.default === undefined || p.default === null) return t("param.unset");
  const raw = String(p.default);
  return t("param.default", { value: p.choice_labels?.[raw] ?? (typeof p.default === "boolean" ? (p.default ? t("param.on") : t("param.off")) : raw) });
}

function ParamInput({
  param: p,
  value,
  onChange,
  disabled,
}: {
  param: Param;
  value: Scalar | undefined;
  onChange: (v: Scalar | undefined) => void;
  disabled?: boolean;
}) {
  const placeholder = defaultText(p);
  if (p.type === "enum") {
    return (
      <Select
        style={{ width: "100%" }}
        allowClear
        disabled={disabled}
        placeholder={placeholder}
        value={value === undefined ? undefined : String(value)}
        onChange={(v: string | undefined) => onChange(v)}
        options={(p.choices ?? []).map((c) => ({ value: String(c), label: p.choice_labels?.[String(c)] ?? String(c) }))}
      />
    );
  }
  if (p.type === "bool") {
    return (
      <Select
        style={{ width: "100%" }}
        allowClear
        disabled={disabled}
        placeholder={placeholder}
        value={value === undefined ? undefined : String(value)}
        onChange={(v: string | undefined) => onChange(v === undefined ? undefined : v === "true")}
        options={[
          { value: "true", label: t("param.on") },
          { value: "false", label: t("param.off") },
        ]}
      />
    );
  }
  if (p.type === "int" || p.type === "float") {
    return (
      <InputNumber
        style={{ width: "100%" }}
        disabled={disabled}
        placeholder={placeholder}
        min={p.minimum ?? undefined}
        max={p.maximum ?? undefined}
        step={p.type === "int" ? 1 : 0.05}
        precision={p.type === "int" ? 0 : undefined}
        value={typeof value === "number" ? value : null}
        onChange={(v) => onChange(v === null ? undefined : Number(v))}
      />
    );
  }
  return (
    <Input
      disabled={disabled}
      placeholder={placeholder}
      value={typeof value === "string" ? value : ""}
      onChange={(e) => onChange(e.target.value || undefined)}
    />
  );
}

export function ModelParamsForm({
  info,
  value,
  onChange,
  disabled,
}: {
  info: ModelInfo | undefined;
  value: Params;
  onChange: (next: Params) => void;
  disabled?: boolean;
}) {
  const params = info?.params ?? [];
  if (!params.length) {
    return <p className={styles.hint}>{t("param.none")}</p>;
  }
  const set = (key: string, v: Scalar | undefined) => {
    const next = { ...value };
    if (v === undefined) delete next[key];
    else next[key] = v;
    onChange(next);
  };
  return (
    <div className={styles.grid2}>
      {params.map((p) => (
        <div key={p.key}>
          <Space size={4} className={styles.label}>
            <Tooltip title={p.description || undefined}>
              <span>{p.label}</span>
            </Tooltip>
          </Space>
          <ParamInput param={p} value={value[p.key]} onChange={(v) => set(p.key, v)} disabled={disabled} />
        </div>
      ))}
    </div>
  );
}
