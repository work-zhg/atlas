"use client";

import { NO_WRITE, uc } from "@atlas/ops-ui";
import { DataTable, errorText, NameCell } from "@atlas/ui";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Switch, Tag } from "antd";

import { t } from "@/i18n";
import type { TenantApp } from "@/lib/types";

export function AppsTab({ tenantId, admin }: { tenantId: string; admin: boolean }) {
  const qc = useQueryClient();
  const { message } = App.useApp();
  const q = useQuery({ queryKey: ["tenant-apps", tenantId], queryFn: () => uc.get(`/tenants/${tenantId}/apps`) });

  async function toggle(appId: string, enabled: boolean) {
    try {
      await uc.put(`/tenants/${tenantId}/apps/${appId}`, { enabled });
      await qc.invalidateQueries({ queryKey: ["tenant-apps", tenantId] });
      message.success(enabled ? t("common.enabled") : t("common.disabled"));
    } catch (e) {
      message.error(errorText(e));
    }
  }

  return (
    <DataTable<TenantApp>
      rowKey={(r) => r.app.id}
      loading={q.isLoading}
      error={q.error}
      onRetry={() => void q.refetch()}
      dataSource={q.data}
      empty={t("apps.none")}
      columns={[
        {
          title: t("common.app"),
          minWidth: 200,
          render: (_, r) => <NameCell name={r.app.name} sub={r.app.code} mono tags={r.app.status !== "active" && <Tag>{t("apps.disabled")}</Tag>} />,
        },
        {
          title: t("common.enable"),
          width: 90,
          render: (_, r) => (
            <Switch
              checked={r.enabled}
              disabled={!admin}
              title={admin ? undefined : NO_WRITE}
              aria-label={t("apps.enable", { name: r.app.name })}
              onChange={(on) => void toggle(r.app.id, on)}
            />
          ),
        },
      ]}
    />
  );
}
