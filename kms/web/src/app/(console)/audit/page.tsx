"use client";

/**
 * 审计：每一次加密、解密、换新和管理操作，包括被拒的；不记明文和密文。要操作码 kms:audit。
 * 筛选：类别（加解密 / 管理）、结果、密钥、调用方、关键词（人、请求号、租户）；默认最近 7 天。
 * 链接可以带 ?key=、?caller=、?outcome=bad（列表页的「被拒 / 失败」、调用方页签的「看审计」）。
 */
import { useQuery } from "@tanstack/react-query";
import { Input, Segmented, Select } from "antd";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { AuditLocked, AuditTable } from "@/components/AuditTable";
import { ErrorBox, PageHead } from "@/components/common";
import { Icon } from "@/components/Icon";
import { api } from "@/lib/api";
import { useMe } from "@/lib/session";
import type { AuditPage as Page, KeyList } from "@/lib/types";

const SIZE = 50;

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
  const [q, setQ] = useState("");
  const [page, setPage] = useState(1);
  const can = !!me?.can_audit;

  const list = useQuery({
    queryKey: ["audit", category, outcome, key, caller, q, page],
    queryFn: () => api.get<Page>("/audit", { category, outcome, key, caller, q, page, size: SIZE }),
    enabled: can,
  });
  const callers = useQuery({ queryKey: ["audit-callers"], queryFn: () => api.get<string[]>("/audit/callers"), enabled: can });
  const keys = useQuery({ queryKey: ["keys"], queryFn: () => api.get<KeyList>("/keys"), enabled: can });

  if (!can) return <AuditLocked />;
  const reset = <T,>(set: (v: T) => void) => (v: T) => {
    set(v);
    setPage(1);
  };

  return (
    <>
      <PageHead title="审计" sub="每一次加密、解密、换新和管理操作，包括被拒的；不记明文和密文。保留 180 天" />
      <div className="kms-toolbar">
        <Segmented
          value={category}
          onChange={(v) => reset(setCategory)(v as string)}
          options={[
            { value: "", label: "全部" },
            { value: "crypto", label: "加解密" },
            { value: "admin", label: "管理" },
          ]}
        />
        <Segmented
          value={outcome}
          onChange={(v) => reset(setOutcome)(v as string)}
          options={[
            { value: "", label: "全部结果" },
            { value: "ok", label: "成功" },
            { value: "bad", label: "被拒 / 失败" },
          ]}
        />
        <Select
          value={key}
          onChange={reset(setKey)}
          style={{ width: 200 }}
          showSearch
          options={[{ value: "", label: "全部密钥" }, ...(keys.data?.items ?? []).map((k) => ({ value: k.code, label: k.code }))]}
        />
        <Select
          value={caller}
          onChange={reset(setCaller)}
          style={{ width: 170 }}
          showSearch
          options={[{ value: "", label: "全部调用方" }, ...(callers.data ?? []).map((c) => ({ value: c, label: c }))]}
        />
        <Input
          allowClear
          prefix={<Icon name="search" size={14} />}
          placeholder="人、请求号或租户，回车"
          style={{ width: 220 }}
          value={kw}
          onChange={(e) => {
            setKw(e.target.value);
            if (!e.target.value) reset(setQ)("");
          }}
          onPressEnter={() => reset(setQ)(kw.trim())}
        />
        <span className="kms-grow" />
        <span className="kms-sm kms-muted">最近 7 天 · {list.data?.total ?? 0} 条</span>
      </div>
      <ErrorBox error={list.error} />
      <AuditTable
        rows={list.data?.items ?? []}
        loading={list.isLoading}
        listedCallers={new Set(keys.data?.callers ?? [])}
        pagination={{ current: page, pageSize: SIZE, total: list.data?.total ?? 0, onChange: setPage }}
      />
    </>
  );
}
