"use client";

import { api, dateTime, ResultTag, useMe } from "@atlas/ops-ui";
import { DataTable, ListToolbar, LoadMore, NameCell, PageHead, PersonAvatar } from "@atlas/ui";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { Drawer, Select } from "antd";
import Link from "next/link";
import { useState } from "react";

import type { AuditCategory, AuditEntry } from "@/lib/types";

const PAGE = 50;

const Operator = ({ name }: { name: string | null }) =>
  name ? (
    <span className="ops-row">
      <PersonAvatar name={name} size={24} />
      <span className="ops-nw">{name}</span>
    </span>
  ) : (
    "—"
  );

const Target = ({ entry: e }: { entry: AuditEntry }) =>
  e.tenant_id ? (
    <Link href={`/tenants/${e.tenant_id}`} onClick={(ev) => ev.stopPropagation()}>
      {e.target || "—"}
    </Link>
  ) : (
    <span style={{ wordBreak: "break-all" }}>{e.target || "—"}</span>
  );

export default function AuditPage() {
  const [category, setCategory] = useState<AuditCategory["code"]>();
  const [module, setModule] = useState<string>();
  const [open, setOpen] = useState<AuditEntry | null>(null);
  const modules = useMe().data?.modules ?? [];
  const categories = useQuery({ queryKey: ["audit-categories"], queryFn: () => api.get("/audit/categories"), staleTime: Infinity });
  const q = useInfiniteQuery({
    queryKey: ["audit", category, module],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) => api.get("/audit", { category, module, before: pageParam, limit: PAGE }),
    getNextPageParam: (last) => (last.length === PAGE ? last[last.length - 1]?.at : undefined),
  });

  return (
    <>
      <PageHead title="操作审计" />
      <ListToolbar>
        <Select
          allowClear
          aria-label="模块"
          placeholder="全部模块"
          style={{ width: 180 }}
          value={module}
          onChange={setModule}
          options={modules.map((m) => ({ value: m.code, label: m.name }))}
        />
        <Select
          allowClear
          aria-label="操作类型"
          placeholder="全部操作类型"
          style={{ width: 160 }}
          value={category}
          onChange={setCategory}
          options={(categories.data ?? []).map((c) => ({ value: c.code, label: c.label }))}
        />
      </ListToolbar>
      <DataTable<AuditEntry>
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="id"
        loading={q.isLoading}
        dataSource={q.data?.pages.flat()}
        onOpen={setOpen}
        empty={category || module ? "没有符合条件的记录" : "暂无操作记录"}
        columns={[
          { title: "操作", minWidth: 200, render: (_, e) => <NameCell name={e.action_label} sub={e.action} mono /> },
          { title: "对象", minWidth: 200, render: (_, e) => <Target entry={e} /> },
          { title: "模块", width: 150, render: (_, e) => modules.find((m) => m.code === e.module)?.name ?? e.module ?? "—" },
          { title: "操作人", width: 160, render: (_, e) => <Operator name={e.operator} /> },
          { title: "结果", width: 90, render: (_, e) => <ResultTag result={e.outcome} /> },
          { title: "时间", width: 180, render: (_, e) => dateTime(e.at) },
        ]}
      />
      <LoadMore query={q} />
      {open && <Detail entry={open} onClose={() => setOpen(null)} />}
    </>
  );
}

function Detail({ entry: e, onClose }: { entry: AuditEntry; onClose: () => void }) {
  return (
    <Drawer open width={560} onClose={onClose} title={e.action_label}>
      <dl className="ops-kv">
        <dt>结果</dt>
        <dd>
          <ResultTag result={e.outcome} />
        </dd>
        <dt>对象</dt>
        <dd>
          <Target entry={e} />
        </dd>
        <dt>操作人</dt>
        <dd>
          <Operator name={e.operator} />
        </dd>
        <dt>操作编码</dt>
        <dd className="ops-mono">{e.action}</dd>
        <dt>操作时间</dt>
        <dd>{dateTime(e.at)}</dd>
        {e.finished_at && (
          <>
            <dt>完成时间</dt>
            <dd>{dateTime(e.finished_at)}</dd>
          </>
        )}
      </dl>
      <div className="ops-subhead">请求参数</div>
      {e.detail ? <pre className="ops-json">{JSON.stringify(e.detail, null, 2)}</pre> : <span className="ops-muted">无</span>}
    </Drawer>
  );
}
