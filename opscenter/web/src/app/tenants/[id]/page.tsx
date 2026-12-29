"use client";

import { api, dateTime, NO_WRITE, systemName, type Tenant, TENANT_MODULE, useAccess, useSystems, withCapability } from "@atlas/ops-ui";
import { usePathParams } from "@atlas/site";
import { ErrorBox, PageHead, RowActions } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, Card, Descriptions, Skeleton, Tabs, Typography } from "antd";
import { useState } from "react";

import { t } from "@/i18n";
import { AppsTab } from "@/components/detail/AppsTab";
import { ModelsTab } from "@/components/detail/ModelsTab";
import { OperationsTab, useRetry } from "@/components/detail/OperationsTab";
import { QuotaTab } from "@/components/detail/QuotaTab";
import { SetupDrawer } from "@/components/detail/SetupDrawer";
import { useSetupItems } from "@/components/setup";
import { Expiry, seats, TenantTags } from "@/components/tenant";
import { useTenantActions } from "@/components/tenantActions";
import { KIND_LABEL, SOURCE_LABEL } from "@/lib/format";
import type { Operation } from "@/lib/types";

const BUSY_MS = 3_000;
const IDLE_MS = 15_000;

const adminOf = (ops: Operation[]) =>
  ops
    .filter((o) => o.kind === "OPEN")
    .flatMap((o) => o.steps)
    .map((s) => s.result?.admin_account)
    .find((a): a is string => typeof a === "string");

export default function TenantPage() {
  const { id } = usePathParams("/tenants/[id]");
  const acc = useAccess();
  const admin = acc.write(TENANT_MODULE);
  const { data: systems } = useSystems();
  const setupItems = useSetupItems();
  const retry = useRetry();
  const [tab, setTab] = useState("base");
  const [settingUp, setSettingUp] = useState(false);
  const actions = useTenantActions(admin, acc.owner(TENANT_MODULE));
  const q = useQuery({
    queryKey: ["tenant", id],
    queryFn: () => api.get(`/tenants/${id}`),
    refetchInterval: (query) => (query.state.data?.operations.some((o) => o.status === "RUNNING") ? BUSY_MS : IDLE_MS),
  });

  if (q.isLoadingError) return <ErrorBox error={q.error} onRetry={() => void q.refetch()} />;
  if (!q.data) return <Skeleton active />;

  const ops = q.data.operations;
  const running = ops.find((o) => o.status === "RUNNING");
  const failed = running?.stuck ? running.steps.find((s) => s.status === "FAILED") : undefined;
  const tenant: Tenant = {
    ...q.data.tenant,
    operation: running
      ? {
          id: running.id,
          kind: running.kind,
          stuck: running.stuck,
          done: running.steps.filter((s) => s.status === "DONE").length,
          total: running.steps.length,
        }
      : null,
  };
  const open = tenant.status !== "closed";
  const closed = !open && ops.find((o) => o.kind === "CLOSE" && o.finished_at);
  const suspended = tenant.status === "suspended" && ops.find((o) => o.kind === "SUSPEND")?.reason;
  const hasModels = withCapability(systems, "model_market").some((s) => acc.read(s.module));

  return (
    <>
      <PageHead
        back="/tenants"
        title={tenant.name}
        tags={<TenantTags tenant={tenant} />}
        extra={
          <RowActions
            items={[
              ...actions.items(tenant),
              tenant.status === "active" &&
                !tenant.is_system && {
                  key: "setup",
                  label: t("tenant.addSetup"),
                  disabled: !admin || !!running,
                  hint: admin ? (running ? t("tenant.busy") : undefined) : NO_WRITE,
                  onClick: () => setSettingUp(true),
                },
            ]}
          />
        }
      />
      {running && failed && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message={t("tenant.unfinished", { kind: KIND_LABEL[running.kind], time: dateTime(failed.next_attempt_at) })}
          description={t("tenant.systemError", { system: systemName(systems, failed.system), error: failed.last_error ?? t("tenant.noAnswer") })}
          action={
            <span className="ops-row">
              {admin && <a onClick={() => void retry(running)}>{t("tenant.retryNow")}</a>}
              <a onClick={() => setTab("ops")}>{t("tenant.viewProgress")}</a>
            </span>
          }
        />
      )}
      <Tabs
        activeKey={tab}
        onChange={setTab}
        items={[
          {
            key: "base",
            label: t("common.basicInfo"),
            children: (
              <Card>
                <Descriptions
                  column={2}
                  items={[
                    { key: "code", label: t("common.organizationCode"), children: <span className="ops-mono">{tenant.code}</span> },
                    {
                      key: "id",
                      label: t("tenant.id"),
                      children: (
                        <Typography.Text copyable className="ops-mono">
                          {tenant.id}
                        </Typography.Text>
                      ),
                    },
                    { key: "source", label: t("common.source"), children: tenant.source ? SOURCE_LABEL[tenant.source] : "—" },
                    { key: "admin", label: t("signup.admin"), children: adminOf(ops) ?? "—" },
                    { key: "seats", label: t("tenant.seats"), children: seats(tenant) },
                    { key: "exp", label: t("tenant.expiresOn"), children: <Expiry tenant={tenant} /> },
                    { key: "at", label: t("tenant.openedAt"), children: dateTime(tenant.created_at) },
                    ...(closed ? [{ key: "closed", label: t("tenant.closedAt"), children: dateTime(closed.finished_at) }] : []),
                    ...(suspended ? [{ key: "why", label: t("tenant.disabledReason"), children: suspended }] : []),
                  ]}
                />
              </Card>
            ),
          },
          { key: "apps", label: t("common.apps"), children: <AppsTab tenantId={id} admin={admin && open} /> },
          { key: "quota", label: t("tenant.quota"), children: <QuotaTab tenantId={id} open={open} /> },
          ...(hasModels ? [{ key: "models", label: t("common.models"), children: <ModelsTab tenantId={id} open={open} /> }] : []),
          { key: "ops", label: t("tenant.operations"), children: <OperationsTab ops={ops} admin={admin} items={setupItems.data?.items} /> },
        ]}
      />
      {actions.element}
      {settingUp && (
        <SetupDrawer
          tenant={tenant}
          onClose={() => setSettingUp(false)}
          onStarted={() => {
            setSettingUp(false);
            setTab("ops");
          }}
        />
      )}
    </>
  );
}
