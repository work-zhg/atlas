/** 从地址里取编号。纯函数，好测；页面用 use-path-params.ts 里的 usePathParams。 */

type Names<P extends string> = P extends `${string}[${infer Name}]${infer Rest}` ? Name | Names<Rest> : never;

/** "/flows/[id]/n/[node]" → { id: string; node: string } */
export type PathParams<P extends string> = Record<Names<P>, string>;

const nameOf = (part: string) => /^\[(\w+)\]$/.exec(part)?.[1];

export const namesIn = (pattern: string) => pattern.split("/").flatMap((part) => nameOf(part) ?? []);

/** 地址在这条路由下（含更深的）就取出各个编号；不在的，编号都是空字符串。 */
export function pathParams<P extends string>(pattern: P, pathname: string): PathParams<P> {
  const parts = pattern.split("/");
  const at = pathname.split("/");
  const here = parts.every((part, i) => (nameOf(part) ? !!at[i] : part === at[i]));
  const found = parts.flatMap((part, i) => {
    const name = nameOf(part);
    return name ? [[name, here ? decoded(at[i]!) : ""]] : [];
  });
  return Object.fromEntries(found) as PathParams<P>;
}

function decoded(text: string): string {
  try {
    return decodeURIComponent(text);
  } catch {
    return text; // 地址是人手输的，% 后面可能不是编码
  }
}
