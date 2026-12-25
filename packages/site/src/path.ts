type Names<P extends string> = P extends `${string}[${infer Name}]${infer Rest}` ? Name | Names<Rest> : never;

export type PathParams<P extends string> = Record<Names<P>, string>;

const nameOf = (part: string) => /^\[(\w+)\]$/.exec(part)?.[1];

export const namesIn = (pattern: string) => pattern.split("/").flatMap((part) => nameOf(part) ?? []);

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
    return text;
  }
}
