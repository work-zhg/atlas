/** 和后端各写一份的规则：两边跑同一份用例（teamflow/testdata/flow-cases.json），后端的在 test_rules.py。 */
import { describe, expect, it } from "vitest";

import cases from "../../../testdata/flow-cases.json";
import { can } from "./access";
import { FIELD_TYPES, newField, RULE_TYPES } from "./form";
import { ancestors, downstreams, isRoot, nodeIds, removeNode, upstreams } from "./structure";
import type { FieldType, Level, Step, Structure } from "./types";

const structure = (flow: unknown): Structure => {
  const s = { roles: {}, flow: flow as Step[], nodes: {} } as unknown as Structure;
  for (const id of nodeIds(s)) s.nodes[id] = { name: id, instructions: "", exec_role: "", admit: null, exit: { roles: [], rule: "any" } };
  return s;
};

describe("步骤推出上下游", () => {
  it.each(cases.deps)("$name", ({ flow, deps, ancestors: above }) => {
    const s = structure(flow);
    expect(upstreams(s)).toEqual(deps);
    for (const [id, ups] of Object.entries(deps)) {
      expect(isRoot(s, id)).toBe(ups.length === 0);
      expect(ancestors(s, id)).toEqual((above as Record<string, string[]>)[id]);
      for (const up of ups) expect(downstreams(s)[up]).toContain(id);
    }
  });
});

describe("删一个节点", () => {
  it.each(cases.remove)("$name", ({ flow, id, after }) => {
    expect(removeNode(structure(flow), id).flow).toEqual(after);
  });
});

describe("表单", () => {
  it("字段类型和各自的设置和后端一样", () => {
    const base = ["key", "label", "type"];
    const mine = Object.fromEntries(
      (Object.keys(FIELD_TYPES) as FieldType[]).map((t) => [
        t,
        Object.keys(newField({ fields: [], rules: [] }, t)).filter((k) => !base.includes(k)).sort(),
      ]),
    );
    expect(mine).toEqual(cases.field_props);
  });

  it("规则类型和后端一样", () => {
    expect(Object.keys(RULE_TYPES).sort()).toEqual(cases.rule_types);
  });
});

describe("能不能做", () => {
  const LEVELS: Level[] = ["NONE", "READ", "WRITE", "OWNER"];
  it.each(Object.entries(cases.actions))("%s", (action, [code, need]) => {
    const name = action as keyof ReturnType<typeof can>;
    for (const level of LEVELS) {
      const enough = need === null || LEVELS.indexOf(level) >= LEVELS.indexOf(need as Level);
      expect(can({ operations: [code as string] }, level)[name]).toBe(enough);
    }
    expect(can({ operations: [] }, "OWNER")[name]).toBe(false);
  });
});
