"use client";

import { day, NO_WRITE, type Tenant, TENANT_MODULE, type TenantState, useAccess, useTenants } from "@atlas/ops-ui";
import { DataTable, Icon, ListToolbar, NameCell, PageHead, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Button, Select } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Backfill } from "@/components/Backfill";
import { OpenTenant } from "@/components/OpenTenant";
import { Expiry, seats, TenantTags } from "@/components/tenant";
import { useTenantActions } from "@/components/tenantActions";
import { SOURCE_LABEL } from "@/lib/format";

const STATES: { value: Exclude<TenantState, "all">; label: string }[] = [
  { value: "active", label: "正常" },
  { value: "expiring", label: "即将到期" },
  { value: "suspended", label: "已停用" },
  { value: "closed", label: "已关闭" },
];

export default function TenantsPage() {
  const router = useRouter();
  const acc = useAccess();
  const admin = acc.write(TENANT_MODULE);
  const [creating, setCreating] = useState(false);
  const [backfilling, setBackfilling] = useState(false);
  const [state, setState] = useState<TenantState>("all");
  const [typed, setTyped] = useState("");
  const kw = useDebounced(typed.trim(), 300);
  const { page, pagination } = usePaging(`${state} ${kw}`);
  const q = useTenants({ q: kw, state, page }, { refetchInterval: 10_000 });
  const actions = useTenantActions(admin, acc.owner(TENANT_MODULE));
  const hint = admin ? undefined : NO_WRITE;

  return (
    <>
      <PageHead
        title="企业列表"
        extra={
          <>
            <Button type="primary" icon={<Icon name="plus" />} disabled={!admin} title={hint} onClick={() => setCreating(true)}>
              开通企业
            </Button>
            <RowActions items={[{ key: "backfill", label: "补建系统数据", disabled: !admin, hint, onClick: () => setBackfilling(true) }]} />
          </>
        }
      />
      <ListToolbar>
        <SearchInput placeholder="搜索企业名称、企业代码" value={typed} onChange={setTyped} />
        <Select
          allowClear
          aria-label="状态"
          placeholder="全部状态"
          style={{ width: 130 }}
          value={state === "all" ? undefined : state}
          options={STATES}
          onChange={(v?: TenantState) => setState(v ?? "all")}
        />
      </ListToolbar>
      <DataTable<Tenant>
        rowKey="id"
        loading={q.isLoading}
        error={q.error}
        onRetry={() => void q.refetch()}
        dataSource={q.data?.data}
        pagination={pagination(q.data?.total)}
        onOpen={(t) => router.push(`/tenants/${t.id}`)}
        empty={kw || state !== "all" ? "没有符合条件的企业" : "暂无企业"}
        columns={[
          { title: "企业", minWidth: 200, render: (_, t) => <NameCell name={t.name} sub={t.code} mono /> },
          { title: "状态", width: 160, render: (_, t) => <TenantTags tenant={t} /> },
          { title: "来源", width: 110, render: (_, t) => (t.source ? SOURCE_LABEL[t.source] : "—") },
          { title: "人数 / 上限", width: 120, align: "right", render: (_, t) => seats(t) },
          { title: "到期日期", width: 190, render: (_, t) => <Expiry tenant={t} /> },
          { title: "开通日期", width: 120, render: (_, t) => day(t.created_at) },
          { title: "操作", width: 100, render: (_, t) => <RowActions items={actions.items(t)} /> },
        ]}
      />
      {creating && <OpenTenant onClose={() => setCreating(false)} onOpened={(id) => router.push(`/tenants/${id}`)} />}
      {backfilling && <Backfill onClose={() => setBackfilling(false)} />}
      {actions.element}
    </>
  );
}
