import { expect, it } from "vitest";

import { takesLatest } from "./fresh";

it("在别处改过的看板，只有没有未保存的修改时才换成新的", () => {
  expect(takesLatest(undefined, 3, false)).toBe(true);
  expect(takesLatest(3, 4, false)).toBe(true);
  expect(takesLatest(3, 4, true)).toBe(false);
  expect(takesLatest(4, 4, false)).toBe(false);
  expect(takesLatest(5, 4, false)).toBe(false);
});
