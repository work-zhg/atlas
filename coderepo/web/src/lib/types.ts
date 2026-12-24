/** 管理接口的返回（对着 coderepo/services/coderepo/src/atlas_coderepo/api/schemas.py）。 */

import type { Level } from "@atlas/web-core";

export type { Level };
export type HostKind = "gitlab" | "github" | "gitea";
export type Health = "ok" | "unauthorized" | "unreachable";
export type CapabilityKey = "create_user" | "manage_keys" | "grant" | "expire" | "block_user" | "filter_by_user";

export interface Me {
  uid: string;
  name: string;
  all_level: Level;
  can_connect: boolean;
}

export interface Capability {
  key: CapabilityKey;
  name: string;
  supported: boolean;
  reason: string | null;
}

export interface Role {
  key: string;
  name: string;
  en: string;
  hint: string;
  grantable: boolean;
}

export interface Instance {
  instance_uuid: string;
  kind: HostKind;
  kind_title: string;
  name: string;
  base_url: string;
  ssh_endpoint: string | null;
  health: Health;
  health_text: string;
  health_reason: string | null;
  health_since: string | null;
  level: Level;
  capabilities: Capability[];
  roles: Role[];
  manage_role: string;
  credential_hint: string | null;
  credential_expires_at: string | null;
  github_app_id: number | null;
  github_installation_id: number | null;
  human_username_rule: "same_as_account" | "email_prefix" | null;
  agent_prefix: string | null;
  agent_mail_domain: string | null;
  created_by: string | null;
  created_at: string | null;
}

export interface HostInfo {
  kind: HostKind;
  version: string;
  holder: string;
  is_admin: boolean;
  scopes: string[] | null;
  ssh_endpoint: string | null;
  expires_at: string | null;
  problems: string[];
  warnings: string[];
  capabilities: Capability[];
}

export interface Subject {
  uid: string;
  kind: "human" | "digital";
  name: string;
  account: string;
  email: string | null;
  dept: string | null;
  owner_uid: string | null;
  owner_name: string | null;
  active: boolean;
}

export interface RemoteUser {
  id: string;
  username: string;
  name: string;
  email: string | null;
  blocked: boolean;
  external: boolean;
}

export type LinkState = "linked" | "invited" | "rejected";

export interface Account {
  account_uuid: string;
  instance_uuid: string;
  remote_user_id: string;
  username: string;
  state: LinkState;
  created_by_platform: boolean;
  linked_by: string | null;
  linked_at: string | null;
}

export type ProjectKind = "project" | "group";

export interface Project {
  kind: ProjectKind;
  id: string;
  path: string;
  name: string;
  description: string;
  web_url: string;
}

export interface ProjectsPage {
  items: Project[];
  page: number;
  /** 实例不一定给总数，只说后面还有没有 */
  has_more: boolean;
  filtered: boolean;
  notice: string | null;
}

export interface GroupRef {
  path: string;
  max_role: string | null;
}

export interface ProjectDetail extends Project {
  ancestors: GroupRef[];
  shares: GroupRef[];
}

export type Source = "direct" | "inherited" | "shared";

export interface MemberRow {
  remote_user_id: string;
  username: string;
  role: string;
  expires_on: string | null;
  source: Source;
  source_path: string | null;
  direct_role: string | null;
  blocked: boolean;
  subject: Subject | null;
}

export interface MembersPage {
  project: ProjectDetail;
  members: MemberRow[];
  unmatched: MemberRow[];
  can_manage: boolean;
  max_role: string | null;
  my_role: string | null;
  roles: Role[];
  manage_role: string;
}

export interface AddResult {
  subject_uid: string;
  username: string;
  created_account: boolean;
}

export interface DirectoryRow {
  subject: Subject;
  account: Account | null;
}

export interface DirectoryPage {
  items: DirectoryRow[];
  total: number;
  /** 在这个实例上还没有账号的人数（不受筛选影响） */
  without_account: number;
}

export interface Key {
  id: string;
  title: string;
  fingerprint: string | null;
  type: string | null;
  created_at: string | null;
  from_atlas: boolean;
}

export interface MemberDetail {
  subject: Subject;
  account: Account | null;
  remote: RemoteUser | null;
  keys: Key[] | null;
  error: string | null;
}

export interface Candidate {
  remote: RemoteUser;
  subject: Subject;
}

export interface BlockResult {
  instance_uuid: string;
  instance_name: string;
  username: string;
  outcome: "done" | "skipped" | "failed";
  reason: string | null;
}
