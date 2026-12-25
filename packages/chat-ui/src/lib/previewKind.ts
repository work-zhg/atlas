export type PreviewKind = "html" | "markdown" | "text" | "image" | "pdf" | "empty" | "unknown";

const BY_EXT: Record<string, PreviewKind> = {
  html: "html",
  htm: "html",
  md: "markdown",
  markdown: "markdown",
  png: "image",
  jpg: "image",
  jpeg: "image",
  gif: "image",
  webp: "image",
  svg: "image",
  ico: "image",
  pdf: "pdf",
};

const TEXT_EXT = new Set(
  (
    "txt log json jsonl yaml yml toml ini cfg conf csv tsv xml css scss less js mjs cjs ts tsx jsx " +
    "py rb go java kt rs c h cpp hpp cs php swift sh bash zsh sql graphql proto vue svelte " +
    "dockerfile makefile gitignore env lock"
  ).split(" "),
);

export function extOf(path: string): string {
  const name = path.slice(path.lastIndexOf("/") + 1).toLowerCase();
  const dot = name.lastIndexOf(".");
  return dot > 0 ? name.slice(dot + 1) : name;
}

export function previewKind(path: string, size: number | undefined): PreviewKind {
  if (size === 0) return "empty";
  const ext = extOf(path);
  return BY_EXT[ext] ?? (TEXT_EXT.has(ext) ? "text" : "unknown");
}

export const TEXT_MAX_BYTES = 1024 * 1024;
export const IMAGE_MAX_BYTES = 20 * 1024 * 1024;
