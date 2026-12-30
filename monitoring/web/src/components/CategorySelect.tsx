"use client";

import { Select } from "antd";

import { t } from "@/i18n";
import { useMe } from "@/lib/hooks";

export function CategorySelect({ value, onChange }: { value: string | undefined; onChange: (value: string | undefined) => void }) {
  const { data: me } = useMe();
  if (!me || me.categories.length < 2) return null;
  return (
    <Select
      allowClear
      value={value}
      onChange={onChange}
      placeholder={t("category.all")}
      popupMatchSelectWidth={false}
      style={{ minWidth: 130 }}
      options={me.categories.map((c) => ({ value: c.key, label: c.title }))}
    />
  );
}
