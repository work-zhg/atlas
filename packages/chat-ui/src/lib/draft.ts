const PREFIX = "atlas:draft:";

export function readDraft(key: string | undefined): string {
  if (!key || typeof window === "undefined") return "";
  try {
    return window.sessionStorage.getItem(PREFIX + key) ?? "";
  } catch {
    return "";
  }
}

export function saveDraft(key: string | undefined, text: string): void {
  if (!key || typeof window === "undefined") return;
  try {
    if (text) window.sessionStorage.setItem(PREFIX + key, text);
    else window.sessionStorage.removeItem(PREFIX + key);
  } catch {
    return;
  }
}
