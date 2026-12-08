"use client";

import { useQuery } from "@tanstack/react-query";

import { api } from "./api";
import type { Me } from "./types";

export function useMe() {
  return useQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/auth/me"), staleTime: 60_000 });
}

/** 前端按操作码控制按钮：只负责「看不到」，后端接口会再鉴权一次。 */
export function useCan(): (op: string) => boolean {
  const { data } = useMe();
  const set = new Set(data?.permissions ?? []);
  return (op: string) => set.has(op);
}

/**
 * 统一登录：Atlas、TeamFlow、运营中心未登录时跳到 /uc-ui/login?next=<原页面>。登录（或改完密码）后回到 next。
 * ★ 只接受同源的绝对路径（防开放重定向）：以 / 开头、不是 //、也不是协议相对或反斜杠形式。
 */
export function nextTarget(): string | undefined {
  if (typeof window === "undefined") return undefined;
  const raw = new URLSearchParams(window.location.search).get("next");
  if (!raw || !raw.startsWith("/") || raw.startsWith("//") || raw.startsWith("/\\")) return undefined;
  return raw;
}

/** 带上 next 的站内路径（登录 → 改密时不丢回跳地址）。 */
export function withNext(path: string): string {
  const next = nextTarget();
  return next ? `${path}?next=${encodeURIComponent(next)}` : path;
}

/** 回到 next（跨应用：整页跳转，不走 Next 路由）；没有 next 返回 false。 */
export function goNext(): boolean {
  const next = nextTarget();
  if (!next) return false;
  window.location.assign(next);
  return true;
}

/** 登录页记住的企业（多租户时只有第一次要输企业代码）。登录成功、自助注册成功都写它。 */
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
