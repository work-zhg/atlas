/**
 * 请求的唯一出口：经 API 网关的 /report/v1/…（页面在 /report-ui，前后端名字不同）；
 * 本地开发也走 /report，next.config 转给报表服务。
 *
 * 1. 登录统一在用户中心：HttpOnly Cookie 里的访问 JWT，网关验签后写身份头。令牌过期（401）先单飞刷新、
 *    重放一次；写请求带双提交的 CSRF 头 X-UC-CSRF（值取自 uc_csrf Cookie，网关校验）。
 * 2. 错误统一成 ApiError（报表服务的错误是 {code, message, details}）。
 */

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;
  /** 这次请求的编号：服务端出错时显示给用户报修（@atlas/ui 的 errorText） */
  readonly requestId: string;

  constructor(status: number, code: string, message: string, details: Record<string, unknown> = {}, requestId = "") {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
    this.requestId = requestId;
  }
}

/** 接口前缀：经 API 网关是 /report（网关去掉它再转给报表服务） */
export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "/report";
/** 用户中心接口（刷新、登出）与统一登录页，都经 API 网关 */
const UC_API_BASE = process.env.NEXT_PUBLIC_UC_API_BASE ?? "/uc";
const LOGIN_PATH = process.env.NEXT_PUBLIC_LOGIN_PATH ?? "/uc-ui/login";

function csrf(): string | undefined {
  if (typeof document === "undefined") return undefined;
  const hit = document.cookie.split("; ").find((c) => c.startsWith("uc_csrf="));
  return hit ? decodeURIComponent(hit.slice("uc_csrf=".length)) : undefined;
}

function writeHeaders(): Record<string, string> {
  const token = csrf();
  return token ? { "X-UC-CSRF": token } : {};
}

let refreshing: Promise<boolean> | null = null;

/** 用刷新令牌换一个新的访问令牌。单飞：同一时刻多个请求撞上 401 只刷新一次。 */
function refreshSession(): Promise<boolean> {
  if (!refreshing) {
    refreshing = fetch(`${UC_API_BASE}/api/v1/auth/refresh`, {
      method: "POST",
      headers: writeHeaders(),
      credentials: "same-origin",
    })
      .then((r) => r.ok)
      .catch(() => false)
      .finally(() => {
        setTimeout(() => {
          refreshing = null;
        }, 1000);
      });
  }
  return refreshing;
}

/** 统一登录页：登录后回到当前页面 */
export function loginUrl(): string {
  const here = typeof window === "undefined" ? "/" : window.location.pathname + window.location.search;
  return `${LOGIN_PATH}?next=${encodeURIComponent(here)}`;
}

/** 退出登录：作废这次登录（用户中心删刷新令牌、清 Cookie），去统一登录页 */
export async function logout(): Promise<void> {
  await fetch(`${UC_API_BASE}/api/v1/auth/logout`, {
    method: "POST",
    headers: writeHeaders(),
    credentials: "same-origin",
  }).catch(() => undefined);
  window.location.assign(LOGIN_PATH);
}

type Query = Record<string, string | number | boolean | undefined | null>;

function apiUrl(path: string, query?: Query): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  const s = qs.toString();
  return `${API_BASE}/v1${path}${s ? `?${s}` : ""}`;
}

async function toError(res: Response): Promise<ApiError> {
  let p: Record<string, unknown> = {};
  try {
    p = await res.json();
  } catch {
    /* 不是 JSON */
  }
  const message = (typeof p.message === "string" && p.message) || `请求失败（${res.status}）`;
  const code = (typeof p.code === "string" && p.code) || `HTTP_${res.status}`;
  return new ApiError(
    res.status,
    code,
    message,
    (p.details as Record<string, unknown>) ?? {},
    typeof p.request_id === "string" ? p.request_id : "",
  );
}

async function request<T>(method: string, path: string, body?: unknown, query?: Query): Promise<T> {
  const headers: Record<string, string> = method === "GET" ? {} : writeHeaders();
  let payload: BodyInit | undefined;
  if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  const send = () =>
    fetch(apiUrl(path, query), { method, headers, body: payload, credentials: "same-origin", cache: "no-store" });
  let res = await send();
  // 访问令牌过期：刷新后重放一次；刷新也不行，401 交给布局跳统一登录页
  if (res.status === 401 && (await refreshSession())) res = await send();
  if (!res.ok) throw await toError(res);
  if (res.status === 204) return undefined as T;
  const text = await res.text();
  return (text ? JSON.parse(text) : undefined) as T;
}

/** 导出这类要拿文件的 POST：返回 Blob 和文件名 */
async function download(path: string, body: unknown): Promise<{ blob: Blob; name: string }> {
  const headers: Record<string, string> = { ...writeHeaders(), "Content-Type": "application/json" };
  const send = () =>
    fetch(apiUrl(path), { method: "POST", headers, body: JSON.stringify(body), credentials: "same-origin" });
  let res = await send();
  if (res.status === 401 && (await refreshSession())) res = await send();
  if (!res.ok) throw await toError(res);
  const cd = res.headers.get("Content-Disposition") ?? "";
  const m = /filename\*=UTF-8''([^;]+)/.exec(cd);
  return { blob: await res.blob(), name: m ? decodeURIComponent(m[1]!) : "导出.xlsx" };
}

export const api = {
  download,
  get: <T>(path: string, query?: Query) => request<T>("GET", path, undefined, query),
  post: <T>(path: string, body?: unknown) => request<T>("POST", path, body ?? {}),
  put: <T>(path: string, body?: unknown) => request<T>("PUT", path, body ?? {}),
  patch: <T>(path: string, body?: unknown) => request<T>("PATCH", path, body ?? {}),
  delete: <T>(path: string, query?: Query) => request<T>("DELETE", path, undefined, query),
};
