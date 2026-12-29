"use client";

import { day, NO_WRITE, type Tenant, TENANT_MODULE, type TenantState, useAccess, useTenants } from "@atlas/ops-ui";
import { DataTable, Icon, ListToolbar, NameCell, PageHead, RowActions, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Button, Select } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { Backfill } from "@/components/Backfill";
import { OpenTenant } from "@/components/OpenTenant";
import { Expiry, seats, TenantTags } from "@/components/tenant";
import { useTenantActions } from "@/components/tenantActions";
import { SOURCE_LABEL } from "@/lib/format";

const STATES: { value: Exclude<TenantState, "all">; label: string }[] = [
  { value: "active", label: t("common.normal") },
  { value: "expiring", label: t("tenant.expiring") },
  { value: "suspended", label: t("common.disabled") },
  { value: "closed", label: t("tenant.closed") },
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
        title={t("tenant.title")}
        extra={
          <>
            <Button type="primary" icon={<Icon name="plus" />} disabled={!admin} title={hint} onClick={() => setCreating(true)}>
              {t("tenant.new")}
            </Button>
            <RowActions items={[{ key: "backfill", label: t("tenant.backfill"), disabled: !admin, hint, onClick: () => setBackfilling(true) }]} />
          </>
        }
      />
      <ListToolbar>
        <SearchInput placeholder={t("tenant.search")} value={typed} onChange={setTyped} />
        <Select
          allowClear
          aria-label={t("common.status")}
          placeholder={t("common.allStatuses")}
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
        empty={kw || state !== "all" ? t("tenant.noMatch") : t("tenant.none")}
        columns={[
          { title: t("common.organization"), minWidth: 200, render: (_, t) => <NameCell name={t.name} sub={t.code} mono /> },
          { title: t("common.status"), width: 160, render: (_, t) => <TenantTags tenant={t} /> },
          { title: t("common.source"), width: 110, render: (_, t) => (t.source ? SOURCE_LABEL[t.source] : "—") },
          { title: t("tenant.seats"), width: 120, align: "right", render: (_, t) => seats(t) },
          { title: t("tenant.expiresOn"), width: 190, render: (_, t) => <Expiry tenant={t} /> },
          { title: t("tenant.openedOn"), width: 120, render: (_, t) => day(t.created_at) },
          { title: t("common.actions"), width: 100, render: (_, t) => <RowActions items={actions.items(t)} /> },
        ]}
      />
      {creating && <OpenTenant onClose={() => setCreating(false)} onOpened={(id) => router.push(`/tenants/${id}`)} />}
      {backfilling && <Backfill onClose={() => setBackfilling(false)} />}
      {actions.element}
    </>
  );
}
