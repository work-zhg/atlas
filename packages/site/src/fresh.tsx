"use client";

import { Fragment, type ReactNode, useSyncExternalStore } from "react";

import { usePathParams } from "./use-path-params";

const never = () => () => {};

/** 编号一变，下面的页面就重新来过；第一次显示等到知道真的编号以后。 */
export function Fresh({ pattern, children }: { pattern: string; children: ReactNode }) {
  // 发下来的 HTML 里编号是占位的，浏览器接手的第一遍要和它一样，否则 React 报两边对不上
  const known = useSyncExternalStore(never, () => true, () => false);
  const params = usePathParams(pattern);
  if (!known) return null;
  // 对 Next 来说 /flows/甲 和 /flows/乙 是同一个占位页：不换 key，甲页面上填了一半的东西会带到乙
  return <Fragment key={Object.values(params).join("/")}>{children}</Fragment>;
}
