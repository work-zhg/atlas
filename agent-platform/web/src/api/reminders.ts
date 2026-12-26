"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { http } from "@/lib/http";

const KEY = ["reminder-settings"];

export function useReminderSettings() {
  return useQuery({ queryKey: KEY, queryFn: () => http.get("/v1/reminders/settings") });
}

export function useSaveReminderSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (wanted: { waiting: boolean; ended: boolean }) => http.put("/v1/reminders/settings", wanted),
    onSuccess: (saved) => qc.setQueryData(KEY, saved),
  });
}
