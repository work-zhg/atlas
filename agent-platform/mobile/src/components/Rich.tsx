import { createElement, Fragment, type ReactNode } from "react";

export function Rich({ children }: { children: ReactNode }) {
  return createElement(Fragment, null, ...(Array.isArray(children) ? (children as ReactNode[]) : [children]));
}
