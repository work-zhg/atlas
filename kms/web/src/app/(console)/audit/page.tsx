"use client";

/**
 * 审计：每一次加密、解密、换新和管理操作，包括被拒的；不记明文和密文。要操作码 kms:audit。
 * 筛选：类别（加解密 / 管理）、结果、密钥、调用方、关键词（人、请求号、租户）；默认最近 7 天。
 * 链接可以带 ?key=、?caller=、?outcome=bad（列表页的「被拒 / 失败」、调用方页签的「看审计」）。
 */
import { ListToolbar, PAGE_SIZE, PageHead, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Segmented, Select } from "antd";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { AuditLocked, AuditTable } from "@/components/AuditTable";
import { api } from "@/lib/api";
import { useMe } from "@/lib/session";
import type { AuditPage as Page, KeyList } from "@/lib/types";

export default function AuditPage() {
  return (
    <Suspense>
      <Audit />
    </Suspense>
  );
}

function Audit() {
  const search = useSearchParams();
  const { data: me } = useMe();
  const [category, setCategory] = useState("");
  const [outcome, setOutcome] = useState(search.get("outcome") ?? "");
  const [key, setKey] = useState(search.get("key") ?? "");
  const [caller, setCaller] = useState(search.get("caller") ?? "");
  const [kw, setKw] = useState("");
  const q = useDebounced(kw.trim(), 300);
  const { page, pagination } = usePaging([category, outcome, key, caller, q].join(" "));
  const can = !!me?.can_audit;

  const list = useQuery({
    queryKey: ["audit", category, outcome, key, caller, q, page],
    queryFn: () => api.get<Page>("/audit", { category, outcome, key, caller, q, page, size: PAGE_SIZE }),
    enabled: can,
  });
  const callers = useQuery({ queryKey: ["audit-callers"], queryFn: () => api.get<string[]>("/audit/callers"), enabled: can });
  const keys = useQuery({ queryKey: ["keys"], queryFn: () => api.get<KeyList>("/keys"), enabled: can });

  if (!can) return <AuditLocked />;

  return (
    <>
      <PageHead title="审计" sub="每一次加密、解密、换新和管理操作，包括被拒的；不记明文和密文。保留 180 天" />
      <ListToolbar extra={<span className="kms-sm kms-muted">最近 7 天 · {list.data?.total ?? 0} 条</span>}>
        <SearchInput placeholder="人、请求号或租户" width={220} value={kw} onChange={setKw} />
        <Segmented
          value={category}
          onChange={(v) => setCategory(v as string)}
          options={[
            { value: "", label: "全部" },
            { value: "crypto", label: "加解密" },
            { value: "admin", label: "管理" },
          ]}
        />
        <Segmented
          value={outcome}
          onChange={(v) => setOutcome(v as string)}
          options={[
            { value: "", label: "全部结果" },
            { value: "ok", label: "成功" },
            { value: "bad", label: "被拒 / 失败" },
          ]}
        />
        <Select
          value={key}
          onChange={setKey}
          style={{ width: 200 }}
          showSearch
          options={[{ value: "", label: "全部密钥" }, ...(keys.data?.items ?? []).map((k) => ({ value: k.code, label: k.code }))]}
        />
        <Select
          value={caller}
          onChange={setCaller}
          style={{ width: 170 }}
          showSearch
          options={[{ value: "", label: "全部调用方" }, ...(callers.data ?? []).map((c) => ({ value: c, label: c }))]}
        />
      </ListToolbar>
      <AuditTable
        rows={list.data?.items ?? []}
        loading={list.isLoading}
        listedCallers={new Set(keys.data?.callers ?? [])}
        error={list.error}
        onRetry={() => void list.refetch()}
        pagination={pagination(list.data?.total)}
      />
    </>
  );
}
