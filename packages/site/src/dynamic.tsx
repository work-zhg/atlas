import type { ReactNode } from "react";

import { Fresh } from "./fresh";
import { namesIn } from "./path";

const PLACEHOLDER = "_";

export function dynamicSegment(pattern: string) {
  return {
    params: () => [Object.fromEntries(namesIn(pattern).map((name) => [name, PLACEHOLDER]))],
    Layout: ({ children }: { children: ReactNode }) => <Fresh pattern={pattern}>{children}</Fresh>,
  };
}
