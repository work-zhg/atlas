import { ApiError } from "@atlas/web-core";
import { t } from "../i18n";
import type { FieldType, FormDef, FormField, FormRule, FormStage, FormViolation, Structure } from "./types";

export const FIELD_TYPES: Record<FieldType, { name: string; icon: string; fit: string }> = {
  text: { name: t("fieldType.text"), icon: "pencil", fit: t("fieldType.textExample") },
  textarea: { name: t("fieldType.textarea"), icon: "list", fit: t("fieldType.textareaExample") },
  number: { name: t("fieldType.number"), icon: "chart", fit: t("fieldType.numberExample") },
  date: { name: t("fieldType.date"), icon: "clock", fit: t("fieldType.dateExample") },
  select: { name: t("fieldType.select"), icon: "check", fit: t("fieldType.selectExample") },
  multiselect: { name: t("fieldType.multi"), icon: "layers", fit: t("fieldType.multiExample") },
  boolean: { name: t("fieldType.boolean"), icon: "sliders", fit: t("fieldType.booleanExample") },
  member: { name: t("common.members"), icon: "user", fit: t("fieldType.user") },
  url: { name: t("fieldType.url"), icon: "globe", fit: t("fieldType.urlExample") },
  file: { name: t("common.file"), icon: "file", fit: t("fieldType.file") },
};

export const RULE_TYPES: Record<string, { name: string; tone: "req" | "edit"; desc: (st: FormStage) => string }> = {
  required: {
    name: t("common.required"),
    tone: "req",
    desc: (st) => (st.stage === "start" ? t("rule.requiredAtStart") : t("rule.requiredAtSubmit")),
  },
  editable: {
    name: t("rule.editable"),
    tone: "edit",
    desc: (st) => (st.stage === "start" ? t("rule.editableAtStart") : t("rule.editableAtNode")),
  },
};

const TYPE_PROPS: Partial<Record<FieldType, Partial<FormField>>> = {
  text: { max_length: 100 },
  textarea: { max_length: 2000 },
  number: { unit: "", min: null, max: null, precision: 0 },
  select: { options: [t("form.option1"), t("form.option2")] },
  multiselect: { options: [t("form.option1"), t("form.option2")] },
  member: { multiple: false },
  file: { multiple: false },
};
const PROP_KEYS = ["max_length", "unit", "min", "max", "precision", "options", "multiple", "default"] as const;

export const START: FormStage = { stage: "start" };
export const atNode = (node: string): FormStage => ({ stage: "node", node });
export const stageKey = (st: FormStage) => (st.stage === "start" ? "start" : `node:${st.node}`);
export const sameStage = (a: FormStage, b: FormStage) => stageKey(a) === stageKey(b);

export function formOf(s: Pick<Structure, "form">): FormDef {
  return { fields: s.form?.fields ?? [], rules: s.form?.rules ?? [] };
}

export const ruleOf = (form: FormDef, type: string, st: FormStage) => form.rules.find((r) => r.type === type && sameStage(r, st));
export const isRequired = (form: FormDef, key: string, st: FormStage) => !!ruleOf(form, "required", st)?.fields.includes(key);
export const requiredAt = (form: FormDef, st: FormStage) => form.fields.filter((f) => isRequired(form, f.key, st));
export function editableAt(form: FormDef, st: FormStage): FormField[] | null {
  const r = ruleOf(form, "editable", st);
  return r ? form.fields.filter((f) => r.fields.includes(f.key)) : null;
}
export const canEdit = (form: FormDef, key: string, st: FormStage) => {
  const r = ruleOf(form, "editable", st);
  return !r || r.fields.includes(key);
};

export function requiredSummary(form: FormDef, key: string, stageName: (st: FormStage) => string): string {
  const names = form.rules.filter((r) => r.type === "required" && r.fields.includes(key)).map(stageName);
  if (!names.length) return t("common.optional");
  return names.length <= 2 ? t("rule.requiredFields", { names: names.join(t("common.listSeparator")) }) : t("rule.requiredMore", { names: names[0], count: names.length });
}

