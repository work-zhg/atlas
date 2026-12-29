import { t } from "../i18n";

type Args = Record<string, unknown>;

export interface KnownCall {
  name: "execute" | "edit_file" | "write_file";
  args: Args;
}

const FIELD_LABEL: Record<string, string> = {
  file_path: t("common.file"),
  path: t("common.path"),
  paths: t("common.file"),
  url: t("arg.url"),
  query: t("common.search"),
  pattern: t("arg.pattern"),
  prompt: t("arg.prompt"),
  description: t("common.notes"),
};

const text = (args: Args, key: string) => (typeof args[key] === "string" ? args[key] : undefined);

export function knownCall(args: Args): KnownCall | null {
  if (text(args, "command") !== undefined) return { name: "execute", args };
  const path = text(args, "file_path") ?? text(args, "path");
  if (path === undefined) return null;
  if (text(args, "old_string") !== undefined && text(args, "new_string") !== undefined) {
    return { name: "edit_file", args: { ...args, file_path: path } };
  }
  const content = text(args, "content");
  return content === undefined ? null : { name: "write_file", args: { file_path: path, content } };
}

function plain(value: unknown): string {
  if (typeof value === "string") return value;
  if (Array.isArray(value) && value.every((v) => typeof v === "string")) return value.join("\n");
  return JSON.stringify(value, null, 2);
}

export function argFields(args: Args): { label: string; text: string }[] {
  return Object.entries(args)
    .filter(([, v]) => v !== null && v !== undefined && v !== "")
    .map(([key, value]) => ({ label: FIELD_LABEL[key] ?? key, text: plain(value) }));
}
