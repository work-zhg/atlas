"use client";

import { Fragment, type ReactNode, useSyncExternalStore } from "react";

import { usePathParams } from "./use-path-params";

const never = () => () => {};

export function Fresh({ pattern, children }: { pattern: string; children: ReactNode }) {
  const known = useSyncExternalStore(never, () => true, () => false);
  const params = usePathParams(pattern);
  if (!known) return null;
  return <Fragment key={Object.values(params).join("/")}>{children}</Fragment>;
}
