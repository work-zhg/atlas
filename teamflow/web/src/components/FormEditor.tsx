"use client";

import { Button, Checkbox, Input, InputNumber, Popconfirm, Segmented, Select } from "antd";
import { useEffect, useState } from "react";

import { t } from "@/i18n";
import {
  addRule,
  canEdit,
  changeType,
  FIELD_TYPES,
  formOf,
  isRequired,
  moveField,
  newField,
  removeField,
  removeRule,
  requiredSummary,
  RULE_TYPES,
  setRuleFields,
  START,
  atNode,
  stageKey,
  updateField,
  withForm,
} from "@/lib/form";
import { nodeIds, stepNos } from "@/lib/structure";
import type { FieldType, FormDef, FormField, FormRule, FormStage, Issue, Structure } from "@/lib/types";

import { FieldIcon, FieldInput } from "./FormFields";
import { Icon } from "./ui";

type Mode = "preview" | "rules" | "json";

export function FormEditor({
  s,
  onChange,
  issues,
  sel,
  onSel,
}: {
  s: Structure;
  onChange: (s: Structure) => void;
  issues: Issue[] | null;
  sel?: string;
  onSel: (key?: string) => void;
}) {
  const form = formOf(s);
  const [mode, setMode] = useState<Mode>("preview");
  const [pv, setPv] = useState<string>("start");
  const set = (next: FormDef) => onChange(withForm(s, next));
  const no = stepNos(s);
  const stages: FormStage[] = [START, ...nodeIds(s).map(atNode)];
  const stageName = (st: FormStage) => (st.stage === "start" ? t("form.stageStart") : (s.nodes[st.node]?.name ?? st.node));
  const field = form.fields.find((f) => f.key === sel);
  const bad = new Set((issues ?? []).filter((i) => i.level === "error").map((i) => i.form_field));

  const add = (type: FieldType) => {
    const f = newField(form, type);
    const i = form.fields.findIndex((x) => x.key === sel);
    const fields = [...form.fields];
    fields.splice(i < 0 ? fields.length : i + 1, 0, f);
    set({ ...form, fields });
    onSel(f.key);
  };

  return (
    <div className="fe">
      <div className="fe-left">
        <div className="fe-lh">
          <b>{t("form.fields")}</b>
          <span className="xs faint">{form.fields.length}</span>
        </div>
        {form.fields.map((f, i) => (
          <div key={f.key} className={`fi ${sel === f.key ? "on" : ""} ${bad.has(f.key) ? "bad" : ""}`} onClick={() => onSel(f.key)}>
            <span className="ty">
              <FieldIcon type={f.type} />
            </span>
            <div className="grow">
              <div className="ellipsis sm" style={{ fontWeight: 600 }}>
                {f.label || <span className="faint">{t("form.noName")}</span>}
              </div>
              <div className="xs faint ellipsis">
                {FIELD_TYPES[f.type]?.name ?? f.type} · {requiredSummary(form, f.key, stageName)}
              </div>
            </div>
            <span className="mv" onClick={(e) => e.stopPropagation()}>
              <Button size="small" type="text" disabled={i === 0} icon={<Icon name="up" size={13} />} onClick={() => set(moveField(form, f.key, -1))} />
              <Button
                size="small"
                type="text"
                disabled={i === form.fields.length - 1}
                icon={<Icon name="down" size={13} />}
                onClick={() => set(moveField(form, f.key, 1))}
              />
            </span>
          </div>
        ))}
        {!form.fields.length && <div className="sm muted" style={{ padding: "6px 18px" }}>{t("form.noFields")}</div>}
        <div className="fe-lh" style={{ marginTop: 10, borderTop: "1px solid var(--tf-line-soft)", paddingTop: 14 }}>
          <b className="sm">{t("form.addField")}</b>
        </div>
        <div className="palette">
          {(Object.keys(FIELD_TYPES) as FieldType[]).map((t) => (
            <button key={t} type="button" title={FIELD_TYPES[t].fit} onClick={() => add(t)}>
              <FieldIcon type={t} />
              {FIELD_TYPES[t].name}
            </button>
          ))}
        </div>
      </div>

      <div className="fe-center">
        <div className="fe-ctop">
          <Segmented
            size="small"
            value={mode}
            onChange={(v) => setMode(v as Mode)}
            options={[
              { value: "preview", label: t("common.preview") },
              { value: "rules", label: t("form.rulesCount", { count: form.rules.length }) },
              { value: "json", label: "JSON" },
            ]}
          />
          <span className="sp" />
          {mode === "preview" && (
            <>
              <Select
                size="small"
                style={{ width: 180 }}
                value={pv}
                onChange={setPv}
                options={stages.map((st) => ({
                  value: stageKey(st),
                  label: st.stage === "start" ? t("form.whenStarting") : `${no[st.node] ?? ""}. ${stageName(st)}`,
                }))}
              />
            </>
          )}
        </div>
        {mode === "preview" && (
          <Preview form={form} st={stages.find((x) => stageKey(x) === pv) ?? START} sel={sel} onSel={onSel} />
        )}
        {mode === "rules" && <Rules form={form} stages={stages} stageName={stageName} no={no} onChange={set} />}
        {mode === "json" && <JsonView form={form} onApply={set} />}
      </div>

      <div className="inspector">
        {!!issues?.length && (
          <div className="col" style={{ gap: 6, marginBottom: 14 }}>
            {issues.map((issue, i) => (
              <div
                key={i}
                className={`banner ${issue.level === "error" ? "danger" : "warn"}`}
                style={{ cursor: issue.form_field ? "pointer" : undefined }}
                onClick={() => issue.form_field && onSel(issue.form_field)}
              >
                <Icon name={issue.level === "error" ? "alert" : "warn"} size={14} />
                <div className="sm">{issue.message}</div>
              </div>
            ))}
          </div>
        )}
        {field ? (
          <FieldInspector
            key={field.key}
            form={form}
            f={field}
            stageName={stageName}
            onChange={set}
            onRename={(k) => onSel(k)}
            onRemove={() => {
              set(removeField(form, field.key));
              onSel(undefined);
            }}
            onRules={() => setMode("rules")}
          />
        ) : (
          <div className="sm muted">{t("form.chooseField")}</div>
        )}
      </div>
    </div>
  );
}

