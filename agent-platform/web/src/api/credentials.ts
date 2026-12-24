"use client";

/**
 * 凭据管理（c4-model/agent/credentials/design-credentials.html）。
 *
 * 五种凭据（SSH 密钥、令牌、账号密码、环境变量、文件），三级归属：我的（owner=me）、数字员工的
 * （owner=agent:<智能体 id>，只有智能体的所有者能管）、共享的（owner=shared，人人能看、管理员能改）。
 * 同一个位置（变量名、文件路径、网站）自己的覆盖共享的。代码仓库账号归 coderepo，这里每次现问。
 * ★ 接口里没有原文：不能下载，改原文就重新填一份。
 */
import type { AgentRepoAccountIn, CredentialIn, CredentialOut, CredentialPatchIn, SiteRefIn, SshInspectIn } from "@atlas/api-types/agent";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { http } from "@/lib/http";

export type {
  CredentialIn as CredentialDraft,
  CredentialListOut as CredentialList,
  CredentialOut as Credential,
  CredentialOwnerOut as CredentialOwner,
  CredentialOwnersOut as CredentialOwners,
  CredentialPatchIn as CredentialPatch,
  CredentialRegistrationOut as CredentialRegistration,
  CredentialSiteOut as CredentialSite,
  CredentialSummaryOut as CredentialSummary,
  RepoAccountOut as RepoAccount,
  RepoInstanceOut as RepoInstance,
  RepoOverviewOut as RepoOverview,
  SharedCredentialOut as SharedCredential,
  /** 凭据用于哪个网站：来源 + 来源里的编号（常见站点的名字 / 代码仓库实例 id / 主机[:端口]） */
  SiteRefIn as SiteRef,
  SshInspectOut as SshInspect,
} from "@atlas/api-types/agent";

export type CredentialKind = CredentialOut["kind"];
export type OwnerRef = "me" | "shared" | `agent:${string}`;

/** 页面里当 React key、选中集合的标识用。★ 只拿来比相等，不要拆开解析 */
export function siteKey(s: SiteRefIn): string {
  return JSON.stringify([s.source, s.ref]);
}

export function toSiteRef(s: SiteRefIn): SiteRefIn {
  return { source: s.source, ref: s.ref };
}

const KEY = ["credentials"] as const;

export function useCredentialOwners() {
  return useQuery({
    queryKey: [...KEY, "owners"],
    queryFn: () => http.get("/v1/credential-owners"),
  });
}

export function useCredentials(owner: OwnerRef) {
  return useQuery({
    queryKey: [...KEY, owner, "list"],
    queryFn: () => http.get("/v1/credentials", { owner }),
  });
}

export function useCredentialSites(enabled = true) {
  return useQuery({
    queryKey: [...KEY, "sites"],
    queryFn: () => http.get("/v1/credential-sites"),
    enabled,
    staleTime: 60_000,
  });
}

export function useRepoAccounts(owner: OwnerRef, enabled = true) {
  return useQuery({
    queryKey: [...KEY, owner, "repo"],
    queryFn: () => http.get("/v1/credentials/repo-accounts", { owner }),
    enabled: enabled && owner !== "shared",
  });
}

export function useCredentialSummary(agentId: string, enabled = true) {
  return useQuery({
    queryKey: [...KEY, "summary", agentId],
    queryFn: () => http.get(`/v1/agents/${agentId}/credential-summary`),
    enabled,
  });
}

/** 当场认私钥（不保存）：设了口令的回 400 private_key_passphrase_required */
export function useInspectSsh() {
  return useMutation({
    mutationFn: (body: SshInspectIn) =>
      http.post("/v1/credentials/inspect-ssh", body),
  });
}

export function useCredentialActions(owner: OwnerRef) {
  const qc = useQueryClient();
  const done = () => void qc.invalidateQueries({ queryKey: KEY });
  return {
    add: useMutation({
      mutationFn: (body: CredentialIn) => http.post("/v1/credentials", body, { query: { owner } }),
      onSuccess: done,
    }),
    update: useMutation({
      mutationFn: ({ id, ...body }: CredentialPatchIn & { id: string }) =>
        http.patch(`/v1/credentials/${id}`, body),
      onSuccess: done,
    }),
    rotate: useMutation({
      mutationFn: (id: string) => http.post(`/v1/credentials/${id}/rotate`),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) => http.del(`/v1/credentials/${id}`),
      onSuccess: done,
    }),
    setUseShared: useMutation({
      mutationFn: (useShared: boolean) =>
        http.put("/v1/credentials/settings", { use_shared: useShared }, { query: { owner } }),
      onSuccess: done,
    }),
    acceptHost: useMutation({
      mutationFn: (ssh: string) => {
        const [host, port = "22"] = ssh.split(":");
        return http.post(`/v1/credential-sites/hosts/${host}/${port}/accept`);
      },
      onSuccess: done,
    }),
    createAccount: useMutation({
      mutationFn: (body: AgentRepoAccountIn) =>
        http.post("/v1/credentials/repo-accounts", body, { query: { owner } }),
      onSuccess: done,
    }),
    register: useMutation({
      mutationFn: ({ id, instance_id }: { id: string; instance_id: string }) =>
        http.post(`/v1/credentials/${id}/registrations`, { instance_id }),
      onSuccess: done,
    }),
    retry: useMutation({
      mutationFn: ({ id, rid }: { id: string; rid: string }) =>
        http.post(`/v1/credentials/${id}/registrations/${rid}/retry`),
      onSuccess: done,
    }),
    unregister: useMutation({
      mutationFn: ({ id, rid }: { id: string; rid: string }) =>
        http.del(`/v1/credentials/${id}/registrations/${rid}`),
      onSuccess: done,
    }),
  };
}

/** 页面路径 ↔ 主体（接口给的 ref 原样传进来） */
export function ownerHref(owner: string): string {
  if (owner === "me") return "/credentials";
  if (owner === "shared") return "/credentials/shared";
  return `/credentials/agents/${owner.slice("agent:".length)}`;
}
