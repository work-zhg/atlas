"use client";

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
  SiteRefIn as SiteRef,
  SshInspectOut as SshInspect,
} from "@atlas/api-types/agent";

export type CredentialKind = CredentialOut["kind"];
export type OwnerRef = "me" | "shared" | `agent:${string}`;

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

export function ownerHref(owner: string): string {
  if (owner === "me") return "/credentials";
  if (owner === "shared") return "/credentials/shared";
  return `/credentials/agents/${owner.slice("agent:".length)}`;
}
