import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { atLeast, higher } from "./level";
import { csrfHeaders, goLogin, loginUrl, refreshSession } from "./session";

beforeEach(() => {
  vi.useFakeTimers();
  vi.stubGlobal("document", { cookie: "theme=dark; uc_csrf=a%3Db" });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("统一登录", () => {
  it("CSRF 头取自 Cookie；没登录就没有", () => {
    expect(csrfHeaders()).toEqual({ "X-UC-CSRF": "a=b" });
    vi.stubGlobal("document", { cookie: "" });
    expect(csrfHeaders()).toEqual({});
  });

  it("同时撞上 401 只刷新一次，过一会儿再撞上才刷新第二次", async () => {
    const fetchMock = vi.fn(async () => new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    expect(await Promise.all([refreshSession(), refreshSession()])).toEqual([true, true]);
    expect(await refreshSession()).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledWith("/uc/api/v1/auth/refresh", expect.objectContaining({ method: "POST" }));

    await vi.advanceTimersByTimeAsync(1000);
    fetchMock.mockRejectedValueOnce(new TypeError("Failed to fetch"));
    expect(await refreshSession()).toBe(false);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    await vi.advanceTimersByTimeAsync(1000);
  });

  it("登录后回到当前页", () => {
    vi.stubGlobal("window", { location: { pathname: "/atlas-ui/chat", search: "?t=1" } });
    expect(loginUrl()).toBe("/uc-ui/login?next=%2Fatlas-ui%2Fchat%3Ft%3D1");
    expect(loginUrl("/x")).toBe("/uc-ui/login?next=%2Fx");
  });

  it("几个请求先后发现没登录，只跳一次；没跳成还能再跳", () => {
    const assign = vi.fn();
    vi.stubGlobal("window", { location: { pathname: "/atlas-ui", search: "", assign } });
    goLogin();
    vi.advanceTimersByTime(3000);
    goLogin();
    expect(assign).toHaveBeenCalledTimes(1);
    expect(assign).toHaveBeenCalledWith("/uc-ui/login?next=%2Fatlas-ui");

    vi.advanceTimersByTime(10_000);
    goLogin();
    expect(assign).toHaveBeenCalledTimes(2);
  });
});

describe("数据级别", () => {
  it("高的包含低的，没有就是「无」", () => {
    expect(atLeast("WRITE", "READ")).toBe(true);
    expect(atLeast("READ", "WRITE")).toBe(false);
    expect(atLeast(undefined, "READ")).toBe(false);
    expect(atLeast(null, "NONE")).toBe(true);
    expect(higher("READ", "OWNER")).toBe("OWNER");
  });
});
