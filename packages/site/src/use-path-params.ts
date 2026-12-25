"use client";

import { usePathname } from "next/navigation";

import { pathParams, type PathParams } from "./path";

export function usePathParams<P extends string>(pattern: P): PathParams<P> {
  return pathParams(pattern, usePathname());
}
