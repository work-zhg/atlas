import * as SecureStore from "expo-secure-store";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";

import { locale, toApiError, type ClientConfig } from "@atlas/web-core";

import { rememberLanguage, switchLanguage, type LocaleOption } from "@/lib/language";

const KEY_SERVER = "atlas.server";
const KEY_LEGACY_CSRF = "atlas.csrf";
const KEY_REFRESH = "atlas.refresh";
const KEY_ACCOUNT = "atlas.account";
const KEY_TENANT = "atlas.tenant";

export const DEFAULT_SERVER = (process.env.EXPO_PUBLIC_DEFAULT_SERVER ?? "").replace(/\/+$/, "");

interface Tokens {
  access_token: string;
  refresh_token: string;
  must_change_password?: boolean;
  locale?: string;
}

export interface Session {
  loading: boolean;
  server: string;
  account: string;
  tenant: string;
  signedIn: boolean;
  client: ClientConfig;
  login: (server: string, account: string, password: string, tenant?: string) => Promise<{ mustChangePassword: boolean }>;
  logout: () => Promise<void>;
  expire: () => void;
}

const Ctx = createContext<Session | null>(null);

export function useSession(): Session {
  const s = useContext(Ctx);
  if (!s) throw new Error("缺少 <SessionProvider>");
  return s;
}

export function normalizeServer(raw: string): string {
  const s = raw.trim().replace(/\/+$/, "");
  return /^https?:\/\//i.test(s) ? s : `https://${s}`;
}

export interface TenantRequired {
  required: boolean;
  tenant: { name: string } | null;
}

export async function fetchTenantRequired(rawServer: string): Promise<TenantRequired | null> {
  try {
    const res = await fetch(`${normalizeServer(rawServer)}/uc/api/v1/auth/tenant-required`);
    return res.ok ? ((await res.json()) as TenantRequired) : null;
  } catch {
    return null;
  }
}

export async function fetchSignupOpen(rawServer: string): Promise<boolean> {
  try {
    const res = await fetch(`${normalizeServer(rawServer)}/opscenter/api/v1/signup/status`);
    return res.ok && ((await res.json()) as { enabled?: boolean }).enabled === true;
  } catch {
    return false;
  }
}

export async function fetchLocales(rawServer: string): Promise<LocaleOption[]> {
  try {
    const res = await fetch(`${normalizeServer(rawServer)}/uc/api/v1/auth/locales`);
    return res.ok ? ((await res.json()) as { locales: LocaleOption[] }).locales : [];
  } catch {
    return [];
  }
}

export function signupPage(rawServer: string): string {
  return `${normalizeServer(rawServer)}/uc-ui/signup`;
}

export function SessionProvider({ children }: { children: ReactNode }) {
  const [loading, setLoading] = useState(true);
  const [server, setServer] = useState(DEFAULT_SERVER);
  const [account, setAccount] = useState("");
  const [tenant, setTenant] = useState("");
  const [refreshToken, setRefreshToken] = useState<string | null>(null);
  const access = useRef<string | null>(null);
  const refreshing = useRef<Promise<boolean> | null>(null);

  useEffect(() => {
    void (async () => {
      const [s, r, a, t] = await Promise.all([
        SecureStore.getItemAsync(KEY_SERVER),
        SecureStore.getItemAsync(KEY_REFRESH),
        SecureStore.getItemAsync(KEY_ACCOUNT),
        SecureStore.getItemAsync(KEY_TENANT),
      ]);
      void SecureStore.deleteItemAsync(KEY_LEGACY_CSRF);
      if (s) setServer(s.replace(/^http:/, "https:"));
      if (a) setAccount(a);
      if (t) setTenant(t);
      setRefreshToken(r);
      setLoading(false);
    })();
  }, []);

  const keep = useCallback(async (tokens: Tokens) => {
    access.current = tokens.access_token;
    await SecureStore.setItemAsync(KEY_REFRESH, tokens.refresh_token);
    setRefreshToken(tokens.refresh_token);
  }, []);

  const login = useCallback(
    async (rawServer: string, acct: string, password: string, rawTenant?: string) => {
      const base = normalizeServer(rawServer);
      const code = rawTenant?.trim().toLowerCase() || undefined;
      const res = await fetch(`${base}/uc/api/v1/auth/token`, {
        method: "POST",
        headers: { "Content-Type": "application/json", "Accept-Language": locale() },
        body: JSON.stringify({
          account: acct.trim(),
          password,
          tenant: code,
          timezone: Intl.DateTimeFormat().resolvedOptions().timeZone,
        }),
      });
      if (!res.ok) throw await toApiError(res);
      const tokens = (await res.json()) as Tokens;
      await Promise.all([
        SecureStore.setItemAsync(KEY_SERVER, base),
        SecureStore.setItemAsync(KEY_ACCOUNT, acct.trim()),
        code ? SecureStore.setItemAsync(KEY_TENANT, code) : SecureStore.deleteItemAsync(KEY_TENANT),
      ]);
      setServer(base);
      setAccount(acct.trim());
      setTenant(code ?? "");
      await keep(tokens);
      if (tokens.locale) await switchLanguage(tokens.locale);
      return { mustChangePassword: Boolean(tokens.must_change_password) };
    },
    [keep],
  );

  const expire = useCallback(() => {
    access.current = null;
    setRefreshToken(null);
    void SecureStore.deleteItemAsync(KEY_REFRESH);
  }, []);

  const refresh = useCallback((): Promise<boolean> => {
    if (!refreshing.current) {
      refreshing.current = (async () => {
        const rt = await SecureStore.getItemAsync(KEY_REFRESH);
        if (!rt) return false;
        try {
          const res = await fetch(`${server}/uc/api/v1/auth/token/refresh`, {
            method: "POST",
            headers: { "Content-Type": "application/json", "Accept-Language": locale() },
            body: JSON.stringify({ refresh_token: rt }),
          });
          if (res.status === 401) {
            expire();
            return false;
          }
          if (!res.ok) return false;
          const tokens = (await res.json()) as Tokens;
          await keep(tokens);
          if (tokens.locale) await rememberLanguage(tokens.locale);
          return true;
        } catch {
          return false;
        }
      })().finally(() => {
        refreshing.current = null;
      });
    }
    return refreshing.current;
  }, [server, keep, expire]);

  const logout = useCallback(async () => {
    try {
      if (refreshToken) {
        await fetch(`${server}/uc/api/v1/auth/token/revoke`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ refresh_token: refreshToken }),
        });
      }
    } catch {
    }
    expire();
  }, [server, refreshToken, expire]);

  const client = useMemo<ClientConfig>(
    () => ({
      apiBase: `${server}/atlas`,
      headers: (): Record<string, string> => ({
        "Accept-Language": locale(),
        ...(access.current ? { Authorization: `Bearer ${access.current}` } : {}),
      }),
      refresh,
    }),
    [server, refresh],
  );

  const value = useMemo<Session>(
    () => ({ loading, server, account, tenant, signedIn: Boolean(refreshToken), client, login, logout, expire }),
    [loading, server, account, tenant, refreshToken, client, login, logout, expire],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
