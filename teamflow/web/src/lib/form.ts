/**
 * 流程表单的读和改。字段类型、规则类型和后端 atlas_teamflow/structure/form.py 一样：两边都跑
 * teamflow/testdata/flow-cases.json。
 *
 * ★ 表单 = 字段 + 规则。字段只管取值；哪一步必填、哪一步能改都是规则，按阶段（发起 + 每个节点）写，
 *   规则按 type 扩展。规则只在编排器的「表单」页签里配，「步骤」页签不配表单。
 * ★ 接口按字段名称传、值用给人看的写法（成员写账号、是否写「是 / 否」）：读表单的 input 就是这种写法。
 * ★ 改结构的函数都返回新对象（不改入参）。
 */
import { ApiError } from "@atlas/web-core";
import type { FieldType, FormDef, FormField, FormRule, FormStage, FormViolation, Structure } from "./types";

export const FIELD_TYPES: Record<FieldType, { name: string; icon: string; fit: string }> = {
  text: { name: "单行文本", icon: "pencil", fit: "编号、短标题" },
  textarea: { name: "多行文本", icon: "list", fit: "说明、备注" },
  number: { name: "数字", icon: "chart", fit: "工时、金额、数量" },
  date: { name: "日期", icon: "clock", fit: "截止、上线日期" },
  select: { name: "单选", icon: "check", fit: "优先级、来源" },
  multiselect: { name: "多选", icon: "layers", fit: "影响范围、标签" },
  boolean: { name: "是/否", icon: "sliders", fit: "是否涉及某事" },
  member: { name: "成员", icon: "user", fit: "团队里的人" },
  url: { name: "链接", icon: "globe", fit: "合并请求、工单" },
  file: { name: "文件", icon: "file", fit: "流程文件里的文件" },
};

/** 规则类型：以后加新的就在这里多一项（后端 RuleTypes 也要登记） */
export const RULE_TYPES: Record<string, { name: string; tone: "req" | "edit"; desc: (st: FormStage) => string }> = {
  required: {
    name: "必填",
    tone: "req",
    desc: (st) => (st.stage === "start" ? "发起时这些字段要有值；发起后不能清空" : "提交评审前这些字段要有值；提交过之后不能清空（被退回重做时解除）"),
  },
  editable: {
    name: "可改",
    tone: "edit",
    desc: (st) => (st.stage === "start" ? "发起时只能填这些字段" : "这一步里只能改这些字段：数字员工在它的节点里、人在步骤页里改时生效"),
  },
};

const TYPE_PROPS: Partial<Record<FieldType, Partial<FormField>>> = {
  text: { max_length: 100 },
  textarea: { max_length: 2000 },
  number: { unit: "", min: null, max: null, precision: 0 },
  select: { options: ["选项 1", "选项 2"] },
  multiselect: { options: ["选项 1", "选项 2"] },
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
/** 这个阶段能改的字段；null = 不限（没有可改规则） */
export function editableAt(form: FormDef, st: FormStage): FormField[] | null {
  const r = ruleOf(form, "editable", st);
  return r ? form.fields.filter((f) => r.fields.includes(f.key)) : null;
}
export const canEdit = (form: FormDef, key: string, st: FormStage) => {
  const r = ruleOf(form, "editable", st);
  return !r || r.fields.includes(key);
};

/** 字段在哪些阶段必填（给列表里的一行小字） */
export function requiredSummary(form: FormDef, key: string, stageName: (st: FormStage) => string): string {
  const names = form.rules.filter((r) => r.type === "required" && r.fields.includes(key)).map(stageName);
  if (!names.length) return "选填";
  return names.length <= 2 ? `${names.join("、")}必填` : `${names[0]}等 ${names.length} 处必填`;
}

// ───────────────────────────── 改定义

export function newField(form: FormDef, type: FieldType): FormField {
  let n = form.fields.length + 1;
  while (form.fields.some((f) => f.key === `field_${n}`)) n++;
  return { key: `field_${n}`, label: `新${FIELD_TYPES[type].name}字段`, type, ...structuredClone(TYPE_PROPS[type] ?? {}) };
}

export function withForm(s: Structure, form: FormDef): Structure {
  return { ...s, form };
}

export function updateField(form: FormDef, key: string, patch: Partial<FormField>): FormDef {
  const fields = form.fields.map((f) => (f.key === key ? { ...f, ...patch } : f));
  // 改了标识：规则里的引用跟着改
  const rules =
    patch.key && patch.key !== key ? form.rules.map((r) => ({ ...r, fields: r.fields.map((k) => (k === key ? patch.key! : k)) })) : form.rules;
  return { fields, rules };
}

/** 换类型：清掉类型专有的设置（选项、单位……），文件字段不能发起必填 */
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
  // 新加「可改」时先放上这个阶段的必填字段（必填的总得能改）
  const fields = type === "editable" ? requiredAt(form, st).map((f) => f.key) : [];
  return { ...form, rules: [...form.rules, { ...st, type, fields } as FormRule] };
}

export function setRuleFields(form: FormDef, rule: FormRule, fields: string[]): FormDef {
  return { ...form, rules: form.rules.map((r) => (r === rule ? { ...r, fields } : r)) };
}

export function removeRule(form: FormDef, rule: FormRule): FormDef {
  return { ...form, rules: form.rules.filter((r) => r !== rule) };
}

/** 删节点：规则随之去掉（后端规范化也会删） */
export function dropNodeRules(s: Structure, node: string): Structure {
  if (!s.form) return s;
  return { ...s, form: { ...s.form, rules: s.form.rules.filter((r) => !(r.stage === "node" && r.node === node)) } };
}

// ───────────────────────────── 值

export const emptyValue = (v: unknown) => v === null || v === undefined || v === "" || (Array.isArray(v) && !v.length);
export const sameValue = (a: unknown, b: unknown) => JSON.stringify(emptyValue(a) ? null : a) === JSON.stringify(emptyValue(b) ? null : b);

/** 接口写法的默认值（发起时预先填好）：是否写「是 / 否」 */
export function defaultInput(f: FormField): unknown {
  if (emptyValue(f.default)) return undefined;
  if (f.type === "boolean") return f.default ? "是" : "否";
  return f.default;
}

/** 422 FORM_INVALID → {字段名称: 原因} */
export function violationsOf(e: unknown): Record<string, string> | null {
  if (!(e instanceof ApiError) || e.code !== "FORM_INVALID") return null;
  const out: Record<string, string> = {};
  for (const v of (e.details.violations as FormViolation[] | undefined) ?? []) out[v.field] = out[v.field] ? `${out[v.field]}；${v.message}` : v.message;
  return out;
}
