/** 管理接口的返回形状（对着 kms/services/kms/src/atlas_kms/api/views.py）。时间都是 ISO 字符串。 */

import type { Level } from "@atlas/web-core";

export type { Level };
export type Op = "encrypt" | "decrypt" | "rewrap" | "data_key";
export type VersionState = "primary" | "enabled" | "disabled" | "pending_destroy" | "destroyed";

export interface Me {
  id: string;
  name: string;
  account: string;
  tenant_id: string;
  /** 「全部密钥」的级别 */
  key_all: Level;
  /** 授给单把密钥的级别 */
  key_levels: Record<string, Level>;
  can_audit: boolean;
  rotation_days: number;
  destroy_days: [number, number];
  max_plaintext: number;
}

export interface Counts {
  encrypt: number;
  decrypt: number;
  rewrap: number;
  data_key: number;
  denied: number;
  failed: number;
}

export interface KeySummary {
  id: string;
  code: string;
  purpose: string;
  status: "enabled" | "disabled";
  created_at: string;
  created_by: string | null;
  primary_version: number;
  primary_created_at: string;
  next_rotation: string;
  live_versions: number;
  pending_destroy: { version: number; destroy_after: string }[];
  callers: Record<string, Op[]>;
  last24h: Counts;
  /** 我对这把密钥的有效级别 */
  level: Level;
}

export interface KeyList {
  items: KeySummary[];
  callers: string[];
  rotation_days: number;
}

export interface VersionRow {
  version: number;
  state: VersionState;
  created_at: string;
  state_changed_at: string | null;
  destroy_after: string | null;
  destroyed_at: string | null;
  last_read: string | null;
  denied_since_disabled: number;
}

export interface CallerStat {
  caller: string;
  ops: Op[];
  last_call: string | null;
  last24h: Counts;
}

export interface KeyDetail extends KeySummary {
  rotation_days: number;
  versions: VersionRow[];
  caller_stats: CallerStat[];
  denied_callers: { caller: string; count: number; last: string | null; action: string | null }[];
}

export interface UsageDay {
  date: string;
  encrypt: number;
  decrypt: number;
  rewrap: number;
  data_key: number;
}

export interface AuditEvent {
  id: string;
  at: string;
  category: "crypto" | "admin";
  action: string;
  key_id: string | null;
  key_code: string | null;
  version: number | null;
  caller: string | null;
  actor_id: string | null;
  actor_name: string | null;
  tenant_id: string | null;
  params: Record<string, unknown> | null;
  outcome: "ok" | "denied" | "failed";
  reason: string | null;
  request_id: string | null;
  instance: string | null;
}

export interface AuditPage {
  items: AuditEvent[];
  total: number;
  since: string;
}

export interface RootStatus {
  source: string;
  path: string;
  instance: string;
  current: string;
  materials: number;
  roots: { id: string; current: boolean; materials: number; missing: boolean }[];
  can_rewrap: boolean;
}
