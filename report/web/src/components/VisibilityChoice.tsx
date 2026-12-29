"use client";

import { Radio } from "antd";

import { t } from "@/i18n";
import type { Visibility } from "@/lib/types";

export function VisibilityChoice({ value, onChange }: { value: Visibility; onChange: (v: Visibility) => void }) {
  return (
    <Radio.Group value={value} onChange={(e) => onChange(e.target.value)} style={{ display: "flex", flexDirection: "column", gap: 8 }}>
      <Radio value="private">
        <b>{t("dataset.private")}</b>
        <span className="rp-xs rp-muted" style={{ marginLeft: 8 }}>{t("dataset.privateNoteShort")}</span>
      </Radio>
      <Radio value="public">
        <b>{t("dataset.public")}</b>
        <span className="rp-xs rp-muted" style={{ marginLeft: 8 }}>{t("dataset.publicNote")}</span>
      </Radio>
    </Radio.Group>
  );
}
