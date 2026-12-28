"use client";

import { api, dateTime, NO_WRITE, systemName, type Tenant, TENANT_MODULE, useAccess, useSystems, withCapability } from "@atlas/ops-ui";
import { usePathParams } from "@atlas/site";
import { ErrorBox, PageHead, RowActions } from "@atlas/ui";
import { useQuery } from "@tanstack/react-query";
import { Alert, Card, Descriptions, Skeleton, Tabs, Typography } from "antd";
import { useState } from "react";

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
  const t: Tenant = {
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
  const open = t.status !== "closed";
  const closed = !open && ops.find((o) => o.kind === "CLOSE" && o.finished_at);
  const suspended = t.status === "suspended" && ops.find((o) => o.kind === "SUSPEND")?.reason;
  const hasModels = withCapability(systems, "model_market").some((s) => acc.read(s.module));

  return (
    <>
      <PageHead
        back="/tenants"
        title={t.name}
        tags={<TenantTags tenant={t} />}
        extra={
          <RowActions
            items={[
              ...actions.items(t),
              t.status === "active" &&
                !t.is_system && {
                  key: "setup",
                  label: "补充初始化内容",
                  disabled: !admin || !!running,
                  hint: admin ? (running ? "有进行中的操作" : undefined) : NO_WRITE,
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
          message={`${KIND_LABEL[running.kind]}未完成，将于 ${dateTime(failed.next_attempt_at)} 自动重试`}
          description={`${systemName(systems, failed.system)}：${failed.last_error ?? "未响应"}`}
          action={
            <span className="ops-row">
              {admin && <a onClick={() => void retry(running)}>立即重试</a>}
              <a onClick={() => setTab("ops")}>查看进度</a>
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
            label: "基本信息",
            children: (
              <Card>
                <Descriptions
                  column={2}
                  items={[
                    { key: "code", label: "企业代码", children: <span className="ops-mono">{t.code}</span> },
                    {
                      key: "id",
                      label: "企业 ID",
                      children: (
                        <Typography.Text copyable className="ops-mono">
                          {t.id}
                        </Typography.Text>
                      ),
                    },
                    { key: "source", label: "来源", children: t.source ? SOURCE_LABEL[t.source] : "—" },
                    { key: "admin", label: "管理员账号", children: adminOf(ops) ?? "—" },
                    { key: "seats", label: "人数 / 上限", children: seats(t) },
                    { key: "exp", label: "到期日期", children: <Expiry tenant={t} /> },
                    { key: "at", label: "开通时间", children: dateTime(t.created_at) },
                    ...(closed ? [{ key: "closed", label: "关闭时间", children: dateTime(closed.finished_at) }] : []),
                    ...(suspended ? [{ key: "why", label: "停用原因", children: suspended }] : []),
                  ]}
                />
              </Card>
            ),
          },
          { key: "apps", label: "应用", children: <AppsTab tenantId={id} admin={admin && open} /> },
          { key: "quota", label: "配额", children: <QuotaTab tenantId={id} open={open} /> },
          ...(hasModels ? [{ key: "models", label: "模型", children: <ModelsTab tenantId={id} open={open} /> }] : []),
          { key: "ops", label: "操作记录", children: <OperationsTab ops={ops} admin={admin} items={setupItems.data?.items} /> },
        ]}
      />
      {actions.element}
      {settingUp && (
        <SetupDrawer
          tenant={t}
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
