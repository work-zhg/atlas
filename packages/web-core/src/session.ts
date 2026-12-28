import type { ClientConfig } from "./http";

export const UC_API_BASE = (process.env.NEXT_PUBLIC_UC_API_BASE ?? "/uc").replace(/\/+$/, "");
const LOGIN_PATH = process.env.NEXT_PUBLIC_LOGIN_PATH ?? "/uc-ui/login";

function readCookie(name: string): string | undefined {
  if (typeof document === "undefined") return undefined;
  const hit = document.cookie.split("; ").find((c) => c.startsWith(`${name}=`));
  return hit ? decodeURIComponent(hit.slice(name.length + 1)) : undefined;
}

export function csrfHeaders(): Record<string, string> {
  const csrf = readCookie("uc_csrf");
  return csrf ? { "X-UC-CSRF": csrf } : {};
}

const post = (path: string) =>
  fetch(`${UC_API_BASE}/api/v1/auth/${path}`, { method: "POST", credentials: "same-origin", headers: csrfHeaders() });

let inflight: Promise<boolean> | null = null;

const KEEP_MS = 1000;

export function refreshSession(): Promise<boolean> {
  inflight ??= post("refresh")
    .then((res) => res.ok)
    .catch(() => false)
    .finally(() => {
      setTimeout(() => {
        inflight = null;
      }, KEEP_MS);
    });
  return inflight;
}

export function loginUrl(next?: string): string {
  const here = next ?? (typeof window === "undefined" ? "/" : window.location.pathname + window.location.search);
  return `${LOGIN_PATH}?next=${encodeURIComponent(here)}`;
}

const LEAVING_MS = 10_000;

let leavingSince = -Infinity;

export function goLogin(): void {
  const now = Date.now();
  if (now - leavingSince < LEAVING_MS) return;
  leavingSince = now;
  window.location.assign(loginUrl());
}

export async function logout(): Promise<void> {
  await post("logout").catch(() => undefined);
  window.location.assign(LOGIN_PATH);
}

export function webClient(apiBase: string, more: Pick<ClientConfig, "onSignedOut"> = {}): ClientConfig {
  return { apiBase, headers: csrfHeaders, refresh: refreshSession, cache: "no-store", ...more };
}