function Preview({ form, st, sel, onSel }: { form: FormDef; st: FormStage; sel?: string; onSel: (k: string) => void }) {
  return (
    <div className="pv">
      {form.fields.map((f) => (
        <div key={f.key} className={`pf ${sel === f.key ? "on" : ""} ${canEdit(form, f.key, st) ? "" : "ro"}`} onClick={() => onSel(f.key)}>
          <div className="flabel">
            {isRequired(form, f.key, st) && <span className="star">*</span>}
            {f.label || <span className="faint">{t("form.noName")}</span>}
            {!canEdit(form, f.key, st) && <span className="rtag">{t("form.cantEdit")}</span>}
          </div>
          <div style={{ pointerEvents: "none" }}>
            <FieldInput field={f} value={f.type === "boolean" && f.default !== undefined ? (f.default ? t("form.yes") : t("form.no")) : (f.default ?? null)} disabled />
          </div>
          {f.help && <div className="fhelp">{f.help}</div>}
        </div>
      ))}
      {!form.fields.length && (
        <div className="sm muted" style={{ padding: "30px 0", textAlign: "center" }}>
          {t("form.noFields")}
        </div>
      )}
    </div>
  );
}

function Rules({
  form,
  stages,
  stageName,
  no,
  onChange,
}: {
  form: FormDef;
  stages: FormStage[];
  stageName: (st: FormStage) => string;
  no: Record<string, number>;
  onChange: (f: FormDef) => void;
}) {
  return (
    <div className="rulesv">
      {stages.map((st) => {
        const rules = form.rules.filter((r) => stageKey(r) === stageKey(st));
        const free = Object.keys(RULE_TYPES).filter((t) => !rules.some((r) => r.type === t));
        return (
          <div key={stageKey(st)} className="card stagecard">
            <div className="sh">
              <span className="stepno">{st.stage === "start" ? t("form.startMark") : (no[st.node] ?? "·")}</span>
              <b>{stageName(st)}</b>
              <span className="sp" />
              {!!free.length && (
                <Select
                  size="small"
                  style={{ width: 130 }}
                  placeholder={t("form.addRule")}
                  value={null}
                  onChange={(t: string) => onChange(addRule(form, t, st))}
                  options={free.map((t) => ({ value: t, label: RULE_TYPES[t]!.name }))}
                />
              )}
            </div>
            {rules.length ? (
              rules.map((r) => <RuleRow key={r.type} form={form} rule={r} onChange={onChange} />)
            ) : (
              <div className="sm faint" style={{ padding: "2px 0 4px" }}>
                {t("form.noRules")}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function RuleRow({ form, rule, onChange }: { form: FormDef; rule: FormRule; onChange: (f: FormDef) => void }) {
  const one = RULE_TYPES[rule.type];
  const used = form.fields.filter((f) => rule.fields.includes(f.key));
  const others = form.fields.filter((f) => !rule.fields.includes(f.key) && !(rule.type === "required" && rule.stage === "start" && f.type === "file"));
  return (
    <div className="rule">
      <div className="row">
        <span className={`rk ${one?.tone ?? ""}`} title={one?.desc(rule)}>
          {one?.name ?? rule.type}
        </span>
        <span className="grow">{!one && <span className="xs warn-text">{t("form.unknownRule")}</span>}</span>
        {/* 未保存：编辑器里删局部内容，点保存才生效 */}
        <Popconfirm title={t("form.confirmDeleteRule")} onConfirm={() => onChange(removeRule(form, rule))}>
          <Button size="small" type="text" icon={<Icon name="trash" size={13} />} />
        </Popconfirm>
      </div>
      <div className="row" style={{ flexWrap: "wrap", gap: 0, marginTop: 2 }}>
        {used.map((f) => (
          <span key={f.key} className="inchip">
            <FieldIcon type={f.type} size={12} />
            {f.label}
            <a title={t("form.removeItem")} onClick={() => onChange(setRuleFields(form, rule, rule.fields.filter((k) => k !== f.key)))}>
              <Icon name="x" size={11} />
            </a>
          </span>
        ))}
        {!used.length && <span className="xs warn-text" style={{ margin: "4px 8px 0 0" }}>{t("form.noFields")}</span>}
        {!!others.length && (
          <Select
            size="small"
            style={{ width: 150, marginTop: 4 }}
            placeholder={t("form.addFieldShort")}
            value={null}
            showSearch
            optionFilterProp="label"
            onChange={(k: string) => onChange(setRuleFields(form, rule, [...rule.fields, k]))}
            options={others.map((f) => ({ value: f.key, label: f.label }))}
          />
        )}
      </div>
    </div>
  );
}

function JsonView({ form, onApply }: { form: FormDef; onApply: (f: FormDef) => void }) {
  const text = JSON.stringify(form, null, 2);
  const [draft, setDraft] = useState(text);
  const [dirty, setDirty] = useState(false);
  const [err, setErr] = useState("");
  useEffect(() => {
    if (!dirty) setDraft(text);
  }, [text, dirty]);
  const apply = () => {
    try {
      const raw = JSON.parse(draft) as Partial<FormDef>;
      if (!raw || !Array.isArray(raw.fields)) throw new Error(t("form.badShape"));
      onApply({ fields: raw.fields, rules: Array.isArray(raw.rules) ? raw.rules : [] });
      setDirty(false);
      setErr("");
    } catch (e) {
      setErr(t("form.cantApply", { message: e instanceof Error ? e.message : String(e) }));
    }
  };
  return (
    <div className="jsonbox">
      <div className="row" style={{ marginBottom: 10 }}>
        <span className="sp" />
        <Button size="small" icon={<Icon name="copy" size={13} />} onClick={() => void navigator.clipboard?.writeText(draft)}>
          {t("common.copy")}
        </Button>
        <Button
          size="small"
          disabled={!dirty}
          onClick={() => {
            setDraft(text);
            setDirty(false);
            setErr("");
          }}
        >
          {t("form.undo")}
        </Button>
        <Button size="small" type="primary" disabled={!dirty} onClick={apply}>
          {t("common.app")}
        </Button>
      </div>
      {err && (
        <div className="banner danger" style={{ marginBottom: 10 }}>
          <Icon name="alert" size={14} />
          <div className="sm">{err}</div>
        </div>
      )}
      <Input.TextArea
        className="json"
        value={draft}
        spellCheck={false}
        autoSize={{ minRows: 24 }}
        onChange={(e) => {
          setDraft(e.target.value);
          setDirty(true);
        }}
      />
    </div>
  );
}

function FieldInspector({
  form,
  f,
  stageName,
  onChange,
  onRename,
  onRemove,
  onRules,
}: {
  form: FormDef;
  f: FormField;
  stageName: (st: FormStage) => string;
  onChange: (f: FormDef) => void;
  onRename: (key: string) => void;
  onRemove: () => void;
  onRules: () => void;
}) {
  const [key, setKey] = useState(f.key);
  const patch = (p: Partial<FormField>) => onChange(updateField(form, f.key, p));
  const used = form.rules.filter((r) => r.fields.includes(f.key));
  const num = (k: "max_length" | "min" | "max", placeholder = t("common.unlimited")) => (
    <InputNumber style={{ width: "100%" }} value={f[k] ?? null} placeholder={placeholder} onChange={(v) => patch({ [k]: v ?? (k === "max_length" ? undefined : null) })} />
  );
  return (
    <>
      <div className="row" style={{ marginBottom: 14 }}>
        <span className="ty">
          <FieldIcon type={f.type} size={15} />
        </span>
        <b>{FIELD_TYPES[f.type]?.name ?? f.type}</b>
        <span className="sp" />
        {/* 未保存：编辑器里删局部内容，点保存才生效 */}
        <Popconfirm title={t("form.confirmDeleteField", { label: f.label })} description={used.length ? t("form.deleteFieldEffect") : undefined} onConfirm={onRemove}>
          <Button size="small" type="text" danger icon={<Icon name="trash" size={13} />}>
            {t("form.deleteField")}
          </Button>
        </Popconfirm>
      </div>
      <div className="fld">
        <label className="label">{t("common.name")}</label>
        <Input value={f.label} maxLength={32} placeholder={t("form.labelExample")} onChange={(e) => patch({ label: e.target.value })} />
      </div>
      <div className="fld">
        <label className="label">{t("form.identifier")}</label>
        <Input
          className="mono"
          value={key}
          maxLength={32}
          onChange={(e) => setKey(e.target.value)}
          onBlur={() => {
            const k = key.trim();
            if (!k || k === f.key) return setKey(f.key);
            if (form.fields.some((x) => x.key === k)) return setKey(f.key);
            onChange(updateField(form, f.key, { key: k }));
            onRename(k);
          }}
        />
      </div>
      <div className="fld">
        <label className="label">{t("common.type")}</label>
        <Select
          style={{ width: "100%" }}
          value={f.type}
          onChange={(t: FieldType) => onChange(changeType(form, f.key, t))}
          options={(Object.keys(FIELD_TYPES) as FieldType[]).map((t) => ({ value: t, label: FIELD_TYPES[t].name }))}
        />
      </div>
      <div className="fld">
        <label className="label">{t("form.help")}</label>
        <Input value={f.help ?? ""} placeholder={t("form.optional")} onChange={(e) => patch({ help: e.target.value || undefined })} />
      </div>

      {(f.type === "text" || f.type === "textarea") && (
        <div className="fld">
          <label className="label">{t("form.maxLength")}</label>
          {num("max_length", f.type === "text" ? "100" : "2000")}
        </div>
      )}
      {f.type === "text" && (
        <div className="fld">
          <label className="label">{t("common.defaultValue")}</label>
          <Input value={(f.default as string) ?? ""} placeholder={t("form.noDefault")} onChange={(e) => patch({ default: e.target.value || undefined })} />
        </div>
      )}
      {f.type === "number" && (
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0 10px" }}>
          <div className="fld">
            <label className="label">{t("form.unit")}</label>
            <Input value={f.unit ?? ""} placeholder={t("form.unitExample")} onChange={(e) => patch({ unit: e.target.value })} />
          </div>
          <div className="fld">
            <label className="label">{t("form.decimals")}</label>
            <Select
              style={{ width: "100%" }}
              value={f.precision ?? 0}
              onChange={(v: number) => patch({ precision: v })}
              options={[0, 1, 2].map((p) => ({ value: p, label: p ? t("form.decimalCount", { count: p }) : t("form.integer") }))}
            />
          </div>
          <div className="fld">
            <label className="label">{t("form.min")}</label>
            {num("min")}
          </div>
          <div className="fld">
            <label className="label">{t("form.max")}</label>
            {num("max")}
          </div>
          <div className="fld" style={{ gridColumn: "1 / -1" }}>
            <label className="label">{t("common.defaultValue")}</label>
            <InputNumber style={{ width: "100%" }} value={(f.default as number) ?? null} placeholder={t("form.noDefault")} onChange={(v) => patch({ default: v ?? undefined })} />
          </div>
        </div>
      )}
      {(f.type === "select" || f.type === "multiselect") && (
        <Options f={f} onChange={(options, d) => patch({ options, ...(d !== undefined ? { default: d } : {}) })} />
      )}
      {f.type === "select" && (
        <div className="fld">
          <label className="label">{t("common.defaultValue")}</label>
          <Select
            style={{ width: "100%" }}
            allowClear
            placeholder={t("form.noDefaultOption")}
            value={(f.default as string) ?? undefined}
            onChange={(v) => patch({ default: v ?? undefined })}
            options={(f.options ?? []).filter(Boolean).map((o) => ({ value: o, label: o }))}
          />
        </div>
      )}
      {f.type === "boolean" && (
        <div className="fld">
          <label className="label">{t("common.defaultValue")}</label>
          <Select
            style={{ width: "100%" }}
            value={f.default === undefined ? "" : f.default ? "yes" : "no"}
            onChange={(v) => patch({ default: v === "" ? undefined : v === "yes" })}
            options={[
              { value: "", label: t("form.noDefaultOption") },
              { value: "yes", label: t("form.yes") },
              { value: "no", label: t("form.no") },
            ]}
          />
        </div>
      )}
      {(f.type === "member" || f.type === "file") && (
        <div className="fld">
          <label className="label">{t("form.optional")}</label>
          <Checkbox checked={!!f.multiple} onChange={(e) => patch({ multiple: e.target.checked })}>
            {f.type === "member" ? t("form.multiPeople") : t("form.multiFiles")}
          </Checkbox>
        </div>
      )}

      <div className="divider" />
      <label className="label" style={{ display: "flex", alignItems: "center", gap: 6 }}>
        <Icon name="shield" size={14} />
        {t("form.usedInRules")}
        <span className="sp" />
        <a className="xs" style={{ fontWeight: 400 }} onClick={onRules}>
          {t("form.goSet")}
        </a>
      </label>
      {used.length ? (
        <div>
          {used.map((r) => (
            <span key={`${r.type}-${stageKey(r)}`} className="inchip">
              <span className={`rk ${RULE_TYPES[r.type]?.tone ?? ""}`}>{RULE_TYPES[r.type]?.name ?? r.type}</span>
              {stageName(r)}
            </span>
          ))}
        </div>
      ) : (
        <div className="sm muted">{t("form.none")}</div>
      )}
    </>
  );
}

function Options({ f, onChange }: { f: FormField; onChange: (options: string[], dflt?: string | undefined) => void }) {
  const opts = f.options ?? [];
  return (
    <div className="fld">
      <label className="label">{t("form.options")}</label>
      {opts.map((o, i) => (
        <div key={i} className="optrow">
          <Input
            size="small"
            value={o}
            onChange={(e) => {
              const next = [...opts];
              next[i] = e.target.value;
              onChange(next, f.default === o ? e.target.value : undefined);
            }}
          />
          <Button
            size="small"
            type="text"
            disabled={i === 0}
            icon={<Icon name="up" size={12} />}
            onClick={() => {
              const next = [...opts];
              [next[i - 1], next[i]] = [next[i]!, next[i - 1]!];
              onChange(next);
            }}
          />
          <Button size="small" type="text" icon={<Icon name="x" size={12} />} onClick={() => onChange(opts.filter((_, j) => j !== i), f.default === o ? "" : undefined)} />
        </div>
      ))}
      <a
        className="sm"
        onClick={() => {
          let n = opts.length + 1;
          while (opts.includes(t("form.optionN", { number: n }))) n++;
          onChange([...opts, t("form.optionN", { number: n })]);
        }}
      >
        {t("form.addOption")}
      </a>
    </div>
  );
}
