"use client";

export { api, sys, UC } from "./api";
export {
  AppIcon, CopyAll, ErrorBox, OBSERVER_TIP, OnceBox, OneTimeSecret, OWNER_TIP, QUOTA_LABEL, quotaText, ResultTag, SquareIcon, SystemIcon, UsageBar,
} from "./common";
export { OperatorGate, ServiceConsole, type OpsApp } from "./console";
export { bytes, dateTime, GB, limit } from "./format";
export { Frame, isUnder, SideList, type NavLink } from "./frame";
export { OPSCENTER, opsUrl } from "./links";
export { CapacityPage } from "./pages/capacity";
export { JobsPage } from "./pages/jobs";
export { ParamsPage } from "./pages/params";
export { QuotaEditor, QuotaModal } from "./quota";
export { access, systemName, TENANT_MODULE, useAccess, useMe, useSystems, withCapability, type Access } from "./session";
export { allActiveTenantIds, useTenants, useTenantsById, useTenantsInProgress } from "./tenants";
export type {
  AppInfo, CapacityTotal, Initiator, Level, Me, ModuleAccess, OperationBrief, OperationKind, Quota, Quotas, SystemInfo, Tenant, TenantPage,
  TenantQuota, TenantState, TenantUsage,
} from "./types";
