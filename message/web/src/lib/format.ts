export function when(at: string | null | undefined): string {
  return at ? new Date(at).toLocaleString("zh-CN", { hour12: false }) : "—";
}
