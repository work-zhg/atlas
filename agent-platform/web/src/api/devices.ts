"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import type { ProjectList } from "@atlas/api-types/agent";
import { t } from "@/i18n";
import { http } from "@/lib/http";

export type {
  ChangeList as DeviceChanges,
  DeviceChoiceOut as DeviceChoice,
  DeviceOut as Device,
  DirPage as DeviceDirPage,
  PairingCodeOut as PairingCode,
  ThreadDeviceOut as ThreadDevice,
} from "@atlas/api-types/agent";

export type ProjectRoots = ProjectList;
const KEY = ["devices"] as const;

export function useDevices(opts: { pairing?: boolean } = {}) {
  return useQuery({
    queryKey: [...KEY, "list"],
    queryFn: () => http.get("/v1/devices"),
    refetchInterval: opts.pairing ? 3_000 : 15_000,
  });
}

export function useStartPairing() {
  return useMutation({ mutationFn: () => http.post("/v1/devices/pairing") });
}

export function useDeviceActions() {
  const qc = useQueryClient();
  const done = () => void qc.invalidateQueries({ queryKey: KEY });
  return {
    rename: useMutation({
      mutationFn: ({ id, name }: { id: string; name: string }) =>
        http.patch(`/v1/devices/${id}`, { name }),
      onSuccess: done,
    }),
    setDefault: useMutation({
      mutationFn: (id: string) => http.post(`/v1/devices/${id}/default`),
      onSuccess: done,
    }),
    revoke: useMutation({
      mutationFn: (id: string) => http.del(`/v1/devices/${id}`),
      onSuccess: done,
    }),
  };
}

export function useDeviceChoices(cliType: string | undefined) {
  return useQuery({
    queryKey: [...KEY, "choices", cliType ?? ""],
    queryFn: () => http.get("/v1/devices/choices", { cli_type: cliType }),
    enabled: Boolean(cliType),
    refetchInterval: 15_000,
  });
}

export function useDeviceProjects(deviceId: string | undefined, enabled: boolean) {
  return useQuery({
    queryKey: [...KEY, "projects", deviceId ?? ""],
    queryFn: () => http.get(`/v1/devices/${deviceId}/projects`),
    enabled: Boolean(deviceId) && enabled,
    retry: false,
  });
}

export function useDeviceChanges(threadId: string, enabled: boolean, running: boolean) {
  return useQuery({
    queryKey: ["threads", "device-changes", threadId],
    queryFn: () => http.get(`/v1/threads/${threadId}/device-files/changes`),
    enabled,
    retry: false,
    refetchInterval: running ? 10_000 : false,
  });
}

export function useDeviceDir(threadId: string, path: string, enabled: boolean) {
  return useQuery({
    queryKey: ["threads", "device-dir", threadId, path],
    queryFn: () => http.get(`/v1/threads/${threadId}/device-files/list`, { path }),
    enabled,
    retry: false,
  });
}

export function deviceStatusText(status: string | undefined): string {
  switch (status) {
    case "online":
      return t("device.online");
    case "offline":
      return t("device.offline");
    case "revoked":
      return t("device.revoked");
    default:
      return t("device.unknown");
  }
}
