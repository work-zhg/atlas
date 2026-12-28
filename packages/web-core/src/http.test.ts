import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, toApiError } from "./errors";
import { apiUrl, makeHttp, retryServerError, type ClientConfig } from "./http";

afterEach(() => {
  vi.unstubAllGlobals();
});

function serve(...responses: Response[]) {
  const mock = vi.fn(async (_url: string, _init: RequestInit) => responses.shift()!);
  vi.stubGlobal("fetch", mock);
  return mock;
}

const json = (status: number, body: unknown) => new Response(JSON.stringify(body), { status });
const failure = (code: string, message: string, details = {}) => ({ code, message, details, request_id: "7f3a9c2e" });

describe("apiUrl", () => {
  it("同源前缀、完整地址都不丢路径", () => {
    expect(apiUrl("/v1/me", undefined, "/atlas")).toBe("/atlas/v1/me");
    expect(apiUrl("v1/me", undefined, "https://a.test/atlas/")).toBe("https://a.test/atlas/v1/me");
    expect(apiUrl("", undefined, "/opscenter/api/jobs")).toBe("/opscenter/api/jobs");
  });

  it("空的参数不写，数组写多次，中文要编码", () => {
    expect(apiUrl("/x", { a: 0, b: "", c: null, d: undefined, e: false, tag: ["一", "b"] }, "")).toBe(
      "/x?a=0&e=false&tag=%E4%B8%80&tag=b",
    );
  });
});

describe("makeHttp", () => {
  const client: ClientConfig = { apiBase: "/atlas" };

  it("401 后刷新成功就重放一次，请求头现取", async () => {
    const mock = serve(json(401, {}), json(200, { ok: true }));
    let token = "old";
    const refresh = vi.fn(async () => {
      token = "new";
      return true;
    });
    const http = makeHttp({ ...client, headers: () => ({ Authorization: token }), refresh });
    expect(await http.post("/v1/me", { a: 1 })).toEqual({ ok: true });
    expect(refresh).toHaveBeenCalledTimes(1);
    expect(mock.mock.calls.map(([, init]) => (init.headers as Record<string, string>).Authorization)).toEqual(["old", "new"]);
    expect(mock.mock.calls[1]![1].body).toBe(JSON.stringify({ a: 1 }));
  });

  it("登录过期刷新不了就通知一次；连不上时说清楚", async () => {
    const onSignedOut = vi.fn();
    serve(json(401, {}));
    await expect(makeHttp({ ...client, refresh: async () => false, onSignedOut }).get("/v1/me")).rejects.toMatchObject({ status: 401 });
    expect(onSignedOut).toHaveBeenCalledTimes(1);

    serve(json(401, {}), json(200, {}));
    await makeHttp({ ...client, refresh: async () => true, onSignedOut }).get("/v1/me");
    expect(onSignedOut).toHaveBeenCalledTimes(1);

    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    await expect(makeHttp({ ...client, onSignedOut }).get("/v1/me")).rejects.toMatchObject({ status: 0, code: "UNREACHABLE" });
    expect(onSignedOut).toHaveBeenCalledTimes(1);
  });

  it("刷新不了、没给 refresh、重放还是 401：抛 401，不再试", async () => {
    let mock = serve(json(401, {}));
    await expect(makeHttp({ ...client, refresh: async () => false }).get("/v1/me")).rejects.toMatchObject({ status: 401 });
    expect(mock).toHaveBeenCalledTimes(1);

    mock = serve(json(401, {}));
    await expect(makeHttp(client).get("/v1/me")).rejects.toBeInstanceOf(ApiError);
    expect(mock).toHaveBeenCalledTimes(1);

    mock = serve(json(401, {}), json(401, {}));
    await expect(makeHttp({ ...client, refresh: async () => true }).get("/v1/me")).rejects.toMatchObject({ status: 401 });
    expect(mock).toHaveBeenCalledTimes(2);
  });

  it("不带内容的写请求发 {}；要说「没有内容」就给 null", async () => {
    const mock = serve(json(200, {}), json(200, {}));
    const http = makeHttp(client);
    await http.post("/v1/x");
    await http.post("/v1/x", null);
    expect(mock.mock.calls.map(([, init]) => init.body)).toEqual(["{}", "null"]);
  });

  it("查询参数、请求头可以另给", async () => {
    const mock = serve(json(200, {}), json(200, {}));
    const http = makeHttp(client);
    await http.post("/v1/runs/1/cancel");
    await http.post("/v1/x", { a: 1 }, { query: { dry_run: true }, headers: { "Idempotency-Key": "k" } });
    expect(mock.mock.calls[0]![1].body).toBe("{}");
    expect(mock.mock.calls[1]![0]).toBe("/atlas/v1/x?dry_run=true");
    expect(mock.mock.calls[1]![1].headers).toEqual({ "Content-Type": "application/json", "Idempotency-Key": "k" });
  });

  it("表单不写 Content-Type（边界串由浏览器定），文件原样发", async () => {
    const mock = serve(json(200, {}), json(200, {}));
    const http = makeHttp(client);
    const form = new FormData();
    const file = new Blob(["x"], { type: "text/markdown" });
    await http.post("/v1/skills", form);
    await http.putFile("/v1/files", file, { path: "a.md" });
    expect(mock.mock.calls[0]![1]).toMatchObject({ body: form, headers: {} });
    expect(mock.mock.calls[1]![0]).toBe("/atlas/v1/files?path=a.md");
    expect(mock.mock.calls[1]![1]).toMatchObject({
      method: "PUT",
      body: file,
      headers: { "Content-Type": "application/octet-stream" },
    });
  });

  it("没有内容的响应是 undefined；取文件时带上服务端给的名字", async () => {
    serve(
      new Response(null, { status: 204 }),
      new Response("a,b", { headers: { "Content-Disposition": "attachment; filename*=UTF-8''%E8%A1%A8.csv" } }),
      new Response("a,b"),
    );
    const http = makeHttp(client);
    expect(await http.del("/v1/x")).toBeUndefined();
    const named = await http.file("/v1/export");
    expect(named.name).toBe("表.csv");
    expect(await named.blob.text()).toBe("a,b");
    expect((await http.file("/v1/export")).name).toBe("");
  });
});

