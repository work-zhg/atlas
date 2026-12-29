"use client";

import { Segmented } from "antd";

import { t } from "@/i18n";

export const BG_SWATCHES = ["#ffffff", "#f6f7f9", "#f8fafc", "#f5f3ff", "#f0f9ff", "#f0fdf4", "#fffbeb", "#fff1f2"];
export const CANVAS_SWATCHES = ["#f6f7f9", "#ffffff", "#eef2f7", "#f5f3ff", "#ecfeff", "#f0fdf4", "#fefce8", "#fdf2f8"];
export const TEXT_SWATCHES = ["#0f172a", "#334155", "#64748b", "#4f46e5", "#0369a1", "#15803d", "#b45309", "#b91c1c"];

export function Swatches({
  colors,
  value,
  onChange,
  allowInherit,
}: {
  colors: string[];
  value: string | undefined;
  onChange: (v: string | undefined) => void;
  allowInherit?: boolean;
}) {
  return (
    <div className="rp-swatches">
      {allowInherit && (
        <button
          type="button"
          className="rp-swatch"
          aria-pressed={value === undefined}
          title={t("style.inherit")}
          onClick={() => onChange(undefined)}
          style={{
            background: "repeating-linear-gradient(45deg,#fff,#fff 3px,#e2e8f0 3px,#e2e8f0 5px)",
          }}
        />
      )}
      {colors.map((c) => (
        <button
          key={c}
          type="button"
          className="rp-swatch"
          aria-pressed={value === c}
          title={c}
          onClick={() => onChange(c)}
          style={{ background: c }}
        />
      ))}
    </div>
  );
}

export function Seg<T extends string | number>({
  value,
  options,
  onChange,
}: {
  value: T | undefined;
  options: [T, string][];
  onChange: (v: T) => void;
}) {
  return (
    <Segmented
      size="small"
      value={value as string | number}
      options={options.map(([v, label]) => ({ value: v, label }))}
      onChange={(v) => onChange(v as T)}
    />
  );
}
