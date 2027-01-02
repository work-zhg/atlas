"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { FixIn } from "@atlas/api-types/skill";
import { ApiError, saveFile } from "@atlas/web-core";

import { skillHttp } from "@/lib/http";
import { qk } from "./keys";
import type { Draft } from "./skill-types";

const POLL_MS = 1_500;

export function useSkMe() {
  return useQuery({
    queryKey: qk.skillApp.me,
    queryFn: () => skillHttp.get("/api/v1/me"),
    staleTime: 60_000,
    retry: false,
  });
}

export function useCheckItems() {
  return useQuery({
    queryKey: qk.skillApp.checkItems,
    queryFn: () => skillHttp.get("/api/v1/check-items"),
    staleTime: Infinity,
  });
}

export function useSkills(enabled = true) {
  return useQuery({
    queryKey: qk.skillApp.skills,
    queryFn: () => skillHttp.get("/api/v1/skills"),
    staleTime: 15_000,
    retry: 1,
    enabled,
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

export function useDraft(slug: string, enabled: boolean) {
  return useQuery({
    queryKey: qk.skillApp.draft(slug),
    queryFn: () => skillHttp.get(`/api/v1/skills/${slug}/draft`),
    enabled,
    staleTime: 0,
    refetchInterval: (q) => (q.state.data?.stage === "checking" ? POLL_MS : false),
  });
}

export type FileOf = { slug: string; path: string; version: number } | { slug: string; path: string; draft: string };

export function useSkillFile(file: FileOf) {
  return useQuery({
    queryKey: qk.skillApp.file(file),
    queryFn: () =>
      "version" in file
        ? skillHttp.text(`/api/v1/skills/${file.slug}/versions/${file.version}/files/${file.path}`)
        : skillHttp.text(`/api/v1/skills/${file.slug}/draft/files/${file.path}`),
    staleTime: Infinity,
  });
}

function useSkillsChanged() {
  const qc = useQueryClient();
  return async () => {
    await qc.cancelQueries({ queryKey: qk.skillApp.skills });
    await Promise.all([
      qc.invalidateQueries({ queryKey: qk.skillApp.skills }),
      qc.invalidateQueries({ queryKey: qk.skillApp.market }),
      qc.invalidateQueries({ queryKey: qk.catalog.skills }),
    ]);
  };
}

function useDraftSaved() {
  const qc = useQueryClient();
  const changed = useSkillsChanged();
  return (draft: Draft) => {
    qc.setQueryData(qk.skillApp.draft(draft.slug), draft);
    void qc.invalidateQueries({ queryKey: ["descriptions"] });
    void changed();
  };
}

export function useUploadSkill() {
  const onSuccess = useDraftSaved();
  return useMutation({
    mutationFn: ({ file, slug }: { file: File; slug?: string }) => {
      const form = new FormData();
      form.append("file", file);
      if (slug) form.append("slug", slug);
      return skillHttp.post("/api/v1/skills", form);
    },
    onSuccess,
  });
}

export function useDescribeSkill(slug: string) {
  const onSuccess = useDraftSaved();
  return useMutation({
    mutationFn: (text: string) => skillHttp.put(`/api/v1/skills/${slug}/description`, { text }),
    onSuccess,
  });
}

export function useDraftActions(slug: string) {
  const qc = useQueryClient();
  const onSuccess = useDraftSaved();
  const changed = useSkillsChanged();
  const gone = () => {
    qc.removeQueries({ queryKey: qk.skillApp.draft(slug) });
    void qc.invalidateQueries({ queryKey: ["descriptions"] });
    void changed();
  };
  const onError = (e: Error) => {
    if (e instanceof ApiError && e.status === 409) void qc.invalidateQueries({ queryKey: qk.skillApp.draft(slug) });
  };
  return {
    edit: useMutation({
      mutationFn: ({ path, text }: { path: string; text: string }) =>
        skillHttp.put(`/api/v1/skills/${slug}/draft/files/${path}`, { text }),
      onSuccess,
      onError,
    }),
    fix: useMutation({
      mutationFn: (fixes: FixIn[]) => skillHttp.post(`/api/v1/skills/${slug}/draft/fixes`, { fixes }),
      onSuccess,
      onError,
    }),
    recheck: useMutation({ mutationFn: () => skillHttp.post(`/api/v1/skills/${slug}/draft/recheck`), onSuccess, onError }),
    submit: useMutation({
      mutationFn: (reason: string) => skillHttp.post(`/api/v1/skills/${slug}/draft/submit`, { reason }),
      onSuccess,
      onError,
    }),
    withdraw: useMutation({ mutationFn: () => skillHttp.post(`/api/v1/skills/${slug}/draft/withdraw`), onSuccess, onError }),
    discard: useMutation({
      mutationFn: () => skillHttp.del(`/api/v1/skills/${slug}/draft`),
      onSuccess: () => {
        qc.removeQueries({ queryKey: qk.skillApp.draft(slug) });
        qc.removeQueries({ queryKey: ["descriptions", "skill", slug] });
        void changed();
      },
    }),
    publish: useMutation({ mutationFn: () => skillHttp.post(`/api/v1/skills/${slug}/draft/publish`), onSuccess: gone, onError }),
    approve: useMutation({ mutationFn: () => skillHttp.post(`/api/v1/skills/${slug}/draft/approve`), onSuccess: gone, onError }),
    reject: useMutation({
      mutationFn: (reason: string) => skillHttp.post(`/api/v1/skills/${slug}/draft/reject`, { reason }),
      onSuccess: gone,
      onError,
    }),
  };
}

export function useSampleSkill() {
  return useMutation({
    mutationFn: () => skillHttp.file("/api/v1/sample"),
    onSuccess: ({ blob, name }) => saveFile(blob, name),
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
  const done = useSkillsChanged();
  return useMutation({
    mutationFn: (slug: string) => skillHttp.post(`/api/v1/market/skills/${slug}/install`),
    onSuccess: done,
  });
}

export type SkillAction = "disable" | "enable" | "revoke";

export function useSkillAction() {
  const done = useSkillsChanged();
  return useMutation({
    mutationFn: (input: { slug: string; version: number; action: SkillAction; reason?: string }) =>
      skillHttp.post(
        `/api/v1/skills/${input.slug}/versions/${input.version}/${input.action}`,
        input.reason ? { reason: input.reason } : {},
      ),
    onSuccess: done,
  });
}
