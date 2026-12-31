import type { ChannelKind, Engine, Level, RuleDef, RuleRunOut, RuleState } from "@atlas/api-types/monitoring";
import { PAGE_SIZE } from "@atlas/ui";
import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { api } from "./api";

export interface AlertFilter {
  ended: boolean;
  search?: string;
  level?: Level;
}

export interface RuleFilter {
  search?: string;
  engine?: Engine;
  state?: RuleState;
}

export interface JudgeAsk {
  askedAt: string;
  engine: Engine;
  definition: RuleDef;
  result: RuleRunOut;
  rule_uuid: string | null;
}

const from = (page: number) => ({ limit: PAGE_SIZE, offset: (page - 1) * PAGE_SIZE });

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api.get("/me"), retry: false, staleTime: 30_000 });
}

export function useAlerts(filter: AlertFilter, page: number) {
  return useQuery({
    queryKey: ["alerts", filter, page],
    queryFn: () => api.get("/alerts", { ...filter, ...from(page) }),
    placeholderData: keepPreviousData,
    refetchInterval: 60_000,
  });
}

export function useAlert(id: string) {
  return useQuery({ queryKey: ["alert", id], queryFn: () => api.get(`/alerts/${id}`) });
}

export function useAlertTrend(id: string) {
  return useQuery({ queryKey: ["alert", id, "trend"], queryFn: () => api.get(`/alerts/${id}/trend`) });
}

export function useNotices(id: string, page: number) {
  return useQuery({
    queryKey: ["alert", id, "notices", page],
    queryFn: () => api.get(`/alerts/${id}/notices`, from(page)),
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (q.state.data?.data.some((n) => n.status === "waiting") ? 5_000 : false),
  });
}

export function useRules(filter: RuleFilter, page: number) {
  return useQuery({
    queryKey: ["rules", filter, page],
    queryFn: () => api.get("/rules", { ...filter, ...from(page) }),
    placeholderData: keepPreviousData,
  });
}

export function useRule(id: string, editing?: () => number | null) {
  return useQuery({
    queryKey: ["rule", id],
    queryFn: () => api.get(`/rules/${id}`),
    refetchOnWindowFocus: (q) => !!editing && q.state.data?.revision !== editing(),
  });
}

export function useVersions(id: string, page: number) {
  return useQuery({
    queryKey: ["rule", id, "versions", page],
    queryFn: () => api.get(`/rules/${id}/versions`, from(page)),
    placeholderData: keepPreviousData,
  });
}

export const judge = ({ engine, definition, result, rule_uuid }: Omit<JudgeAsk, "askedAt">) =>
  api.post("/rules/judge", { engine, definition, rule_uuid, columns: result.columns, rows: result.rows, more: result.more, data_until: result.data_until });

export function useJudged(ask: JudgeAsk | null) {
  return useQuery({
    queryKey: ["judge", ask && [ask.askedAt, ask.engine, ask.definition, ask.rule_uuid]],
    queryFn: () => judge(ask!),
    enabled: ask !== null,
    placeholderData: keepPreviousData,
    staleTime: 60_000,
    gcTime: 10_000,
  });
}

export function useChoices() {
  return useQuery({ queryKey: ["channels", "choices"], queryFn: () => api.get("/channels/choices") });
}

export function useChannels() {
  return useQuery({ queryKey: ["channels"], queryFn: () => api.get("/channels") });
}

export function useBots(kind: ChannelKind, q: string, enabled = true) {
  return useQuery({ queryKey: ["bots", kind, q], queryFn: () => api.get("/bots", { kind, q }), enabled, placeholderData: keepPreviousData });
}

export function usePeople(q: string) {
  return useQuery({ queryKey: ["people", q], queryFn: () => api.get("/people", { q }), enabled: q !== "", placeholderData: keepPreviousData });
}
