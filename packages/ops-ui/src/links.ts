export const OPSCENTER = "opscenter";

export function opsUrl(system: string, path = "/"): string {
  return `/${system === OPSCENTER ? "opscenter-ui" : `${system}-ops-ui`}${path}`;
}
