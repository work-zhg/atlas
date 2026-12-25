import { describe, expect, it } from "vitest";

import { namesIn, pathParams } from "./path";

describe("pathParams", () => {
  it("取出每一段的编号", () => {
    expect(pathParams("/flows/[id]/n/[node]", "/flows/a1/n/b2")).toEqual({ id: "a1", node: "b2" });
  });

  it("更深的地址也认", () => {
    expect(pathParams("/dashboards/[id]", "/dashboards/a1/edit")).toEqual({ id: "a1" });
  });

  it.each(["/dashboards", "/dashboards/", "/datasets/a1", "/"])("不在这条路由下：%s", (at) => {
    expect(pathParams("/dashboards/[id]", at)).toEqual({ id: "" });
  });

  it("编过码的还原，人手输错的原样给", () => {
    expect(pathParams("/services/[name]", "/services/%E9%A3%9E%E4%B9%A6")).toEqual({ name: "飞书" });
    expect(pathParams("/services/[name]", "/services/100%")).toEqual({ name: "100%" });
  });
});

it("占位页要给出路由里的每个编号", () => {
  expect(namesIn("/i/[instance]/projects/[kind]/[id]")).toEqual(["instance", "kind", "id"]);
});
