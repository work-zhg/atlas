"use client";

import { Select } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { type GwKeyRef, useGwKeyOptions } from "@/api/mcp-gateway";
import { useDebounced } from "@atlas/ui";

export function KeySelect({
  value,
  onChange,
  activeOnly = false,
}: {
  value: GwKeyRef | undefined;
  onChange: (key: GwKeyRef) => void;
  activeOnly?: boolean;
}) {
  const [keyword, setKeyword] = useState("");
  const q = useDebounced(keyword.trim(), 300);
  const optionsQ = useGwKeyOptions({ q, status: activeOnly ? "active" : undefined });
  const keys = optionsQ.data ?? [];
  const label = (k: GwKeyRef) => `${k.name || k.client_code}${k.status === "blocked" ? t("gateway.disabledMark") : ""}`;
  const group = (type: GwKeyRef["key_type"]) =>
    keys.filter((k) => k.key_type === type).map((k) => ({ value: k.id, label: label(k) }));

  return (
    <Select
      style={{ width: "100%" }}
      showSearch
      filterOption={false}
      onSearch={setKeyword}
      loading={optionsQ.isFetching}
      labelInValue
      value={value && { value: value.id, label: label(value) }}
      onChange={(v) => {
        const key = keys.find((k) => k.id === v.value);
        if (key) onChange(key);
      }}
      options={[
        { label: t("gateway.userKey"), options: group("user") },
        { label: t("nav.agentKeys"), options: group("client") },
      ].filter((g) => g.options.length)}
      placeholder={t("gateway.searchByName")}
      notFoundContent={optionsQ.isPending ? null : t("common.nothingFound")}
    />
  );
}
