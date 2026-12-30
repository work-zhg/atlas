import { expect, it } from "vitest";

import shapes from "../../../testdata/chart-shapes.json";
import { CHART_TYPES, type Slot } from "./charts";

const total = (slots: Slot[], kind: Slot["kind"]) =>
  slots.filter((s) => s.kind === kind).reduce<[number, number]>(([min, max], s) => [min + s.min, max + s.max], [0, 0]);

it("对话里建图用的维度、指标个数和页面上的一样", () => {
  const page = Object.fromEntries(
    CHART_TYPES.map(({ type, slots }) => [type, { dims: total(slots, "dim"), metrics: total(slots, "metric") }]),
  );
  expect(page).toEqual(shapes);
});
