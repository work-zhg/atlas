"use client";

import { day, type Tenant } from "@atlas/ops-ui";
import { Tag } from "antd";

import { KIND_LABEL } from "@/lib/format";

const REPLACES_STATUS = new Set(["OPEN", "SUSPEND", "RESUME", "CLOSE"]);

function StatusTag({ tenant: t }: { tenant: Tenant }) {
  if (t.status === "suspended") return <Tag color="warning">已停用</Tag>;
  if (t.status === "closed") return <Tag>已关闭</Tag>;
  return t.usable ? <Tag color="success">正常</Tag> : <Tag color="error">已到期</Tag>;
}

export function TenantTags({ tenant }: { tenant: Tenant }) {
  const op = tenant.operation;
  return (
    <span className="ops-tags">
      {!(op && REPLACES_STATUS.has(op.kind)) && <StatusTag tenant={tenant} />}
      {op && (
        <Tag color={op.stuck ? "warning" : "processing"}>
          {KIND_LABEL[op.kind]}
          {op.stuck ? "重试中" : "中"} {op.done}/{op.total}
        </Tag>
      )}
    </span>
  );
}

const DAY_MS = 86_400_000;
const SOON_DAYS = 30;

export function Expiry({ tenant: t }: { tenant: Tenant }) {
  if (t.status === "closed") return <>—</>;
  if (!t.expires_at) return <>长期有效</>;
  const left = Math.floor((new Date(t.expires_at).getTime() - Date.now()) / DAY_MS);
  return (
    <span className="ops-tags">
      <span className="ops-nw">{day(t.expires_at)}</span>
      {t.status === "active" && left >= 0 && left <= SOON_DAYS && <Tag color="warning">剩余 {left} 天</Tag>}
    </span>
  );
}

export const seats = (t: Tenant) => (t.status === "closed" ? "—" : `${t.users ?? 0} / ${t.max_users ?? "不限"}`);
