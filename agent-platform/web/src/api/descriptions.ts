"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { DescriptionOut, QuestionIn } from "@atlas/api-types/agent";

import { http } from "@/lib/http";

export type {
  AnswerOut as TestAnswer,
  DescriptionOut as Description,
  QuestionOut as TestQuestion,
  ScoreOut as Score,
  ServiceDescriptionsOut as ServiceDescriptions,
} from "@atlas/api-types/agent";

const ROOT = "descriptions";
const POLL_MS = 1_500;

const k = {
  skill: (slug: string) => [ROOT, "skill", slug] as const,
  service: (name: string) => [ROOT, "service", name] as const,
  weak: [ROOT, "weak"] as const,
  one: (id: string) => [ROOT, "one", id] as const,
};

const untested = (one: DescriptionOut | null) => one?.state === "untested";
const working = (one: DescriptionOut | null | undefined) => !!one?.progress;
const poll = (busy: boolean) => (busy ? POLL_MS : false);

export function useSkillDescription(slug: string, enabled = true) {
  return useQuery({
    queryKey: k.skill(slug),
    queryFn: async () => {
      const seen = await http.get(`/v1/descriptions/skills/${slug}`);
      return untested(seen) ? http.post(`/v1/descriptions/skills/${slug}`) : seen;
    },
    enabled,
    refetchInterval: (q) => poll(working(q.state.data)),
  });
}

export function useServiceDescriptions(name: string, enabled = true) {
  return useQuery({
    queryKey: k.service(name),
    queryFn: async () => {
      const seen = await http.get(`/v1/descriptions/services/${name}`);
      return untested(seen.service) || seen.tools.some(untested)
        ? http.post(`/v1/descriptions/services/${name}`)
        : seen;
    },
    enabled,
    refetchInterval: (q) => poll(working(q.state.data?.service) || !!q.state.data?.tools.some(working)),
  });
}

export function useDescription(id: string, enabled = true) {
  return useQuery({
    queryKey: k.one(id),
    queryFn: () => http.get(`/v1/descriptions/${id}`),
    enabled,
    refetchInterval: (q) => poll(working(q.state.data)),
  });
}

export function useWeakDescriptions(enabled: boolean) {
  return useQuery({ queryKey: k.weak, queryFn: () => http.get("/v1/descriptions/weak"), enabled });
}

export function useDescriptionsChanged() {
  const qc = useQueryClient();
  return () => qc.invalidateQueries({ queryKey: [ROOT] });
}

export function useRetest() {
  const done = useDescriptionsChanged();
  return {
    skill: useMutation({
      mutationFn: (slug: string) => http.post(`/v1/descriptions/skills/${slug}`),
      onSuccess: done,
    }),
    service: useMutation({
      mutationFn: (name: string) => http.post(`/v1/descriptions/services/${name}`),
      onSuccess: done,
    }),
  };
}

export function useDescriptionActions(id: string) {
  const done = useDescriptionsChanged();
  return {
    suggest: useMutation({ mutationFn: () => http.post(`/v1/descriptions/${id}/suggestion`), onSuccess: done }),
    dismiss: useMutation({ mutationFn: () => http.del(`/v1/descriptions/${id}/suggestion`), onSuccess: done }),
    questions: useMutation({
      mutationFn: (questions: QuestionIn[]) => http.put(`/v1/descriptions/${id}/questions`, { questions }),
      onSuccess: done,
    }),
  };
}
