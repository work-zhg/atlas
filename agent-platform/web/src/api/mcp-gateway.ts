"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import type {
  ConnectIn,
  ConnectProblem,
  CredentialIn,
  CredentialType,
  DescribeIn,
  ImportIn,
  KeyStatus,
  MemberIn,
  MemberOut,
  MoveIn,
  ServicePatch,
  ServiceOut,
  ToolIn,
  ToolPatch,
} from "@atlas/api-types/mcpgateway";

import { mcpGatewayHttp as gw } from "@/lib/http";

export type {
  ConnectIn as GwConnect,
  ConnectProblem as GwConnectProblem,
  DiscoveredOut as GwDiscovered,
  DiscoveredToolOut as GwDiscoveredTool,
  KeyOut as GwKey,
  MeOut as GwMe,
  MemberIn as GwMemberIn,
  MemberKind as GwMemberKind,
  MemberOut as GwMember,
  MoveIn as GwMove,
  OwnerOut as GwOwner,
  PersonOut as GwPerson,
  ScopeOut as GwScope,
  ServiceDetailOut as GwServiceDetail,
  ServiceKind as GwKind,
  ServiceOut as GwService,
  ToolIn as GwToolIn,
  ToolOut as GwTool,
  ToolPatch as GwToolPatch,
  TryOut as GwTried,
} from "@atlas/api-types/mcpgateway";

export type GwManage = NonNullable<ServiceOut["manage"]>;

export type GwCredentialIn = CredentialIn & { type: CredentialType };

export interface ConnectDetails {
  problem?: ConnectProblem;
  hint?: string;
  auth?: GwCredentialIn;
}

export interface GwKeyQuery {
  status?: KeyStatus;
  q?: string;
  limit: number;
  offset: number;
}

const ROOT = "mcpgw";
const k = {
  me: [ROOT, "me"] as const,
  services: [ROOT, "services"] as const,
  service: (name: string) => [ROOT, "service", name] as const,
  scope: (name: string) => [ROOT, "scope", name] as const,
  myKey: [ROOT, "keys", "me"] as const,
  keys: (query: GwKeyQuery) => [ROOT, "keys", "list", query] as const,
  users: (q: string) => [ROOT, "users", q] as const,
  agents: (q: string) => [ROOT, "agents", q] as const,
};

export function useGwMe() {
  return useQuery({
    queryKey: k.me,
    queryFn: () => gw.get("/api/v1/me"),
    staleTime: 60_000,
    retry: false,
  });
}

export function useGwServices(enabled = true) {
  return useQuery({
    queryKey: k.services,
    queryFn: () => gw.get("/api/v1/services"),
    staleTime: 15_000,
    retry: 1,
    enabled,
  });
}

export function useGwService(name: string) {
  return useQuery({
    queryKey: k.service(name),
    queryFn: () => gw.get(`/api/v1/services/${name}`),
  });
}

export function useGwScope(name: string, enabled = true) {
  return useQuery({
    queryKey: k.scope(name),
    queryFn: () => gw.get(`/api/v1/services/${name}/scope`),
    enabled,
  });
}

export function useGwUsers(q: string, enabled: boolean) {
  return useQuery({
    queryKey: k.users(q),
    queryFn: () => gw.get("/api/v1/users", { q }),
    enabled: enabled && q.length > 0,
    placeholderData: (prev) => prev,
  });
}

export function useGwAgents(q: string, enabled: boolean) {
  return useQuery({
    queryKey: k.agents(q),
    queryFn: () => gw.get("/api/v1/agents", { q }),
    enabled,
    placeholderData: (prev) => prev,
  });
}

export function useGwMyKey() {
  return useQuery({ queryKey: k.myKey, queryFn: () => gw.get("/api/v1/keys/me") });
}

export function useGwKeys(query: GwKeyQuery, enabled: boolean) {
  return useQuery({
    queryKey: k.keys(query),
    queryFn: () => gw.get("/api/v1/keys", { ...query }),
    enabled,
    placeholderData: (prev) => prev,
  });
}

