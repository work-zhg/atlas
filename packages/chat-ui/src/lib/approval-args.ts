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
  name: t("arg.name"),
  new_name: t("arg.newName"),
  title: t("arg.title"),
  type: t("arg.type"),
  team: t("arg.team"),
  project: t("arg.project"),
  template: t("arg.template"),
  step: t("arg.step"),
  steps: t("arg.step"),
  order: t("arg.order"),
  role: t("arg.role"),
  roles: t("arg.role"),
  members: t("arg.members"),
  reviewers: t("arg.reviewers"),
  instructions: t("arg.instructions"),
  form: t("arg.form"),
  fields: t("arg.fields"),
  options: t("arg.options"),
  unit: t("arg.unit"),
  note: t("common.notes"),
};

export interface ArgField {
  label: string;
  text?: string;
  fields?: ArgField[];
}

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

const isRecord = (value: unknown): value is Args => typeof value === "object" && value !== null && !Array.isArray(value);

const isBlank = (value: unknown) =>
  value === null || value === undefined || value === "" || (isRecord(value) && Object.keys(value).length === 0);

function plain(value: unknown): string {
  if (typeof value === "boolean") return value ? t("arg.yes") : t("arg.no");
  return String(value);
}

function item(value: unknown, index: number): ArgField {
  const label = String(index + 1);
  if (!isRecord(value)) return field(label, value);
  const own = ["name", "title"].find((key) => typeof value[key] === "string" && value[key] !== "");
  if (!own) return { label, fields: argFields(value) };
  const { [own]: heading, ...rest } = value;
  return { label: String(heading), fields: argFields(rest) };
}

function field(label: string, value: unknown): ArgField {
  if (isRecord(value)) return { label, fields: argFields(value) };
  if (!Array.isArray(value)) return { label, text: plain(value) };
  if (value.length === 0) return { label, text: t("arg.emptyList") };
  if (value.some((v) => typeof v === "object" && v !== null)) return { label, fields: value.map(item) };
  return { label, text: value.map(plain).join("\n") };
}

export function argFields(args: Args): ArgField[] {
  return Object.entries(args)
    .filter(([, value]) => !isBlank(value))
    .map(([key, value]) => field(FIELD_LABEL[key] ?? key, value));
}
