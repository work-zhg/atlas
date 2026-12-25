export const UC_UI_BASE = (process.env.NEXT_PUBLIC_UC_UI_BASE ?? "/uc-ui").replace(/\/+$/, "");

export function ucProfileUrl(): string {
  return `${UC_UI_BASE}/me`;
}
