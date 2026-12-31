"use client";

import type { NotificationSettingsIn, NotificationSettingsOut } from "@atlas/api-types/agent";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { http, messageHttp } from "@/lib/http";

export type { AccountOut as ChannelAccount } from "@atlas/api-types/message";
export type { NotificationOut as Notification } from "@atlas/api-types/agent";

export type NotificationKind = "result" | "waiting" | "failed" | "paused";

const KEY = ["notifications"] as const;
const SETTINGS = ["notification-settings"] as const;
const LOOK_MS = 30_000;

export function useUnread(enabled = true) {
  return useQuery({
    queryKey: [...KEY, "unread"],
    queryFn: () => http.get("/v1/notifications/unread"),
    refetchInterval: LOOK_MS,
    enabled,
  });
}

export function useNotifications(page: number, size: number, filter: { kind?: NotificationKind; unread?: boolean }, enabled = true) {
  return useQuery({
    queryKey: [...KEY, "list", page, size, filter],
    queryFn: () => http.get("/v1/notifications", { page, size, ...filter }),
    placeholderData: keepPreviousData,
    refetchInterval: LOOK_MS,
    enabled,
  });
}

export function useMarkRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (ids?: string[]) => http.post("/v1/notifications/read", { ids }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: KEY }),
  });
}

export function useNotificationSettings() {
  return useQuery({ queryKey: SETTINGS, queryFn: () => http.get("/v1/notifications/settings") });
}

export function useSaveNotificationSettings() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (wanted: NotificationSettingsIn) => http.put("/v1/notifications/settings", wanted),
    onSuccess: (saved) => qc.setQueryData(SETTINGS, saved),
  });
}

function defaultsOf(settings: NotificationSettingsOut | undefined, linked: string[]): string[] {
  return settings?.default_channels?.filter((code) => linked.includes(code)) ?? linked;
}

export function useChannels() {
  const settings = useNotificationSettings();
  const accounts = useQuery({
    queryKey: ["message", "accounts"],
    queryFn: () => messageHttp.get("/v1/me/accounts"),
    enabled: settings.data?.enabled === true,
  });
  const all = accounts.data ?? [];
  const linked = all.filter((a) => a.linked).map((a) => a.channel);
  return {
    all,
    defaults: defaultsOf(settings.data, linked),
    ready: settings.isFetched && (!settings.data?.enabled || accounts.isFetched),
    failed: settings.isLoadingError ? settings : accounts.isLoadingError ? accounts : null,
    nameOf: (code: string) => all.find((a) => a.channel === code)?.channel_name ?? code,
  };
}
