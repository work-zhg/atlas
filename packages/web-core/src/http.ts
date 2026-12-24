/**
 * 请求核心：拼地址、带请求头、令牌过期时刷新重放、把错误响应转成 ApiError。
 *
 * 接口在哪、带什么头由调用方给（ClientConfig）：网页用 webClient（session.ts，身份在 Cookie 里），
 * 手机 App 自己带 Bearer。
 */
import { toApiError } from "./errors";

/** 一组接口：根地址（可带同源路径前缀，如 /atlas）+ 每次请求附带的头。 */
export interface ClientConfig {
  apiBase: string;
  headers?: () => Record<string, string>;
  /** 接口回 401 时先调它换一个新的访问令牌，返回 true 就重放原请求一次。不给 = 401 直接抛给调用方。 */
  refresh?: () => Promise<boolean>;
  /** 浏览器要不要把响应写进缓存 */
  cache?: RequestCache;
  /** 带不带 Cookie，默认同源才带；匿名接口写 omit */
  credentials?: RequestCredentials;
}

/** 数组 = 同名参数写多次；空的（undefined、null、空串）不写 */
export type Query = Record<string, string | number | boolean | readonly string[] | undefined | null>;

/**
 * 拼接口地址。apiBase 是同源路径就返回同源路径，是完整地址就返回完整地址。
 *
 * ★ 不能写 new URL(path, base)：path 以 / 开头时会丢掉 base 的路径部分，而经网关时 base 是子路径（如 /atlas）。
 */
export function apiUrl(path: string, query: Query | undefined, apiBase: string): string {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) {
    if (Array.isArray(v)) v.forEach((x) => params.append(k, String(x)));
    else if (v !== undefined && v !== null && v !== "") params.set(k, String(v));
  }
  const search = params.toString();
  const slash = path === "" || path.startsWith("/") ? "" : "/";
  return `${apiBase.replace(/\/+$/, "")}${slash}${path}${search ? `?${search}` : ""}`;
}

export interface RequestOptions {
  method?: string;
  query?: Query;
  /** 按 JSON 发；FormData 按表单发 */
  body?: unknown;
  /** 文件内容，原样发（和 body 二选一） */
  file?: Blob;
  headers?: Record<string, string>;
  signal?: AbortSignal;
}

function encode({ body, file }: RequestOptions): { payload?: BodyInit; type?: string } {
  if (file) return { payload: file, type: "application/octet-stream" };
  if (body === undefined) return {};
  // ★ FormData 不能手设 Content-Type：边界串要由浏览器生成
  if (body instanceof FormData) return { payload: body };
  return { payload: JSON.stringify(body), type: "application/json" };
}

/** 发一个请求，成功的响应原样返回（文件、流自己读）；失败抛 ApiError。 */
export async function send(client: ClientConfig, path: string, opts: RequestOptions = {}): Promise<Response> {
  const { payload, type } = encode(opts);
  // ★ 每次现取请求头：刷新之后重放时，手机的 Bearer 要换成新令牌
  const once = () =>
    fetch(apiUrl(path, opts.query, client.apiBase), {
      method: opts.method ?? "GET",
      headers: { ...(type ? { "Content-Type": type } : {}), ...client.headers?.(), ...opts.headers },
      body: payload,
      signal: opts.signal,
      credentials: client.credentials ?? "same-origin",
      ...(client.cache ? { cache: client.cache } : {}),
    });
  let res = await once();
  // 访问令牌过期（15 分钟）：刷新后重放一次，用户感觉不到；刷新也不行就把 401 交给调用方（跳登录页）
  if (res.status === 401 && client.refresh && (await client.refresh())) res = await once();
  if (!res.ok) throw await toApiError(res);
  return res;
}

export type WriteOptions = Pick<RequestOptions, "query" | "headers" | "signal">;

export interface SavedFile {
  blob: Blob;
  /** 服务端给的文件名；没给为空 */
  name: string;
}

export interface Http {
  get: <T>(path: string, query?: Query, signal?: AbortSignal) => Promise<T>;
  post: <T>(path: string, body?: unknown, opts?: WriteOptions) => Promise<T>;
  put: <T>(path: string, body?: unknown, opts?: WriteOptions) => Promise<T>;
  patch: <T>(path: string, body?: unknown, opts?: WriteOptions) => Promise<T>;
  del: <T>(path: string, query?: Query) => Promise<T>;
  /** 把一个文件原样传上去 */
  putFile: <T>(path: string, file: Blob, query?: Query) => Promise<T>;
  /** 文本原文 */
  text: (path: string, query?: Query) => Promise<string>;
  /** 要存成文件的响应（配合 saveFile） */
  file: (path: string, opts?: RequestOptions) => Promise<SavedFile>;
}

export function makeHttp(client: ClientConfig): Http {
  const json = async <T>(path: string, opts: RequestOptions): Promise<T> => {
    const text = await (await send(client, path, opts)).text();
    return (text ? JSON.parse(text) : undefined) as T; // 204、空响应：没有内容
  };
  // 不带内容的写请求发 {}：请求体全是可选项的接口也能直接调
  const write =
    (method: string) =>
    <T>(path: string, body: unknown = {}, opts: WriteOptions = {}) =>
      json<T>(path, { ...opts, method, body });
  return {
    get: <T>(path: string, query?: Query, signal?: AbortSignal) => json<T>(path, { query, signal }),
    post: write("POST"),
    put: write("PUT"),
    patch: write("PATCH"),
    del: <T>(path: string, query?: Query) => json<T>(path, { method: "DELETE", query }),
    putFile: <T>(path: string, file: Blob, query?: Query) => json<T>(path, { method: "PUT", file, query }),
    text: async (path, query) => (await send(client, path, { query })).text(),
    file: async (path, opts) => {
      const res = await send(client, path, opts);
      return { blob: await res.blob(), name: fileName(res.headers.get("Content-Disposition")) };
    },
  };
}

function fileName(disposition: string | null): string {
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition ?? "")?.[1];
  return encoded ? decodeURIComponent(encoded) : "";
}

const RETRIES = 2;

/**
 * react-query 的重试规则：4xx 是业务结论（没权限、不存在），重试只会让人多等；
 * 5xx、网络断了才重试。
 */
export function retryServerError(failures: number, error: unknown): boolean {
  const status = (error as { status?: number } | null)?.status ?? 0;
  return !(status >= 400 && status < 500) && failures < RETRIES;
}
