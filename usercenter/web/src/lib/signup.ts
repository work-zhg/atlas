/**
 * 自助注册的接口（c4-model/opscenter/design-tenant-signup.html）：注册页在统一登录里，办注册的是运营中心。
 * 这一组不用登录：经 API 网关的 /opscenter/api/v1/signup…（网关登记成匿名接口）；本地开发由 next.config 转给运营服务。
 *
 * ★ 密码只在提交那一次的请求体里，不进 URL；回执也放请求体（不进访问日志）。
 */
import { ApiError } from "./api";

/** 运营服务的同源前缀：经 API 网关是 /opscenter */
const OPS_API_BASE = process.env.NEXT_PUBLIC_OPS_API_BASE ?? "/opscenter";

/** 注册的状态：OPENING 企业还在建（或在确认）；READY 建好了、其余系统在准备；DONE 都好了；VOID 没建成 */
export type SignupStatus = "OPENING" | "READY" | "DONE" | "VOID";

export interface SignupForm {
  company_name: string;
  code: string;
  admin_name: string;
  account: string;
  password: string;
  accept_terms: boolean;
}

export interface SignupResult {
  status: SignupStatus;
  tenant_code: string;
  tenant_name: string;
  account: string;
  /** 只在这次响应里：凭它查结果 */
  receipt: string;
}

async function call<T>(method: "GET" | "POST", path: string, body?: unknown): Promise<T> {
  const res = await fetch(`${OPS_API_BASE}/api/v1/signup${path}`, {
    method,
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: "omit",
    cache: "no-store",
  });
  if (!res.ok) {
    let p: { code?: string; message?: string; details?: Record<string, unknown>; request_id?: string } = {};
    try {
      p = await res.json();
    } catch {
      /* 非 JSON 错误体（网关 404 等） */
    }
    throw new ApiError(
      res.status,
      p.code ?? `HTTP_${res.status}`,
      p.message ?? "注册服务暂时不可用，请稍后再试",
      p.details,
      p.request_id,
    );
  }
  return (await res.json()) as T;
}

export const signupApi = {
  /** 是否开放；开着时带服务条款链接。接口不通时当作没开放 */
  status: () => call<{ enabled: boolean; terms_url: string | null }>("GET", "/status").catch(() => ({ enabled: false, terms_url: null })),
  checkCode: (code: string) => call<{ code: string; available: boolean; reason: string | null }>("GET", `/codes/${encodeURIComponent(code)}`),
  submit: (form: SignupForm) => call<SignupResult>("POST", "", form),
  result: (receipt: string) => call<{ status: SignupStatus; tenant_code: string }>("POST", "/result", { receipt }),
};
