"use client";

import {
  capacityOps,
  NO_WRITE,
  type Quota,
  QUOTA_LABEL,
  quotaFields,
  QuotaModal,
  quotaText,
  type SystemInfo,
  type Usage,
  useAccess,
  useSystems,
  withCapability,
} from "@atlas/ops-ui";
import { DataTable, ErrorBox, errorText, RowActions } from "@atlas/ui";
import { useQueries, useQueryClient } from "@tanstack/react-query";
import { App, Tag } from "antd";
import { useState } from "react";

import { t } from "@/i18n";

interface Row {
  key: string;
  system: SystemInfo;
  field: keyof Quota;
  used: number;
  cap: number | null | undefined;
  isDefault: boolean;
  first: boolean;
  span: number;
}

export function QuotaTab({ tenantId, open }: { tenantId: string; open: boolean }) {
  const acc = useAccess();
  const qc = useQueryClient();
  const { message } = App.useApp();
  const { data } = useSystems();
  const systems = withCapability(data, "capacity").filter((s) => acc.read(s.module));
  const all = useQueries({
    queries: systems.map((s) => ({ queryKey: ["usage", s.code, tenantId], queryFn: () => capacityOps(s.code).get(`/usage/${tenantId}`) })),
  });
  const [editing, setEditing] = useState<SystemInfo | null>(null);
  const quotaOf = (s: SystemInfo): Quota => all[systems.indexOf(s)]?.data?.quota ?? {};

  const rows: Row[] = systems.flatMap((system, i) => {
    const got = all[i]?.data;
    if (!got) return [];
    const quota: Quota = got.quota;
    const usage: Usage = got.usage;
    const fields = quotaFields(quota);
    return fields.map((field, n) => ({
      key: `${system.code}.${field}`,
      system,
      field,
      used: usage[field] ?? 0,
      cap: quota[field],
      isDefault: got.is_default,
      first: n === 0,
      span: fields.length,
    }));
  });

  async function save(system: SystemInfo, body: Quota & { use_default?: boolean }) {
    try {
      await capacityOps(system.code).put(`/quotas/${tenantId}`, body);
      await qc.invalidateQueries({ queryKey: ["usage", system.code, tenantId] });
      message.success(body.use_default ? t("quota.restored") : t("common.saved"));
    } catch (e) {
      message.error(errorText(e));
      throw e;
    }
  }

  const merged = (r: Row) => ({ rowSpan: r.first ? r.span : 0 });

  return (
    <>
      {all.map((q, i) => q.isLoadingError && <ErrorBox key={systems[i]!.code} error={q.error} onRetry={() => void q.refetch()} />)}
      <DataTable<Row>
        rowKey="key"
        loading={all.some((q) => q.isLoading)}
        dataSource={rows}
        empty={t("quota.none")}
        columns={[
          { title: t("backfill.system"), width: 160, onCell: merged, render: (_, r) => r.system.name },
          { title: t("quota.resource"), minWidth: 140, render: (_, r) => QUOTA_LABEL[r.field] },
          { title: t("quota.used"), width: 130, align: "right", render: (_, r) => quotaText(r.field, r.used) },
          { title: t("quota.limit"), width: 130, align: "right", render: (_, r) => quotaText(r.field, r.cap) },
          { title: t("quota.mode"), width: 110, onCell: merged, render: (_, r) => (r.isDefault ? <Tag>{t("quota.default")}</Tag> : <Tag color="processing">{t("common.custom")}</Tag>) },
          {
            title: t("common.actions"),
            width: 170,
            onCell: merged,
            render: (_, r) => {
              const allowed = open && acc.write(r.system.module);
              const hint = allowed ? undefined : NO_WRITE;
              return (
                <RowActions
                  items={[
                    { key: "edit", label: t("quota.adjust"), primary: true, disabled: !allowed, hint, onClick: () => setEditing(r.system) },
                    !r.isDefault && {
                      key: "reset",
                      label: t("models.restore"),
                      primary: true,
                      disabled: !allowed,
                      hint,
                      onClick: () => void save(r.system, { use_default: true }).catch(() => undefined),
                    },
                  ]}
                />
              );
            },
          },
        ]}
      />
      {editing && (
        <QuotaModal title={t("quota.adjustTitle", { name: editing.name })} quota={quotaOf(editing)} onSave={(body) => save(editing, body)} onClose={() => setEditing(null)} />
      )}
    </>
  );
}
