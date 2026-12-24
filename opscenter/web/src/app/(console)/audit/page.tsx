"use client";

/**
 * 运营审计：谁在什么时候对哪个模块做了什么。只追加，不记任何密码、临时密码、密钥。
 * 要操作码 ops:audit（内置角色「运营审计员」），看全部模块。
 * 有哪些动作、叫什么、归哪一类、算成功还是还在做，都由后端给；下面小字是原始编码，方便对日志。
 * ★ 登录、改密、开账号这些在用户中心（运营人员是系统租户里的人），那边有自己的审计。
 */
import { DataTable, ListToolbar, PageHead, PersonAvatar, SearchInput } from "@atlas/ui";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { Button, Drawer, Segmented, Select } from "antd";
import Link from "next/link";
import { useMemo, useState } from "react";

import { ResultTag } from "@/components/common";
import { api } from "@/lib/api";
import { dateTime } from "@/lib/format";
import { useMe } from "@/lib/session";
import type { AuditCategory, AuditEntry } from "@/lib/types";

const PAGE = 50;

export default function AuditPage() {
  const [category, setCategory] = useState("");
  const [module, setModule] = useState<string>("");
  const [kw, setKw] = useState("");
  const [open, setOpen] = useState<AuditEntry | null>(null);
  const { data: me } = useMe();
  const moduleName = useMemo(() => new Map((me?.modules ?? []).map((m) => [m.code, m.name])), [me]);
  const categoriesQ = useQuery({ queryKey: ["audit-categories"], queryFn: () => api.get<AuditCategory[]>("/audit/categories"), staleTime: Infinity });
  const q = useInfiniteQuery({
    queryKey: ["audit", category, module],
    initialPageParam: undefined as string | undefined,
    queryFn: ({ pageParam }) => api.get<AuditEntry[]>("/audit", { category, module, before: pageParam, limit: PAGE }),
    getNextPageParam: (last) => (last.length === PAGE ? last[last.length - 1]?.at : undefined),
  });
  const rows = useMemo(() => {
    const k = kw.trim();
    const all = q.data?.pages.flat() ?? [];
    if (!k) return all;
    return all.filter((e) => [e.action, e.operator ?? "", e.action_label, e.target ?? ""].some((s) => s.includes(k)));
  }, [q.data, kw]);

  return (
    <>
      <PageHead title="运营审计" sub="每个写操作一条，记在它所属的模块下；跨系统的操作（开通、停用、关闭）做完后补记结果。只能看，不能改" />
      <ListToolbar>
        <SearchInput placeholder="在已加载的记录里搜" value={kw} onChange={setKw} />
        <Select
          value={module}
          onChange={setModule}
          style={{ width: 180 }}
          options={[{ value: "", label: "全部模块" }, ...(me?.modules ?? []).map((m) => ({ value: m.code, label: m.name }))]}
        />
        <Segmented
          value={category}
          onChange={(v) => setCategory(v as string)}
          options={[{ value: "", label: "全部" }, ...(categoriesQ.data ?? []).map((c) => ({ value: c.code, label: c.label }))]}
        />
      </ListToolbar>
      <DataTable<AuditEntry>
        error={q.error}
        onRetry={() => void q.refetch()}
        rowKey="id"
        loading={q.isLoading}
        dataSource={rows}
        onOpen={(e) => setOpen(e)}
        empty="没有记录"
        columns={[
          { title: "时间", dataIndex: "at", width: 180, render: (v: string) => <span className="ops-muted ops-nw">{dateTime(v)}</span> },
          {
            title: "运营人员",
            dataIndex: "operator",
            render: (v: string | null) =>
              v ? (
                <span className="ops-row" style={{ gap: 8 }}>
                  <PersonAvatar name={v} size={24} />
                  <span className="ops-nw">{v}</span>
                </span>
              ) : (
                <span className="ops-muted">—</span>
              ),
          },
          {
            title: "模块",
            dataIndex: "module",
            render: (v: string | null) => <span className="ops-nw">{v ? (moduleName.get(v) ?? v) : "—"}</span>,
          },
          {
            title: "操作",
            render: (_, e) => (
              <div>
                <div>{e.action_label}</div>
                <div className="ops-sub ops-mono">{e.action}</div>
              </div>
            ),
          },
          {
            title: "对象",
            render: (_, e) => {
              const t = e.target || "—";
              return e.tenant_id ? (
                <Link href={`/tenants/${e.tenant_id}`} onClick={(ev) => ev.stopPropagation()}>
                  {t}
                </Link>
              ) : (
                <span className="ops-mono" style={{ wordBreak: "break-all" }}>
                  {t}
                </span>
              );
            },
          },
          { title: "结果", width: 90, render: (_, e) => <ResultTag result={e.outcome} /> },
        ]}
      />
      {q.hasNextPage && (
        <div style={{ textAlign: "center", marginTop: 12 }}>
          <Button loading={q.isFetchingNextPage} onClick={() => void q.fetchNextPage()}>
            加载更早的
          </Button>
        </div>
      )}
      {open && <Detail entry={open} onClose={() => setOpen(null)} />}
    </>
  );
}

function Detail({ entry: e, onClose }: { entry: AuditEntry; onClose: () => void }) {
  return (
    <Drawer
      open
      width={560}
      onClose={onClose}
      title={
        <div className="ops-row">
          {e.action_label}
          <ResultTag result={e.outcome} />
        </div>
      }
    >
      <dl className="ops-kv">
        <dt>时间</dt>
        <dd>{dateTime(e.at)}</dd>
        <dt>运营人员</dt>
        <dd>
          {e.operator ? (
            <>
              <PersonAvatar name={e.operator} size={22} />
              {e.operator}
            </>
          ) : (
            "—"
          )}
        </dd>
        <dt>操作</dt>
        <dd className="ops-mono">{e.action}</dd>
        <dt>对象</dt>
        <dd>{e.tenant_id ? <Link href={`/tenants/${e.tenant_id}`}>{e.target || "—"}</Link> : <span className="ops-mono">{e.target || "—"}</span>}</dd>
        <dt>结果</dt>
        <dd>
          {e.settles_later ? (e.finished_at ? `做完于 ${dateTime(e.finished_at)}` : "各系统还在做，做完后补记") : <ResultTag result={e.outcome} />}
        </dd>
      </dl>
      <div className="ops-subhead">参数摘要</div>
      {e.detail ? <pre className="ops-json">{JSON.stringify(e.detail, null, 2)}</pre> : <span className="ops-muted">没有参数</span>}
      <div className="ops-sub" style={{ marginTop: 8 }}>
        密码、临时密码、密钥不进审计
      </div>
    </Drawer>
  );
}
