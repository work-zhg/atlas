import type { ReactNode } from "react";

import { Fresh } from "./fresh";
import { namesIn } from "./path";

/** 占位的编号。layout.mjs 按它认出哪些文件是占位页。 */
const PLACEHOLDER = "_";

/**
 * 带编号的地址。每个 [编号] 目录放一个 layout.tsx：
 *
 *     const segment = dynamicSegment("/flows/[id]");
 *     export const generateStaticParams = segment.params;
 *     export default segment.Layout;
 *
 * 线上只有构建时生成好的文件，不可能每个编号一份：生成一份占位的（/flows/_.html），/flows/任何编号 都由
 * Web 服务器发这一份（layout.mjs），页面再用 usePathParams 从地址里取真的编号。
 */
export function dynamicSegment(pattern: string) {
  return {
    params: () => [Object.fromEntries(namesIn(pattern).map((name) => [name, PLACEHOLDER]))],
    Layout: ({ children }: { children: ReactNode }) => <Fresh pattern={pattern}>{children}</Fresh>,
  };
}