describe("toApiError", () => {
  it("编号、代码、细节都带上", async () => {
    const e = await toApiError(json(409, failure("DRAFT_CONFLICT", "草稿已被别人改过", { seq: 3 })));
    expect(e).toMatchObject({
      status: 409,
      code: "DRAFT_CONFLICT",
      message: "草稿已被别人改过",
      details: { seq: 3 },
      requestId: "7f3a9c2e",
    });
  });

  it("参数没通过校验：说清是哪个字段", async () => {
    const errors = [
      { loc: ["body", "services", 0, "credential", "type"], msg: "Input should be 'none'" },
      { loc: ["query", "limit"], msg: "too big" },
      { loc: ["body"], msg: "Field required" },
    ];
    const e = await toApiError(json(422, failure("VALIDATION_FAILED", "请求参数不正确", { errors })));
    expect(e.message).toBe(
      "请求参数不正确：services[0].credential.type：Input should be 'none'；query.limit：too big；Field required",
    );
  });

  it("不是我们自己的格式：不给原文，也不能抛", async () => {
    const page = (status: number) => toApiError(new Response("<html>upstream 10.0.0.3 refused</html>", { status }));
    expect(await page(502)).toMatchObject({ code: "HTTP_502", message: "系统忙不过来了，请稍后再试", requestId: "" });
    expect(await page(413)).toMatchObject({ code: "HTTP_413", message: "文件太大，传不上去" });
    expect(await page(404)).toMatchObject({ code: "HTTP_404", message: "请求失败（404）" });
    expect((await toApiError(json(400, { detail: "旧格式" }))).message).toBe("请求失败（400）");
    expect((await toApiError(json(500, null))).code).toBe("HTTP_500");
  });
});

describe("retryServerError", () => {
  it("4xx 不重试；5xx、断网最多再试两次", () => {
    expect(retryServerError(0, new ApiError(404, "NOT_FOUND", ""))).toBe(false);
    expect(retryServerError(1, new ApiError(503, "INTERNAL", ""))).toBe(true);
    expect(retryServerError(1, new TypeError("Failed to fetch"))).toBe(true);
    expect(retryServerError(2, new TypeError("Failed to fetch"))).toBe(false);
  });
});
