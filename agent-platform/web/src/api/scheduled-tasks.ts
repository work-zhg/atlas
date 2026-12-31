"use client";

import type {
  AnyRuleInput,
  ScheduledTaskCreate,
  ScheduledTaskIn,
  TaskTrialIn,
} from "@atlas/api-types/agent";
import { ApiError } from "@atlas/web-core";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { http } from "@/lib/http";

export type {
  AnyRule,
  NotificationOut,
  ScheduledTaskOut as ScheduledTask,
  TaskFireOut as TaskFire,
  TaskTemplateOut as TaskTemplate,
} from "@atlas/api-types/agent";

export type TaskState = "enabled" | "paused" | "attention";
export type FireShow = "notified" | "attention";

const KEY = ["scheduled-tasks"] as const;
const LIVE_MS = 5_000;
const IDLE_MS = 30_000;
const OPEN = new Set(["pending", "running", "waiting"]);

export function useScheduledTasks(page: number, size: number, filter: { state?: TaskState; q?: string }) {
  return useQuery({
    queryKey: [...KEY, "list", page, size, filter],
    queryFn: () => http.get("/v1/scheduled-tasks", { page, size, ...filter }),
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (q.state.data?.data.some((one) => one.last && OPEN.has(one.last.status)) ? LIVE_MS : IDLE_MS),
  });
}

export function useScheduledTask(id: string | undefined) {
  return useQuery({
    queryKey: [...KEY, "one", id ?? ""],
    queryFn: () => http.get(`/v1/scheduled-tasks/${id}`),
    enabled: Boolean(id),
    refetchInterval: (q) => (q.state.data?.last && OPEN.has(q.state.data.last.status) ? LIVE_MS : IDLE_MS),
  });
}

export function useTaskOfDraft(id: string) {
  return useQuery({
    queryKey: [...KEY, "draft", id],
    queryFn: async () => {
      try {
        return await http.get(`/v1/scheduled-tasks/${id}`);
      } catch (e) {
        if (e instanceof ApiError && e.status === 404) return null;
        throw e;
      }
    },
  });
}

export function useTaskFires(id: string, page: number, size: number, show: FireShow | undefined) {
  return useQuery({
    queryKey: [...KEY, "fires", id, page, size, show],
    queryFn: () => http.get(`/v1/scheduled-tasks/${id}/fires`, { page, size, show }),
    placeholderData: keepPreviousData,
    refetchInterval: (q) => (q.state.data?.data.some((one) => OPEN.has(one.status)) ? LIVE_MS : IDLE_MS),
  });
}

export function useTaskNotifications(id: string, page: number, size: number) {
  return useQuery({
    queryKey: [...KEY, "notifications", id, page, size],
    queryFn: () => http.get(`/v1/scheduled-tasks/${id}/notifications`, { page, size }),
    placeholderData: keepPreviousData,
  });
}

export function useTaskTemplates(enabled = true) {
  return useQuery({
    queryKey: [...KEY, "templates"],
    queryFn: () => http.get("/v1/scheduled-tasks/templates"),
    staleTime: Infinity,
    enabled,
  });
}

export function useTaskTimes(time: AnyRuleInput, timezone: string | undefined) {
  return useQuery({
    queryKey: [...KEY, "times", time, timezone],
    queryFn: () => http.post("/v1/scheduled-tasks/preview", { time, timezone }),
    placeholderData: keepPreviousData,
    retry: false,
  });
}

function useChanged() {
  const qc = useQueryClient();
  return () => void qc.invalidateQueries({ queryKey: KEY });
}

export function useSaveTask(id: string | undefined) {
  const onSuccess = useChanged();
  return useMutation({
    mutationFn: (body: ScheduledTaskCreate & ScheduledTaskIn) =>
      id ? http.put(`/v1/scheduled-tasks/${id}`, body) : http.post("/v1/scheduled-tasks", body),
    onSuccess,
  });
}

export function useTryTask() {
  return useMutation({ mutationFn: (body: TaskTrialIn) => http.post("/v1/scheduled-tasks/try", body) });
}

export function useTaskActions() {
  const onSuccess = useChanged();
  return {
    toggle: useMutation({
      mutationFn: ({ id, on }: { id: string; on: boolean }) =>
        on ? http.post(`/v1/scheduled-tasks/${id}/enable`) : http.post(`/v1/scheduled-tasks/${id}/pause`),
      onSuccess,
    }),
    run: useMutation({ mutationFn: (id: string) => http.post(`/v1/scheduled-tasks/${id}/run`), onSuccess }),
    copy: useMutation({ mutationFn: (id: string) => http.post(`/v1/scheduled-tasks/${id}/copy`), onSuccess }),
    remove: useMutation({ mutationFn: (id: string) => http.del(`/v1/scheduled-tasks/${id}`), onSuccess }),
    cancelRun: useMutation({ mutationFn: (run: string) => http.post(`/v1/runs/${run}/cancel`), onSuccess }),
  };
}
