"use client";

import { usePathname } from "next/navigation";

import { pathParams, type PathParams } from "./path";

/**
 * 地址里的编号：const { id, node } = usePathParams("/flows/[id]/n/[node]")
 *
 * ★ 不用 Next 的 useParams：线上的页面是构建时生成的，那时没有真的编号，它拿到的永远是占位的「_」。
 * 写的是完整路由（不含「(分组)」）。更深的地址也认；不在这条路由下时，编号是空字符串。
 */
export function usePathParams<P extends string>(pattern: P): PathParams<P> {
  return pathParams(pattern, usePathname());
}
