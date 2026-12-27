"use client";

import { useQuery } from "@tanstack/react-query";

import { api, BASE_PATH } from "./api";

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api.get("/auth/me"), staleTime: 60_000 });
}

export function useCan(): (op: string) => boolean {
  const { data } = useMe();
  const set = new Set(data?.permissions ?? []);
  return (op: string) => set.has(op);
}

export function nextTarget(): string | undefined {
  if (typeof window === "undefined") return undefined;
  const raw = new URLSearchParams(window.location.search).get("next");
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.startsWith("/\\")) return undefined;
  return raw;
}

export function withNext(path: string): string {
  const next = nextTarget();
  return next ? `${path}?next=${encodeURIComponent(next)}` : path;
}

export function withHere(path: string): string {
  const { pathname, search } = window.location;
  const here = pathname.replace(/\/+$/, "") === BASE_PATH ? undefined : pathname + search;
  return here ? `${path}?next=${encodeURIComponent(here)}` : path;
}

export function goNext(): boolean {
  const next = nextTarget();
  if (!next) return false;
  window.location.assign(next);
  return true;
}

const TENANT_KEY = "uc_tenant";
const TENANT_NAME_KEY = "uc_tenant_name";

export interface RememberedTenant {
  code: string;
  name: string | null;
}

export function rememberedTenant(): RememberedTenant | null {
  if (typeof window === "undefined") return null;
  const code = localStorage.getItem(TENANT_KEY);
  return code ? { code, name: localStorage.getItem(TENANT_NAME_KEY) } : null;
}

export function rememberTenant(code: string, name: string): void {
  localStorage.setItem(TENANT_KEY, code);
  localStorage.setItem(TENANT_NAME_KEY, name);
}
