"use client";

/** 选一把 API Key：输入名字在后端搜（一个企业可能有几百把），分成用户 Key、智能体 Key 两组。 */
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
  /** 只列正常的（试调）；缺省也列已停用的（授权保留，启用后生效） */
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
      // labelInValue：搜索换了一批选项后，选中的那把照样显示名字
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
