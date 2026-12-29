import { t } from "./i18n";

export type ScalarKind = "string" | "int" | "float" | "bool";

export type ValueType =
  | { kind: ScalarKind }
  | { kind: "list"; element: ScalarKind }
  | { kind: "map"; element: ScalarKind };

export type Scalar = string | number | boolean;
export type ConfigValue = Scalar | Scalar[] | { [key: string]: Scalar };

const SCALAR_KINDS: readonly string[] = ["string", "int", "float", "bool"] satisfies ScalarKind[];
const CONTAINER = /^(list|map)<(string|int|float|bool)>$/;

export function parseType(text: string): ValueType | null {
  if (SCALAR_KINDS.includes(text)) return { kind: text as ScalarKind };
  const m = CONTAINER.exec(text);
  if (!m) return null;
  return { kind: m[1] as "list" | "map", element: m[2] as ScalarKind };
}

export const KIND_LABEL: Record<ScalarKind, string> = {
  string: t("kind.text"),
  int: t("kind.integer"),
  float: t("kind.decimal"),
  bool: t("kind.switch"),
};

const INT = /^[-+]?\d+$/;
const FLOAT = /^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$/;

export type Checked<T> = { ok: true; value: T } | { ok: false; error: string };

export function parseScalar(kind: ScalarKind, text: string): Checked<Scalar> {
  switch (kind) {
    case "string":
      return { ok: true, value: text };
    case "bool":
      return text === "true" || text === "false" ? { ok: true, value: text === "true" } : { ok: false, error: t("value.chooseOnOff") };
    case "int": {
      const one = text.trim();
      if (!INT.test(one)) return { ok: false, error: t("value.enterInteger") };
      const n = Number(one);
      return Number.isSafeInteger(n) ? { ok: true, value: n } : { ok: false, error: t("value.tooLarge") };
    }
    case "float": {
      const one = text.trim();
      const n = Number(one);
      return FLOAT.test(one) && Number.isFinite(n) ? { ok: true, value: n } : { ok: false, error: t("value.enterNumber") };
    }
  }
}

export function scalarLabel(kind: ScalarKind, value: Scalar): string {
  if (kind === "bool") return value ? t("value.on") : t("value.off");
  if (kind === "string" && value === "") return t("value.empty");
  return String(value);
}

function checkScalar(kind: ScalarKind, value: unknown, where: string): string | null {
  const ok =
    kind === "bool"
      ? typeof value === "boolean"
      : kind === "int"
        ? Number.isSafeInteger(value)
        : kind === "float"
          ? typeof value === "number" && Number.isFinite(value)
          : typeof value === "string";
  return ok ? null : t("value.wrongKind", { where, kind, value: JSON.stringify(value) });
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function checkValue(type: ValueType, value: unknown): string | null {
  switch (type.kind) {
    case "list":
      if (!Array.isArray(value)) return t("value.notList", { element: type.element });
      for (const [i, item] of value.entries()) {
        const error = checkScalar(type.element, item, t("value.item", { index: i + 1 }));
        if (error) return error;
      }
      return null;
    case "map":
      if (!isRecord(value)) return t("value.notMap", { element: type.element });
      for (const [k, item] of Object.entries(value)) {
        const error = checkScalar(type.element, item, t("value.valueOfKey", { key: JSON.stringify(k) }));
        if (error) return error;
      }
      return null;
    default:
      return checkScalar(type.kind, value, t("value.value"));
  }
}

export function sameValue(a: unknown, b: unknown): boolean {
  if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((x, i) => sameValue(x, b[i]));
  if (isRecord(a) && isRecord(b)) {
    const keys = Object.keys(a);
    return keys.length === Object.keys(b).length && keys.every((k) => Object.hasOwn(b, k) && sameValue(a[k], b[k]));
  }
  return a === b;
}

export interface ListOp {
  op: "keep" | "add" | "del";
  value: Scalar;
}

export function diffList(before: readonly Scalar[], after: readonly Scalar[]): ListOp[] {
  const n = before.length;
  const m = after.length;
  const w = m + 1;
  const lcs = new Uint32Array((n + 1) * w);
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      lcs[i * w + j] =
        before[i] === after[j] ? (lcs[(i + 1) * w + j + 1] ?? 0) + 1 : Math.max(lcs[(i + 1) * w + j] ?? 0, lcs[i * w + j + 1] ?? 0);
    }
  }
  const ops: ListOp[] = [];
  let i = 0;
  let j = 0;
  while (i < n || j < m) {
    const b = before[i];
    const a = after[j];
    if (i < n && j < m && b === a) {
      ops.push({ op: "keep", value: b as Scalar });
      i++;
      j++;
    } else if (j >= m || (i < n && (lcs[(i + 1) * w + j] ?? 0) >= (lcs[i * w + j + 1] ?? 0))) {
      ops.push({ op: "del", value: b as Scalar });
      i++;
    } else {
      ops.push({ op: "add", value: a as Scalar });
      j++;
    }
  }
  return ops;
}

export interface MapOp {
  op: "keep" | "add" | "del" | "change";
  key: string;
  before?: Scalar;
  after?: Scalar;
}

export function diffMap(before: Readonly<Record<string, Scalar>>, after: Readonly<Record<string, Scalar>>): MapOp[] {
  const ops: MapOp[] = [];
  for (const [key, value] of Object.entries(after)) {
    if (!Object.hasOwn(before, key)) ops.push({ op: "add", key, after: value });
    else if (before[key] === value) ops.push({ op: "keep", key, after: value });
    else ops.push({ op: "change", key, before: before[key], after: value });
  }
  for (const [key, value] of Object.entries(before)) {
    if (!Object.hasOwn(after, key)) ops.push({ op: "del", key, before: value });
  }
  return ops;
}

export function formatTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  const pad = (n: number) => String(n).padStart(2, "0");
  const md = `${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
  return d.getFullYear() === new Date().getFullYear() ? md : `${d.getFullYear()}-${md}`;
}

export function compactText(type: ValueType | null, value: ConfigValue): string {
  if (type === null || type.kind === "list" || type.kind === "map") return JSON.stringify(value);
  return scalarLabel(type.kind, value as Scalar);
}