export function newField(form: FormDef, type: FieldType): FormField {
  let n = form.fields.length + 1;
  while (form.fields.some((f) => f.key === `field_${n}`)) n++;
  return { key: `field_${n}`, label: t("form.newField", { type: FIELD_TYPES[type].name }), type, ...structuredClone(TYPE_PROPS[type] ?? {}) };
}

export function withForm(s: Structure, form: FormDef): Structure {
  return { ...s, form };
}

export function updateField(form: FormDef, key: string, patch: Partial<FormField>): FormDef {
  const fields = form.fields.map((f) => (f.key === key ? { ...f, ...patch } : f));
  const rules =
    patch.key && patch.key !== key ? form.rules.map((r) => ({ ...r, fields: r.fields.map((k) => (k === key ? patch.key! : k)) })) : form.rules;
  return { fields, rules };
}

export function changeType(form: FormDef, key: string, type: FieldType): FormDef {
  const fields = form.fields.map((f) => {
    if (f.key !== key) return f;
    const base: FormField = { key: f.key, label: f.label, type, ...(f.help ? { help: f.help } : {}) };
    for (const k of PROP_KEYS) delete (base as unknown as Record<string, unknown>)[k];
    return { ...base, ...structuredClone(TYPE_PROPS[type] ?? {}) };
  });
  const rules =
    type === "file" ? form.rules.map((r) => (r.type === "required" && r.stage === "start" ? { ...r, fields: r.fields.filter((k) => k !== key) } : r)) : form.rules;
  return { fields, rules };
}

export function removeField(form: FormDef, key: string): FormDef {
  return { fields: form.fields.filter((f) => f.key !== key), rules: form.rules.map((r) => ({ ...r, fields: r.fields.filter((k) => k !== key) })) };
}

export function moveField(form: FormDef, key: string, delta: -1 | 1): FormDef {
  const i = form.fields.findIndex((f) => f.key === key);
  const j = i + delta;
  if (i < 0 || j < 0 || j >= form.fields.length) return form;
  const fields = [...form.fields];
  [fields[i], fields[j]] = [fields[j]!, fields[i]!];
  return { ...form, fields };
}

export function addRule(form: FormDef, type: string, st: FormStage): FormDef {
  if (ruleOf(form, type, st)) return form;
  const fields = type === "editable" ? requiredAt(form, st).map((f) => f.key) : [];
  return { ...form, rules: [...form.rules, { ...st, type, fields } as FormRule] };
}

export function setRuleFields(form: FormDef, rule: FormRule, fields: string[]): FormDef {
  return { ...form, rules: form.rules.map((r) => (r === rule ? { ...r, fields } : r)) };
}

export function removeRule(form: FormDef, rule: FormRule): FormDef {
  return { ...form, rules: form.rules.filter((r) => r !== rule) };
}

export function dropNodeRules(s: Structure, node: string): Structure {
  if (!s.form) return s;
  return { ...s, form: { ...s.form, rules: s.form.rules.filter((r) => !(r.stage === "node" && r.node === node)) } };
}

export const emptyValue = (v: unknown) => v === null || v === undefined || v === "" || (Array.isArray(v) && !v.length);
export const sameValue = (a: unknown, b: unknown) => JSON.stringify(emptyValue(a) ? null : a) === JSON.stringify(emptyValue(b) ? null : b);

export function defaultInput(f: FormField): unknown {
  if (emptyValue(f.default)) return undefined;
  if (f.type === "boolean") return f.default ? t("form.yes") : t("form.no");
  return f.default;
}

export function violationsOf(e: unknown): Record<string, string> | null {
  if (!(e instanceof ApiError) || e.code !== "FORM_INVALID") return null;
  const out: Record<string, string> = {};
  for (const v of (e.details.violations as FormViolation[] | undefined) ?? []) out[v.field] = out[v.field] ? t("form.fieldError", { field: out[v.field], message: v.message }) : v.message;
  return out;
}
