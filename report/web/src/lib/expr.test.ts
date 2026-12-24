/** 指标公式：和服务端跑同一份用例（report/testdata/expr-cases.json），服务端的在 test_expr_cases.py。 */
import { describe, expect, it } from "vitest";

import cases from "../../../testdata/expr-cases.json";
import { check, type ExprField } from "./expr";

const fields = cases.fields as ExprField[];

describe("写得对的", () => {
  it.each(cases.ok)("$src", ({ src, cols, warnings }) => {
    expect(check(src, fields)).toEqual({ ok: true, cols, warnings });
  });
});

describe("写错的：说明和位置", () => {
  it.each(cases.bad)("$src", ({ src, error, pos }) => {
    expect(check(src, fields)).toMatchObject({ ok: false, error, pos });
  });
});
