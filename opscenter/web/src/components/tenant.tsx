"use client";

import { day, type Tenant } from "@atlas/ops-ui";
import { Tag } from "antd";

import { t } from "@/i18n";
import { KIND_LABEL } from "@/lib/format";

const REPLACES_STATUS = new Set(["OPEN", "SUSPEND", "RESUME", "CLOSE"]);

function StatusTag({ tenant }: { tenant: Tenant }) {
  if (tenant.status === "suspended") return <Tag color="warning">{t("common.disabled")}</Tag>;
  if (tenant.status === "closed") return <Tag>{t("tenant.closed")}</Tag>;
  return tenant.usable ? <Tag color="success">{t("common.normal")}</Tag> : <Tag color="error">{t("tenant.expired")}</Tag>;
}

export function TenantTags({ tenant }: { tenant: Tenant }) {
  const op = tenant.operation;
  return (
    <span className="ops-tags">
      {!(op && REPLACES_STATUS.has(op.kind)) && <StatusTag tenant={tenant} />}
      {op && (
        <Tag color={op.stuck ? "warning" : "processing"}>
          {op.stuck
            ? t("tenant.retryingStep", { kind: KIND_LABEL[op.kind], done: op.done, total: op.total })
            : t("tenant.runningStep", { kind: KIND_LABEL[op.kind], done: op.done, total: op.total })}
        </Tag>
      )}
    </span>
  );
}

const DAY_MS = 86_400_000;
const SOON_DAYS = 30;

export function Expiry({ tenant }: { tenant: Tenant }) {
  if (tenant.status === "closed") return <>—</>;
  if (!tenant.expires_at) return <>{t("tenant.noExpiry")}</>;
  const left = Math.floor((new Date(tenant.expires_at).getTime() - Date.now()) / DAY_MS);
  return (
    <span className="ops-tags">
      <span className="ops-nw">{day(tenant.expires_at)}</span>
      {tenant.status === "active" && left >= 0 && left <= SOON_DAYS && <Tag color="warning">{t("tenant.daysLeft", { count: left })}</Tag>}
    </span>
  );
}

export const seats = (tenant: Tenant) => (tenant.status === "closed" ? "—" : `${tenant.users ?? 0} / ${tenant.max_users ?? t("common.unlimited")}`);
