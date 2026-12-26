"use client";

import { DataTable, ListToolbar, NameCell, PAGE_SIZE, PageHead, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Result, Select, Tag } from "antd";
import { useSearchParams } from "next/navigation";
import { Suspense, useState } from "react";

import { AuditDrawer } from "@/components/AuditDrawer";
import { api } from "@/lib/api";
import { ACTION_TEXT, dateTime, OUTCOME, REASON_TEXT } from "@/lib/format";
import { useMe } from "@/lib/session";
import type { AuditEvent } from "@/lib/types";

const DAYS = [1, 7, 30, 180].map((value) => ({ value, label: `最近 ${value} 天` }));
const CATEGORY = [
  { value: "crypto", label: "加解密" },
  { value: "admin", label: "管理操作" },
];
const RESULT = [
  { value: "ok", label: "成功" },
  { value: "bad", label: "拒绝或失败" },
];

const since = (days: number) => new Date(Date.now() - days * 86_400_000).toISOString();

export default function AuditPage() {
  return (
    <Suspense>
      <Audit />
    </Suspense>
  );
}

function Audit() {
  const given = useSearchParams();
  const { data: me } = useMe();
  const [category, setCategory] = useState<string>();
  const [outcome, setOutcome] = useState<string>();
  const [key, setKey] = useState(given.get("key") ?? undefined);
  const [caller, setCaller] = useState<string>();
  const [days, setDays] = useState(7);
  const [search, setSearch] = useState("");
  const [opened, setOpened] = useState<AuditEvent | null>(null);
  const q = useDebounced(search.trim(), 300);
  const { page, pagination } = usePaging([category, outcome, key, caller, days, q].join("|"));
  const can = !!me?.can_audit;

  const list = useQuery({
    queryKey: ["audit", category, outcome, key, caller, days, q, page],
    queryFn: () => api.get("/audit", { category, outcome, key, caller, q, since: since(days), page, size: PAGE_SIZE }),
    enabled: can,
  });
  const callers = useQuery({ queryKey: ["audit-callers"], queryFn: () => api.get("/audit/callers"), enabled: can });
  const keys = useQuery({ queryKey: ["keys"], queryFn: () => api.get("/keys"), enabled: can });

  if (!can) return <Result status="403" title="无访问权限" subTitle="请联系管理员授权" />;

  return (
    <>
      <PageHead title="审计" />
      <ListToolbar>
        <SearchInput placeholder="搜索操作人、请求 ID、企业 ID" width={260} value={search} onChange={setSearch} />
        <Select allowClear aria-label="类型" placeholder="全部类型" style={{ width: 120 }} value={category} onChange={setCategory} options={CATEGORY} />
        <Select allowClear aria-label="结果" placeholder="全部结果" style={{ width: 130 }} value={outcome} onChange={setOutcome} options={RESULT} />
        <Select allowClear showSearch aria-label="密钥" placeholder="全部密钥" style={{ width: 190 }} value={key} onChange={setKey} options={keys.data?.items.map((k) => ({ value: k.code, label: k.code }))} />
        <Select allowClear showSearch aria-label="应用" placeholder="全部应用" style={{ width: 150 }} value={caller} onChange={setCaller} options={callers.data?.map((c) => ({ value: c, label: c }))} />
        <Select aria-label="时间范围" style={{ width: 130 }} value={days} onChange={setDays} options={DAYS} />
      </ListToolbar>
      <DataTable<AuditEvent>
        rowKey="id"
        loading={list.isLoading}
        error={list.error}
        onRetry={() => void list.refetch()}
        dataSource={list.data?.items}
        pagination={pagination(list.data?.total)}
        onOpen={setOpened}
        empty="该时间范围内没有审计记录"
        columns={[
          { title: "操作", minWidth: 150, render: (_, e) => <b>{ACTION_TEXT[e.action] ?? e.action}</b> },
          { title: "密钥", minWidth: 190, render: (_, e) => <NameCell name={e.key_code ?? "—"} sub={e.version ? `v${e.version}` : undefined} /> },
          { title: "应用", width: 150, render: (_, e) => e.caller ?? "—" },
          { title: "操作人", width: 130, render: (_, e) => e.actor_name ?? (e.caller ? "—" : "系统") },
          {
            title: "结果",
            minWidth: 170,
            render: (_, e) => (
              <>
                <Tag color={OUTCOME[e.outcome]?.color}>{OUTCOME[e.outcome]?.text ?? e.outcome}</Tag>
                {e.reason && <div className="kms-sub">{REASON_TEXT[e.reason] ?? e.reason}</div>}
              </>
            ),
          },
          { title: "时间", width: 190, render: (_, e) => dateTime(e.at) },
        ]}
      />
      {opened && <AuditDrawer event={opened} onClose={() => setOpened(null)} />}
    </>
  );
}
