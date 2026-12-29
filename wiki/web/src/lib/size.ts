const KB = 1024;

export function sizeText(bytes: number | null | undefined): string {
  if (bytes == null) return "";
  if (bytes < KB) return `${bytes} B`;
  if (bytes < KB * KB) return `${Math.round(bytes / KB)} KB`;
  return `${Number((bytes / KB / KB).toFixed(1))} MB`;
}
