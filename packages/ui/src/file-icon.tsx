import styles from "./file-icon.module.css";
import { t } from "./i18n";
import { Icon, type IconName } from "./icon";

export type FileKind = "markdown" | "csv" | "text" | "word" | "sheet" | "slides" | "pdf" | "image" | "old_office" | "other";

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
  image: { name: t("file.image"), tone: "image", icon: "image" },
  other: { tone: "plain", icon: "box" },
};
const OLD: Record<string, Look> = { doc: WORD, xls: SHEET, ppt: SLIDES };

const extensionOf = (path: string) => /[^/]\.([^./]+)$/.exec(path)?.[1]?.toLowerCase() ?? "";
const lookOf = (kind: FileKind, path: string): Look => (kind === "old_office" ? (OLD[extensionOf(path)] ?? WORD) : LOOKS[kind]);

export function fileTypeName(kind: FileKind, path: string): string {
  return lookOf(kind, path).name ?? (extensionOf(path).toUpperCase() || t("common.file"));
}

export function FileIcon({ kind, path, size = 16 }: { kind: FileKind; path: string; size?: number }) {
  const { tone, letter, icon } = lookOf(kind, path);
  const fontSize = size * (letter && letter.length > 1 ? 0.4 : 0.6);
  return (
    <span className={`${styles.file} ${styles[tone]}`} style={{ width: size, height: size, fontSize }} title={fileTypeName(kind, path)}>
      {letter ?? <Icon name={icon ?? "file"} size={size - 1} />}
    </span>
  );
}
