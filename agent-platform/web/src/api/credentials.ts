"use client";

/**
 * 凭据管理（c4-model/agent/credentials/design-credentials.html）。
 *
 * 五种凭据（SSH 密钥、令牌、账号密码、环境变量、文件），三级归属：我的（owner=me）、数字员工的
 * （owner=agent:<智能体 id>，只有智能体的所有者能管）、共享的（owner=shared，人人能看、管理员能改）。
 * 同一个位置（变量名、文件路径、网站）自己的覆盖共享的。代码仓库账号归 coderepo，这里每次现问。
 * ★ 接口里没有原文：不能下载，改原文就重新填一份。
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { http } from "@/lib/http";

export type CredentialKind = "ssh" | "token" | "password" | "env" | "file";
export type OwnerRef = "me" | "shared" | `agent:${string}`;

/** 凭据用于哪个网站：来源 + 来源里的编号（常见站点的名字 / 代码仓库实例 id / 主机[:端口]） */
export interface SiteRef {
  source: "builtin" | "coderepo" | "custom";
  ref: string;
}

/** 页面里当 React key、选中集合的标识用。★ 只拿来比相等，不要拆开解析 */
export function siteKey(s: SiteRef): string {
  return JSON.stringify([s.source, s.ref]);
}

export function toSiteRef(s: SiteRef): SiteRef {
  return { source: s.source, ref: s.ref };
}

export interface CredentialSite extends SiteRef {
  name: string;
  ssh?: string | null;
  hosts: string[];
  /** 代码托管网站：令牌按它的规矩带，不用选带法 */
  code_host: boolean;
  add_key_url?: string | null;
  instance_id?: string | null;
  can_manage_keys: boolean;
  healthy: boolean;
  /** SSH 主机的身份变了：这一轮暂停它的 SSH，等人核对 */
  changed: boolean;
  fingerprints: string[];
  pending: string[];
}

export interface CredentialRegistration {
  id: string;
  instance_id: string;
  instance_name: string;
  username: string;
  version: number;
  state: "registered" | "failed" | "delete_pending";
  error?: string | null;
}

export interface Credential {
  id: string;
  kind: CredentialKind;
  name: string;
  enabled: boolean;
  version: number;
  sites: CredentialSite[];
  key_type?: string | null;
  fingerprint?: string | null;
  public_key?: string | null;
  source?: "import" | "generate" | null;
  repo: boolean;
  tail?: string | null;
  how?: "bearer" | "basic" | "header" | null;
  username?: string | null;
  header?: string | null;
  secret?: boolean | null;
  value?: string | null;
  path?: string | null;
  lines?: number | null;
  note?: string | null;
  created_at: string;
  updated_at: string;
  last_used_at?: string | null;
  registrations: CredentialRegistration[];
}

export interface SharedCredential extends Credential {
  overridden_by?: string | null;
  partial: boolean;
}

export interface CredentialOwner {
  kind: "me" | "shared" | "agent";
  ref: OwnerRef;
  name: string;
  count: number;
  can_manage: boolean;
  agent_id?: string | null;
  avatar_key?: string | null;
  use_shared?: boolean | null;
}

export interface CredentialOwners {
  me: CredentialOwner;
  agents: CredentialOwner[];
  shared: CredentialOwner;
}

export interface CredentialList {
  owner: CredentialOwner;
  data: Credential[];
  shared: SharedCredential[];
}

/** 添加：按类型填（见 CredentialIn）；register = 同时登记到这些 coderepo 实例上的账号 */
export interface CredentialDraft {
  kind: CredentialKind;
  name?: string | null;
  sites?: SiteRef[];
  secret?: string;
  private_key?: string;
  passphrase?: string;
  generate?: boolean;
  username?: string;
  how?: "bearer" | "basic" | "header";
  header?: string;
  secret_flag?: boolean;
  note?: string;
  register?: string[];
}

export type CredentialPatch = Partial<Omit<CredentialDraft, "kind" | "private_key" | "passphrase" | "generate" | "register">> & {
  enabled?: boolean;
};

export interface SshInspect {
  key_type: string;
  fingerprint: string;
  comment: string;
  public_key: string;
}

export interface RepoInstance {
  id: string;
  name: string;
  kind: string;
  base_url: string;
  ssh_endpoint: string | null;
  can_create: boolean;
  can_manage_keys: boolean;
  healthy: boolean;
}

export interface RepoAccount {
  instance_id: string;
  instance_name: string;
  username: string;
  state: "linked" | "invited";
  created_by_platform: boolean;
  external?: boolean | null;
}

