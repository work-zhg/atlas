import type { IconName } from "@atlas/ui";

import { extensionOf } from "./paths";
import type { FileKind } from "./types";

interface Look {
  name?: string;
  tone: string;
  letter?: string;
  icon?: IconName;
}

const WORD: Look = { name: "Word", tone: "word", letter: "W" };
const SHEET: Look = { name: "Excel", tone: "sheet", letter: "X" };
const SLIDES: Look = { name: "PPT", tone: "slides", letter: "P" };

const LOOKS: Record<Exclude<FileKind, "old_office">, Look> = {
  markdown: { name: "Markdown", tone: "plain", icon: "file" },
  csv: { name: "CSV", tone: "sheet", letter: "X" },
  text: { tone: "code", icon: "code" },
  word: WORD,
  sheet: SHEET,
  slides: SLIDES,
  pdf: { name: "PDF", tone: "pdf", letter: "PDF" },
  image: { name: "图片", tone: "image", icon: "image" },
  other: { tone: "plain", icon: "box" },
};
const OLD: Record<string, Look> = { doc: WORD, xls: SHEET, ppt: SLIDES };

export function lookOf(kind: FileKind, path: string): Look {
  return kind === "old_office" ? (OLD[extensionOf(path)] ?? WORD) : LOOKS[kind];
}

export function typeName(kind: FileKind, path: string): string {
  return lookOf(kind, path).name ?? (extensionOf(path).toUpperCase() || "文件");
}

const KB = 1024;

export function sizeText(bytes: number | null | undefined): string {
  if (bytes == null) return "";
  if (bytes < KB) return `${bytes} B`;
  if (bytes < KB * KB) return `${Math.round(bytes / KB)} KB`;
  return `${Number((bytes / KB / KB).toFixed(1))} MB`;
}
