"use client";

import { api, dateTime, ResultTag, useMe } from "@atlas/ops-ui";
import { DataTable, ListToolbar, LoadMore, NameCell, PageHead, PersonAvatar } from "@atlas/ui";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { Drawer, Select } from "antd";
import Link from "next/link";
import { useState } from "react";

import { t } from "@/i18n";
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
      <PageHead title={t("audit.title")} />
      <ListToolbar>
        <Select
          allowClear
          aria-label={t("audit.module")}
          placeholder={t("audit.allModules")}
          style={{ width: 180 }}
          value={module}
          onChange={setModule}
          options={modules.map((m) => ({ value: m.code, label: m.name }))}
        />
        <Select
          allowClear
          aria-label={t("audit.action")}
          placeholder={t("audit.allActions")}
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
        empty={category || module ? t("audit.noMatch") : t("audit.none")}
        columns={[
          { title: t("common.action"), minWidth: 200, render: (_, e) => <NameCell name={e.action_label} sub={e.action} mono /> },
          { title: t("audit.target"), minWidth: 200, render: (_, e) => <Target entry={e} /> },
          { title: t("audit.module"), width: 150, render: (_, e) => modules.find((m) => m.code === e.module)?.name ?? e.module ?? "—" },
          { title: t("audit.actor"), width: 160, render: (_, e) => <Operator name={e.operator} /> },
          { title: t("common.result"), width: 90, render: (_, e) => <ResultTag result={e.outcome} /> },
          { title: t("common.time"), width: 180, render: (_, e) => dateTime(e.at) },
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
        <dt>{t("common.result")}</dt>
        <dd>
          <ResultTag result={e.outcome} />
        </dd>
        <dt>{t("audit.target")}</dt>
        <dd>
          <Target entry={e} />
        </dd>
        <dt>{t("audit.actor")}</dt>
        <dd>
          <Operator name={e.operator} />
        </dd>
        <dt>{t("audit.actionCode")}</dt>
        <dd className="ops-mono">{e.action}</dd>
        <dt>{t("audit.startedAt")}</dt>
        <dd>{dateTime(e.at)}</dd>
        {e.finished_at && (
          <>
            <dt>{t("audit.finishedAt")}</dt>
            <dd>{dateTime(e.finished_at)}</dd>
          </>
        )}
      </dl>
      <div className="ops-subhead">{t("audit.params")}</div>
      {e.detail ? <pre className="ops-json">{JSON.stringify(e.detail, null, 2)}</pre> : <span className="ops-muted">{t("common.none")}</span>}
    </Drawer>
  );
}
