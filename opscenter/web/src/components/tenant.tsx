"use client";

/** 租户的小件：图标、状态标签、到期、人数。 */
import { colorOf, Icon } from "@atlas/ui";
import { SquareIcon, type Tenant } from "@atlas/ops-ui";
import { Tag } from "antd";

import { KIND_LABEL } from "@/lib/format";

export function TenantIcon({ tenant, size = 32 }: { tenant: Pick<Tenant, "code" | "status">; size?: number }) {
  return <SquareIcon icon="building" color={tenant.status === "closed" ? "#94a3b8" : colorOf(tenant.code)} size={size} />;
}

/** 租户状态：正常 / 已到期 / 已停用 / 已关闭，再加进行中的操作 */
export function TenantTags({ tenant }: { tenant: Tenant }) {
  const op = tenant.operation;
  return (
    <>
      {tenant.status === "active" && (tenant.usable ? <Tag color="success">正常</Tag> : <Tag color="error">已到期</Tag>)}
      {tenant.status === "suspended" && <Tag color="warning">已停用</Tag>}
      {tenant.status === "closed" && <Tag>已关闭</Tag>}
      {op && (
        <Tag color={op.stuck ? "error" : "processing"} icon={<Icon name={op.stuck ? "alert" : "refresh"} size={12} style={{ marginRight: 4, verticalAlign: -2 }} />}>
          {KIND_LABEL[op.kind]}
          {op.stuck ? "：有步骤失败" : "中"}
        </Tag>
      )}
    </>
  );
}

/** 离到期还有几天（负数 = 已过期）；不到期为 null */
export function daysLeft(iso: string | null): number | null {
  if (!iso) return null;
  return Math.floor((new Date(iso).getTime() - Date.now()) / 86_400_000);
}

/** 到期：日期 + 还有几天 / 已过期几天（快到期、已过期标颜色） */
export function Expiry({ tenant }: { tenant: Tenant }) {
  if (tenant.status === "closed") return <span className="ops-muted">—</span>;
  if (!tenant.expires_at) return <span className="ops-muted">不到期</span>;
  const day = tenant.expires_at.slice(0, 10);
  const d = daysLeft(tenant.expires_at)!;
  if (tenant.status !== "active") return <span className="ops-muted ops-nw">{day}</span>;
  if (d < 0)
    return (
      <span style={{ color: "var(--danger)" }}>
        <span className="ops-nw">{day}</span>
        <div className="ops-sub ops-nw" style={{ color: "var(--danger)" }}>
          已过期 {-d} 天
        </div>
      </span>
    );
  if (d <= 30)
    return (
      <span>
        <span className="ops-nw">{day}</span>
        <div className="ops-sub ops-nw" style={{ color: "#b45309" }}>
          还有 {d} 天
        </div>
      </span>
    );
  return <span className="ops-nw">{day}</span>;
}

/** 人数 / 名额：进度条（90% 以上变橙） */
export function Seats({ tenant }: { tenant: Tenant }) {
  if (tenant.status === "closed") return <span className="ops-muted">—</span>;
  const users = tenant.users ?? 0;
  if (!tenant.max_users)
    return (
      <span className="ops-nw">
        {users} 人 <span className="ops-sub">· 不限</span>
      </span>
    );
  const p = Math.min(100, Math.round((users * 100) / tenant.max_users));
  return (
    <span className="ops-meter">
      <span className="bar">
        <i data-warn={p >= 90} style={{ width: `${p}%` }} />
      </span>
      <span className="ops-nw">
        {users} / {tenant.max_users}
      </span>
    </span>
  );
}
