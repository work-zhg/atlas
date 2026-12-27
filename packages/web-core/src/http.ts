import { ApiError, OFFLINE_TEXT, toApiError } from "./errors";

export interface ClientConfig {
  apiBase: string;
  headers?: () => Record<string, string>;
  refresh?: () => Promise<boolean>;
  onSignedOut?: () => void;
  cache?: RequestCache;
  credentials?: RequestCredentials;
}

export type Query = Record<string, string | number | boolean | readonly string[] | undefined | null>;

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
  body?: unknown;
  file?: Blob;
  headers?: Record<string, string>;
  signal?: AbortSignal;
}

function encode({ body, file }: RequestOptions): { payload?: BodyInit; type?: string } {
  if (file) return { payload: file, type: "application/octet-stream" };
  if (body === undefined) return {};
  if (body instanceof FormData) return { payload: body };
  return { payload: JSON.stringify(body), type: "application/json" };
}

export async function send(client: ClientConfig, path: string, opts: RequestOptions = {}): Promise<Response> {
  const { payload, type } = encode(opts);
  const once = () =>
    fetch(apiUrl(path, opts.query, client.apiBase), {
      method: opts.method ?? "GET",
      headers: { ...(type ? { "Content-Type": type } : {}), ...client.headers?.(), ...opts.headers },
      body: payload,
      signal: opts.signal,
      credentials: client.credentials ?? "same-origin",
      ...(client.cache ? { cache: client.cache } : {}),
    }).catch((e: unknown) => {
      throw e instanceof TypeError ? new ApiError(0, "UNREACHABLE", OFFLINE_TEXT) : e;
    });
  let res = await once();
  if (res.status === 401 && client.refresh && (await client.refresh())) res = await once();
  if (res.status === 401) client.onSignedOut?.();
  if (!res.ok) throw await toApiError(res);
  return res;
}

export type WriteOptions = Pick<RequestOptions, "query" | "headers" | "signal">;

export interface SavedFile {
  blob: Blob;
  name: string;
}

export interface Http {
  get: <T>(path: string, query?: Query, signal?: AbortSignal) => Promise<T>;
  post: <T>(path: string, body?: unknown, opts?: WriteOptions) => Promise<T>;
  put: <T>(path: string, body?: unknown, opts?: WriteOptions) => Promise<T>;
  patch: <T>(path: string, body?: unknown, opts?: WriteOptions) => Promise<T>;
  del: <T>(path: string, query?: Query) => Promise<T>;
  putFile: <T>(path: string, file: Blob, query?: Query) => Promise<T>;
  text: (path: string, query?: Query) => Promise<string>;
  file: (path: string, opts?: RequestOptions) => Promise<SavedFile>;
}

export function makeHttp(client: ClientConfig): Http {
  const json = async <T>(path: string, opts: RequestOptions): Promise<T> => {
    const text = await (await send(client, path, opts)).text();
    return (text ? JSON.parse(text) : undefined) as T;
  };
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

export function retryServerError(failures: number, error: unknown): boolean {
  const status = (error as { status?: number } | null)?.status ?? 0;
  return !(status >= 400 && status < 500) && failures < RETRIES;
}

export const requestDefaults = {
  queries: { networkMode: "always", refetchOnReconnect: true, retry: retryServerError },
  mutations: { networkMode: "always", retry: false },
} as const;
