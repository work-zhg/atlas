"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { skillHttp } from "@/lib/http";
import type { ManagedSkillVersion } from "./skill-types";
import { qk } from "./keys";

export function useSkMe() {
  return useQuery({
    queryKey: qk.skillApp.me,
    queryFn: () => skillHttp.get("/api/v1/me"),
    staleTime: 60_000,
    retry: false,
  });
}

export function useSkills() {
  return useQuery({
    queryKey: qk.skillApp.skills,
    queryFn: () => skillHttp.get("/api/v1/skills"),
    staleTime: 15_000,
    retry: 1,
  });
}

export function useSkill(slug: string) {
  return useQuery({
    queryKey: qk.skillApp.skill(slug),
    queryFn: () => skillHttp.get(`/api/v1/skills/${slug}`),
    staleTime: 15_000,
    retry: 1,
  });
}

export function useSkillFile(version: ManagedSkillVersion | undefined, path: string | undefined) {
  const url =
    version && path
      ? version.version != null && version.status !== "pending_review"
        ? (`/api/v1/skills/${version.slug}/versions/${version.version}/files/${path}` as const)
        : (`/api/v1/skill-uploads/${version.id}/files/${path}` as const)
      : undefined;
  return useQuery({
    queryKey: qk.skillApp.file(url ?? ""),
    queryFn: () => skillHttp.text(url!),
    enabled: !!url,
    staleTime: Infinity,
  });
}

function useInvalidateSkills() {
  const qc = useQueryClient();
  return () => {
    void qc.invalidateQueries({ queryKey: qk.skillApp.skills });
    void qc.invalidateQueries({ queryKey: qk.skillApp.market });
    void qc.invalidateQueries({ queryKey: qk.catalog.skills });
  };
}

export function useUploadSkill() {
  const done = useInvalidateSkills();
  return useMutation({
    mutationFn: (input: { file: File; source: string; originUrl?: string }) => {
      const form = new FormData();
      form.append("file", input.file);
      form.append("source", input.source);
      if (input.originUrl) form.append("origin_url", input.originUrl);
      return skillHttp.post("/api/v1/skills", form);
    },
    onSuccess: done,
  });
}

export function useReviewSkill() {
  const done = useInvalidateSkills();
  return useMutation({
    mutationFn: (input: { uploadId: string; approve: boolean; note: string }) =>
      skillHttp.post(
        `/api/v1/skill-uploads/${input.uploadId}/${input.approve ? "approve" : "reject"}`,
        { note: input.note },
      ),
    onSuccess: done,
  });
}

export function useSkillMarket() {
  return useQuery({
    queryKey: qk.skillApp.market,
    queryFn: () => skillHttp.get("/api/v1/market/skills"),
    staleTime: 15_000,
    retry: 1,
  });
}

export function useInstallSkill() {
  const done = useInvalidateSkills();
  return useMutation({
    mutationFn: (slug: string) => skillHttp.post(`/api/v1/market/skills/${slug}/install`),
    onSuccess: done,
  });
}

export type SkillAction = "disable" | "enable" | "revoke" | "rescan";

export function useSkillAction() {
  const done = useInvalidateSkills();
  return useMutation({
    mutationFn: (input: { slug: string; version: number; action: SkillAction; reason?: string }) =>
      skillHttp.post(
        `/api/v1/skills/${input.slug}/versions/${input.version}/${input.action}`,
        input.reason ? { reason: input.reason } : {},
      ),
    onSuccess: done,
  });
}

export function useAudit(targetId: string | undefined) {
  return useQuery({
    queryKey: qk.skillApp.audit(targetId ?? ""),
    queryFn: () => skillHttp.get("/api/v1/audit", { target_id: targetId, limit: 30 }),
    enabled: !!targetId,
  });
}