export interface RepoOverview {
  /** 没接入代码仓库时为假：页面不显示这一块 */
  enabled: boolean;
  instances: RepoInstance[];
  accounts: RepoAccount[];
  error?: string | null;
}

export interface CredentialSummary {
  acts_as_itself: boolean;
  count: number;
  use_shared: boolean;
  can_manage: boolean;
  owner_ref?: OwnerRef | null;
}

const KEY = ["credentials"] as const;
const q = (owner: OwnerRef) => `owner=${encodeURIComponent(owner)}`;

export function useCredentialOwners() {
  return useQuery({
    queryKey: [...KEY, "owners"],
    queryFn: () => http.get<CredentialOwners>("/v1/credential-owners"),
  });
}

export function useCredentials(owner: OwnerRef) {
  return useQuery({
    queryKey: [...KEY, owner, "list"],
    queryFn: () => http.get<CredentialList>(`/v1/credentials?${q(owner)}`),
  });
}

export function useCredentialSites(enabled = true) {
  return useQuery({
    queryKey: [...KEY, "sites"],
    queryFn: () => http.get<{ data: CredentialSite[]; error?: string | null }>("/v1/credential-sites"),
    enabled,
    staleTime: 60_000,
  });
}

export function useRepoAccounts(owner: OwnerRef, enabled = true) {
  return useQuery({
    queryKey: [...KEY, owner, "repo"],
    queryFn: () => http.get<RepoOverview>(`/v1/credentials/repo-accounts?${q(owner)}`),
    enabled: enabled && owner !== "shared",
  });
}

export function useCredentialSummary(agentId: string, enabled = true) {
  return useQuery({
    queryKey: [...KEY, "summary", agentId],
    queryFn: () => http.get<CredentialSummary>(`/v1/agents/${agentId}/credential-summary`),
    enabled,
  });
}

/** 当场认私钥（不保存）：设了口令的回 400 private_key_passphrase_required */
export function useInspectSsh() {
  return useMutation({
    mutationFn: (body: { private_key: string; passphrase?: string }) =>
      http.post<SshInspect>("/v1/credentials/inspect-ssh", body),
  });
}

export function useCredentialActions(owner: OwnerRef) {
  const qc = useQueryClient();
  const done = () => void qc.invalidateQueries({ queryKey: KEY });
  return {
    add: useMutation({
      mutationFn: (body: CredentialDraft) => http.post<Credential>(`/v1/credentials?${q(owner)}`, body),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: CredentialPatch & { id: string }) =>
        http.patch<Credential>(`/v1/credentials/${id}`, body),
      onSuccess: done,
    }),
    rotate: useMutation({
      mutationFn: (id: string) => http.post<Credential>(`/v1/credentials/${id}/rotate`),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) => http.del<void>(`/v1/credentials/${id}`),
      onSuccess: done,
    }),
    setUseShared: useMutation({
      mutationFn: (useShared: boolean) =>
        http.put<CredentialOwner>(`/v1/credentials/settings?${q(owner)}`, { use_shared: useShared }),
      onSuccess: done,
    }),
    acceptHost: useMutation({
      mutationFn: (ssh: string) => {
        const [host, port = "22"] = ssh.split(":");
        return http.post<CredentialSite>(`/v1/credential-sites/hosts/${host}/${port}/accept`);
      },
      onSuccess: done,
    }),
    createAccount: useMutation({
      mutationFn: (body: { instance_id: string; username?: string }) =>
        http.post<{ account: RepoAccount; credential: Credential; registration: CredentialRegistration }>(
          `/v1/credentials/repo-accounts?${q(owner)}`,
          body,
        ),
      onSuccess: done,
    }),
    register: useMutation({
      mutationFn: ({ id, instance_id }: { id: string; instance_id: string }) =>
        http.post<CredentialRegistration>(`/v1/credentials/${id}/registrations`, { instance_id }),
      onSuccess: done,
    }),
    retry: useMutation({
      mutationFn: ({ id, rid }: { id: string; rid: string }) =>
        http.post<CredentialRegistration | undefined>(`/v1/credentials/${id}/registrations/${rid}/retry`),
      onSuccess: done,
    }),
    unregister: useMutation({
      mutationFn: ({ id, rid }: { id: string; rid: string }) =>
        http.del<CredentialRegistration | undefined>(`/v1/credentials/${id}/registrations/${rid}`),
      onSuccess: done,
    }),
  };
}

/** 页面路径 ↔ 主体 */
export function ownerHref(owner: OwnerRef): string {
  if (owner === "me") return "/credentials";
  if (owner === "shared") return "/credentials/shared";
  return `/credentials/agents/${owner.slice("agent:".length)}`;
}
