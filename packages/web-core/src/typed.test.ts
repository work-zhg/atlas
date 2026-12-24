/**
 * 类型对不对由 tsc 查（pnpm typecheck）：每个 @ts-expect-error 下面那行必须报错，不报错反而不过。
 */
import { afterEach, describe, expect, expectTypeOf, it, vi } from "vitest";

import { typedHttp } from "./typed";

interface Thing {
  id: string;
  name: string;
}
type Json<T> = { content: { "application/json": T } };

/** 和 openapi-typescript 生成的 paths 一个样子 */
interface paths {
  "/v1/things": {
    get: {
      parameters: { query?: { page?: number; state?: "on" | "off" | null } };
      requestBody?: never;
      responses: { 200: Json<{ items: Thing[]; total: number }> };
    };
    post: {
      parameters: { query?: never };
      requestBody: Json<{ name: string; note?: string }>;
      responses: { 201: Json<Thing> };
    };
  };
  "/v1/things/batch": {
    get: { parameters: { query: { ids: string[] } }; requestBody?: never; responses: { 200: Json<Thing[]> } };
    post?: never;
  };
  "/v1/things/{thing_id}": {
    get: { parameters: { query?: never }; requestBody?: never; responses: { 200: Json<Thing> } };
    put: {
      parameters: { query?: never };
      requestBody: { content: { "multipart/form-data": { file: string } } };
      responses: { 200: Json<Thing> };
    };
    delete: { parameters: { query?: never }; requestBody?: never; responses: { 204: { content?: never } } };
  };
  "/v1/things/{thing_id}/check": {
    post: {
      parameters: { query?: never };
      requestBody?: Json<{ level: number } | null>;
      responses: { 200: Json<Thing> };
    };
  };
  "/v1/things/{thing_id}/versions/{version}": {
    get: { parameters: { query?: never }; requestBody?: never; responses: { 200: Json<{ version: number }> } };
    post: {
      parameters: { query?: never };
      requestBody?: never;
      responses: { 200: Json<{ version: number }> };
    };
  };
}

const api = typedHttp<paths, "/v1">({ apiBase: "/demo/v1" });
const id = "a1" as string;
const version = 3 as number;

/** 只看类型，不发请求 */
const never = () => expect(true).toBe(true);

afterEach(() => vi.unstubAllGlobals());

describe("按路径得到类型", () => {
  it("返回值", () => {
    expectTypeOf(() => api.get("/things")).returns.resolves.toEqualTypeOf<{ items: Thing[]; total: number }>();
    expectTypeOf(() => api.get(`/things/${id}`)).returns.resolves.toEqualTypeOf<Thing>();
    expectTypeOf(() => api.del(`/things/${id}`)).returns.resolves.toEqualTypeOf<undefined>();
    // 路径参数是数字也认得
    expectTypeOf(() => api.get(`/things/${id}/versions/${version}`)).returns.resolves.toEqualTypeOf<{
      version: number;
    }>();
    // 写死的路径优先，不会当成 /things/{thing_id}
    expectTypeOf(() => api.get("/things/batch", { ids: ["a"] })).returns.resolves.toEqualTypeOf<Thing[]>();
    never();
  });

  it("写错了编译不过", () => {
    // @ts-expect-error 没有这个路径
    void (() => api.get("/thing"));
    // @ts-expect-error 有这个路径，没有这个方法
    void (() => api.patch(`/things/${id}`, {}));
    // @ts-expect-error 路径存成 string 就不知道是哪个接口了
    void ((path: string) => api.get(path));
    // @ts-expect-error 少了必填的 name
    void (() => api.post("/things", { note: "x" }));
    // @ts-expect-error 必填的请求体没给
    void (() => api.post("/things"));
    // @ts-expect-error 没有这个字段
    void (() => api.post("/things", { name: "x", nam: "y" }));
    // @ts-expect-error 没有这个查询参数
    void (() => api.get("/things", { size: 3 }));
    // @ts-expect-error 取值不在范围里
    void (() => api.get("/things", { state: "half" }));
    // @ts-expect-error 必填的查询参数没给
    void (() => api.get("/things/batch"));
    // @ts-expect-error 表单接口要给 FormData
    void (() => api.put(`/things/${id}`, { file: "x" }));
    never();
  });

  it("可以不给的", () => {
    void (() => api.get("/things", { page: undefined, state: null }));
    void (() => api.post("/things", { name: "x" }));
    void (() => api.post(`/things/${id}/versions/${version}`));
    void (() => api.put(`/things/${id}`, new FormData()));
    // 接口说请求体可以不给；给了就要写对
    void (() => api.post(`/things/${id}/check`));
    void (() => api.post(`/things/${id}/check`, { level: 1 }));
    // @ts-expect-error 少了必填的 level
    void (() => api.post(`/things/${id}/check`, {}));
    never();
  });

  it("运行时就是 makeHttp：地址、参数照常拼", async () => {
    const fetch = vi.fn(async () => new Response(JSON.stringify({ items: [], total: 0 })));
    vi.stubGlobal("fetch", fetch);
    await expect(api.get("/things", { page: 2 })).resolves.toEqual({ items: [], total: 0 });
    expect(fetch.mock.calls[0]).toEqual(["/demo/v1/things?page=2", expect.objectContaining({ method: "GET" })]);
  });
});