const TOUCHED: unknown[] = [ROOT, "tools", "descriptions"];

function useGwMutation<I, O>(mutationFn: (input: I) => Promise<O>, goneName?: (input: I, out: O) => string | false) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn,
    onSettled: (out, error, input) => {
      const gone = !error && goneName?.(input, out as O);
      void qc.invalidateQueries({
        predicate: ({ queryKey }) => TOUCHED.includes(queryKey[0]) && !(gone && queryKey.includes(gone)),
      });
    },
  });
}

export function useConnectService() {
  return useGwMutation((body: ConnectIn) => gw.post("/api/v1/services", body));
}

export function useDiscardDraft() {
  return useGwMutation(
    (name: string) => gw.del(`/api/v1/services/${name}`),
    (name) => name,
  );
}

export function useServiceActions(name: string) {
  const base = `/api/v1/services/${name}` as const;
  return {
    patch: useGwMutation(
      (body: ServicePatch) => gw.patch(base, body),
      (_, saved) => saved.name !== name && name,
    ),
    move: useGwMutation((body: MoveIn) => gw.put(`${base}/connection`, body)),
    credential: useGwMutation((body: CredentialIn) => gw.put(`${base}/credential`, body)),
    enable: useGwMutation(() => gw.post(`${base}/enable`)),
    disable: useGwMutation(() => gw.post(`${base}/disable`)),
    refresh: useGwMutation(() => gw.post(`${base}/refresh`)),
    test: useGwMutation(() => gw.post(`${base}/test`)),
    acknowledge: useGwMutation(() => gw.post(`${base}/acknowledge`)),
    describe: useGwMutation((body: DescribeIn) => gw.put(`${base}/descriptions`, body)),
    rediscover: useMutation({
      mutationFn: (file: string | null) => gw.post(`${base}/rediscover`, { file }),
    }),
    importTools: useGwMutation((body: ImportIn) => gw.post(`${base}/import`, body)),
  };
}

export function useToolActions(service: string) {
  const base = `/api/v1/services/${service}/tools` as const;
  return {
    add: useGwMutation((body: ToolIn) => gw.post(base, body)),
    switch: useGwMutation(({ tools, active }: { tools: string[]; active: boolean }) =>
      gw.post(`${base}/status`, { tools, active }),
    ),
    update: useGwMutation(({ tool, ...body }: ToolPatch & { tool: string }) => gw.patch(`${base}/${tool}`, body)),
    remove: useGwMutation((tool: string) => gw.del(`${base}/${tool}`)),
    call: useMutation({
      mutationFn: ({ tool, args }: { tool: string; args: Record<string, unknown> }) =>
        gw.post(`${base}/${tool}/call`, { arguments: args }),
    }),
  };
}

export function useScopeActions(service: string) {
  const base = `/api/v1/services/${service}` as const;
  return {
    everyone: useGwMutation((everyone: boolean) => gw.put(`${base}/scope`, { everyone })),
    put: useGwMutation((members: MemberIn[]) => gw.put(`${base}/scope/members`, { members })),
    remove: useGwMutation(({ kind, id }: Pick<MemberOut, "kind" | "id">) =>
      gw.del(`${base}/scope/members/${kind}/${id}`),
    ),
    addOwner: useGwMutation((userId: string) => gw.post(`${base}/owners`, { user_id: userId })),
    removeOwner: useGwMutation((userId: string) => gw.del(`${base}/owners/${userId}`)),
  };
}

export function useMyKeyActions() {
  return {
    create: useGwMutation(() => gw.post("/api/v1/keys/me")),
    reset: useGwMutation(() => gw.post("/api/v1/keys/me/reset")),
    block: useGwMutation(() => gw.post("/api/v1/keys/me/block")),
    unblock: useGwMutation(() => gw.post("/api/v1/keys/me/unblock")),
  };
}

export function useKeyActions() {
  return {
    block: useGwMutation((id: string) => gw.post(`/api/v1/keys/${id}/block`)),
    unblock: useGwMutation((id: string) => gw.post(`/api/v1/keys/${id}/unblock`)),
  };
}
