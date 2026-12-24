"use client";

/**
 * 智能体的模型参数：按模型平台给这个模型登记的参数显示（登记了什么才能填什么）。
 *
 * ★ 只存用户设过的：清空 = 不设，由模型平台按登记补默认值（没有默认值就不传，用厂商自己的默认）。
 * ★ 思考、力度、温度这些通用参数的含义和取值的说法都来自登记（ModelInfo.params），这里不认识具体的 key。
 */
import type { ModelInfo, ModelSpecIn } from "@/api/types";
import { Input, InputNumber, Select, Space, Tooltip } from "antd";

import styles from "./studio.module.css";

type Param = ModelInfo["params"][number];
type Params = ModelSpecIn["params"];
type Scalar = Params[string];

function defaultText(p: Param): string {
  if (p.default === undefined || p.default === null) return "不设（用厂商的默认）";
  const raw = String(p.default);
  return `默认（${p.choice_labels?.[raw] ?? (typeof p.default === "boolean" ? (p.default ? "开" : "关") : raw)}）`;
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
          { value: "true", label: "开" },
          { value: "false", label: "关" },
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
    return <p className={styles.hint}>这个模型没有登记可调的参数（思考、温度这类参数一律用厂商的默认）。</p>;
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
