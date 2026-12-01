"use client";

/**
 * SSH 密钥（c4-model/agent/credentials/design-credentials.html）。
 *
 * 归权限主体：「我的」是以人为权限的智能体在我的沙箱里用的；「智能体的」是它的数字员工的（编辑者管）。
 * 新建两步：先取主机公钥核对指纹（不落库），再带着核对过的指纹去建（服务端重取比对）。
 * ★ 接口里没有私钥：不能下载、不能导入。
 */
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { http } from "@/lib/http";

export type SshKeyScope = { kind: "me" } | { kind: "agent"; agentId: string };

export interface HostKey {
  type: string;
  fingerprint: string;
}

export interface HostProbe {
  host: string;
  port: number;
  host_keys: HostKey[];
}

export interface SshKey {
  id: string;
  name: string;
  host: string;
  port: number;
  public_key: string;
  fingerprint: string;
  enabled: boolean;
  version: number;
  host_keys: HostKey[];
  created_at: string;
  updated_at: string;
  last_delivered_at?: string | null;
}

export interface SshKeyEvent {
  id: string;
  key_id: string;
  kind: "created" | "disabled" | "enabled" | "rekeyed" | "host_trusted" | "deleted";
  key_name: string;
  endpoint: string;
  fingerprint: string;
  actor_id: string;
  actor_name: string;
  at: string;
}

const KEY = ["ssh-keys"] as const;

function base(scope: SshKeyScope): string {
  return scope.kind === "me" ? "/v1/me/ssh-keys" : `/v1/agents/${scope.agentId}/ssh-keys`;
}

function scopeKey(scope: SshKeyScope): string {
  return scope.kind === "me" ? "me" : scope.agentId;
}

export function endpointText(k: { host: string; port: number }): string {
  return k.port === 22 ? k.host : `${k.host}:${k.port}`;
}

export function useSshKeys(scope: SshKeyScope, enabled = true) {
  return useQuery({
    queryKey: [...KEY, scopeKey(scope), "list"],
    queryFn: () => http.get<{ data: SshKey[] }>(base(scope)),
    enabled,
  });
}

export function useSshKeyEvents(scope: SshKeyScope, enabled = true) {
  return useQuery({
    queryKey: [...KEY, scopeKey(scope), "events"],
    queryFn: () => http.get<{ data: SshKeyEvent[] }>(`${base(scope)}/events`),
    enabled,
  });
}

/** 取主机公钥（核对用，不落库）：连不上回 400 ssh_host_unreachable */
export function useProbeHost() {
  return useMutation({
    mutationFn: (body: { host: string; port: number }) => http.post<HostProbe>("/v1/ssh-keys/probe", body),
  });
}

export function useSshKeyActions(scope: SshKeyScope) {
  const qc = useQueryClient();
  const done = () => void qc.invalidateQueries({ queryKey: [...KEY, scopeKey(scope)] });
  return {
    create: useMutation({
      mutationFn: (body: { name: string; host: string; port: number; confirmed: string[] }) =>
        http.post<SshKey>(base(scope), body),
      onSuccess: done,
    }),
    setEnabled: useMutation({
      mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) =>
        http.patch<SshKey>(`/v1/ssh-keys/${id}`, { enabled }),
      onSuccess: done,
    }),
    regenerate: useMutation({
      mutationFn: (id: string) => http.post<SshKey>(`/v1/ssh-keys/${id}/regenerate`),
      onSuccess: done,
    }),
    trustHost: useMutation({
      mutationFn: ({ id, confirmed }: { id: string; confirmed: string[] }) =>
        http.post<SshKey>(`/v1/ssh-keys/${id}/host`, { confirmed }),
      onSuccess: done,
    }),
    remove: useMutation({
      mutationFn: (id: string) => http.del<void>(`/v1/ssh-keys/${id}`),
      onSuccess: done,
    }),
  };
}
