"use client";

import { Select } from "antd";
import { useState } from "react";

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
  const label = (k: GwKeyRef) => `${k.name || k.client_code}${k.status === "blocked" ? "（已停用）" : ""}`;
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
        { label: "用户 Key", options: group("user") },
        { label: "智能体 Key", options: group("client") },
      ].filter((g) => g.options.length)}
      placeholder="输入名字搜索"
      notFoundContent={optionsQ.isPending ? null : "没有找到"}
    />
  );
}
