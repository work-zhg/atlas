"use client";

/**
 * 编排器的「表单」页签：左边字段列表和添加字段，中间预览 / 规则 / JSON，右边字段设置。
 *
 * ★ 表单 = 字段 + 规则。字段只管取值；哪一步必填、哪一步能改都在「规则」里按阶段配，步骤页签不配表单。
 * ★ 和步骤一起自动保存进草稿、一起发布；问题由后端校验（「检查」），点问题跳到对应字段。
 */
import { Button, Checkbox, Input, InputNumber, Popconfirm, Segmented, Select } from "antd";
import { useEffect, useState } from "react";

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
  ruleOf,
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
  /** 「检查」出来的表单问题（只在点过检查后给） */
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
  const stageName = (st: FormStage) => (st.stage === "start" ? "发起" : (s.nodes[st.node]?.name ?? st.node));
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
          <b>字段</b>
          <span className="xs faint">{form.fields.length} 个 · 从上到下即表单顺序</span>
        </div>
        {form.fields.map((f, i) => (
          <div key={f.key} className={`fi ${sel === f.key ? "on" : ""} ${bad.has(f.key) ? "bad" : ""}`} onClick={() => onSel(f.key)}>
            <span className="ty">
              <FieldIcon type={f.type} />
            </span>
            <div className="grow">
              <div className="ellipsis sm" style={{ fontWeight: 600 }}>
                {f.label || <span className="faint">（没有名称）</span>}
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
        {!form.fields.length && <div className="sm muted" style={{ padding: "6px 18px" }}>还没有字段，从下面选一种类型加进来</div>}
        <div className="fe-lh" style={{ marginTop: 10, borderTop: "1px solid var(--tf-line-soft)", paddingTop: 14 }}>
          <b className="sm">添加字段</b>
          <span className="xs faint">加在选中字段下面</span>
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
              { value: "preview", label: "预览" },
              { value: "rules", label: `规则（${form.rules.length}）` },
              { value: "json", label: "JSON" },
            ]}
          />
          <span className="sp" />
          {mode === "preview" && (
            <>
              <span className="sm muted">按这一步看：</span>
              <Select
                size="small"
                style={{ width: 180 }}
                value={pv}
                onChange={setPv}
                options={stages.map((st) => ({
                  value: stageKey(st),
                  label: st.stage === "start" ? "发起流程时" : `${no[st.node] ?? ""}. ${stageName(st)}`,
                }))}
              />
            </>
          )}
          {mode === "rules" && <span className="sm muted">按阶段配；存在表单 JSON 的 rules 里</span>}
        </div>
        {mode === "preview" && (
          <Preview form={form} st={stages.find((x) => stageKey(x) === pv) ?? START} stageName={stageName} sel={sel} onSel={onSel} />
        )}
        {mode === "rules" && <Rules form={form} stages={stages} stageName={stageName} no={no} onChange={set} />}
        {mode === "json" && <JsonView form={form} onApply={set} />}
      </div>

      <div className="inspector">
        {!!issues?.length && (
          <div className="col" style={{ gap: 6, marginBottom: 14 }}>
            {issues.map((e, i) => (
              <div
                key={i}
                className={`banner ${e.level === "error" ? "danger" : "warn"}`}
                style={{ cursor: e.form_field ? "pointer" : undefined }}
                onClick={() => e.form_field && onSel(e.form_field)}
              >
                <Icon name={e.level === "error" ? "alert" : "warn"} size={14} />
                <div className="sm">{e.message}</div>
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
          <div className="sm muted">点左边的字段来编辑；用左下角的按钮加字段。表单是空的，流程页就不显示表单，发起时只填标题。</div>
        )}
      </div>
    </div>
  );
}

function Preview({
  form,
  st,
  stageName,
  sel,
  onSel,
}: {
  form: FormDef;
  st: FormStage;
  stageName: (st: FormStage) => string;
  sel?: string;
  onSel: (k: string) => void;
}) {
  const req = form.fields.filter((f) => isRequired(form, f.key, st)).length;
  const ed = ruleOf(form, "editable", st);
  return (
    <div className="pv">
      <div className="pv-h">
        <b>流程表单</b>
        <span className="xs faint">
          · {st.stage === "start" ? "发起流程时" : `「${stageName(st)}」进行中`}：要填 {req} 项（标 <span className="danger-text">*</span>）
          {ed ? `，只能改 ${ed.fields.length} 项（其余变灰）` : "，字段都能改"}
        </span>
      </div>
      {form.fields.map((f) => (
        <div key={f.key} className={`pf ${sel === f.key ? "on" : ""} ${canEdit(form, f.key, st) ? "" : "ro"}`} onClick={() => onSel(f.key)}>
          <div className="flabel">
            {isRequired(form, f.key, st) && <span className="star">*</span>}
            {f.label || <span className="faint">（没有名称）</span>}
            {!canEdit(form, f.key, st) && <span className="rtag">这一步不能改</span>}
          </div>
          <div style={{ pointerEvents: "none" }}>
            <FieldInput field={f} value={f.type === "boolean" && f.default !== undefined ? (f.default ? "是" : "否") : (f.default ?? null)} disabled />
          </div>
          {f.help && <div className="fhelp">{f.help}</div>}
        </div>
      ))}
      {!form.fields.length && (
        <div className="sm muted" style={{ padding: "30px 0", textAlign: "center" }}>
          表单是空的：流程页不显示表单，发起时只填标题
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
      <div className="banner info" style={{ marginBottom: 12 }}>
        <Icon name="shield" size={14} />
        <div className="sm">
          规则按阶段配，人和数字员工改表单都按它查。现在有两种：<span className="rk req">必填</span>提交时校验；<span className="rk edit">可改</span>
          限定这一步能改哪些字段。以后加新的规则类型，在「+ 添加规则」里多一种可选。
        </div>
      </div>
      {stages.map((st) => {
        const rules = form.rules.filter((r) => stageKey(r) === stageKey(st));
        const free = Object.keys(RULE_TYPES).filter((t) => !rules.some((r) => r.type === t));
        return (
          <div key={stageKey(st)} className="card stagecard">
            <div className="sh">
              <span className="stepno">{st.stage === "start" ? "起" : (no[st.node] ?? "·")}</span>
              <b>{stageName(st)}</b>
              <span className="sp" />
              {!!free.length && (
                <Select
                  size="small"
                  style={{ width: 130 }}
                  placeholder="+ 添加规则"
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
                没有规则：这个阶段不查表单，字段都能改
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function RuleRow({ form, rule, onChange }: { form: FormDef; rule: FormRule; onChange: (f: FormDef) => void }) {
  const t = RULE_TYPES[rule.type];
  const used = form.fields.filter((f) => rule.fields.includes(f.key));
  const others = form.fields.filter((f) => !rule.fields.includes(f.key) && !(rule.type === "required" && rule.stage === "start" && f.type === "file"));
  return (
    <div className="rule">
      <div className="row">
        <span className={`rk ${t?.tone ?? ""}`}>{t?.name ?? rule.type}</span>
        <span className="xs muted grow">{t ? t.desc(rule) : "不认识的规则类型：发布时会报错"}</span>
        <Popconfirm title="删除这条规则？" onConfirm={() => onChange(removeRule(form, rule))}>
          <Button size="small" type="text" icon={<Icon name="trash" size={13} />} />
        </Popconfirm>
      </div>
      <div className="row" style={{ flexWrap: "wrap", gap: 0, marginTop: 2 }}>
        {used.map((f) => (
          <span key={f.key} className="inchip">
            <FieldIcon type={f.type} size={12} />
            {f.label}
            <a title="去掉" onClick={() => onChange(setRuleFields(form, rule, rule.fields.filter((k) => k !== f.key)))}>
              <Icon name="x" size={11} />
            </a>
          </span>
        ))}
        {!used.length && <span className="xs warn-text" style={{ margin: "4px 8px 0 0" }}>还没有字段</span>}
        {!!others.length && (
          <Select
            size="small"
            style={{ width: 150, marginTop: 4 }}
            placeholder="+ 加字段"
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
  // 别处改了表单、这里没在改：跟着更新
  useEffect(() => {
    if (!dirty) setDraft(text);
  }, [text, dirty]);
  const apply = () => {
    try {
      const raw = JSON.parse(draft) as Partial<FormDef>;
      if (!raw || !Array.isArray(raw.fields)) throw new Error("最外层要是 { \"fields\": [ … ], \"rules\": [ … ] }");
      onApply({ fields: raw.fields, rules: Array.isArray(raw.rules) ? raw.rules : [] });
      setDirty(false);
      setErr("");
    } catch (e) {
      setErr(`应用不了：${e instanceof Error ? e.message : String(e)}`);
    }
  };
  return (
    <div className="jsonbox">
      <div className="row" style={{ marginBottom: 10 }}>
        <span className="sm muted">表单定义 = 模板结构里的 form。整段复制粘贴到别的模板，就能复用一份表单；字段、规则的问题在「检查」里看。</span>
        <span className="sp" />
        <Button size="small" icon={<Icon name="copy" size={13} />} onClick={() => void navigator.clipboard?.writeText(draft)}>
          复制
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
          撤销修改
        </Button>
        <Button size="small" type="primary" disabled={!dirty} onClick={apply}>
          应用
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
  const num = (k: "max_length" | "min" | "max", placeholder = "不限") => (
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
        <Popconfirm title={`删除字段「${f.label}」？`} description={used.length ? "规则里用到它的地方会一起去掉" : undefined} onConfirm={onRemove}>
          <Button size="small" type="text" danger icon={<Icon name="trash" size={13} />}>
            删除字段
          </Button>
        </Popconfirm>
      </div>
      <div className="fld">
        <label className="label">名称</label>
        <Input value={f.label} maxLength={32} placeholder="例如：优先级" onChange={(e) => patch({ label: e.target.value })} />
        <div className="help">表单内唯一。接口、数字员工的工具、确认卡片都按名称认字段</div>
      </div>
      <div className="fld">
        <label className="label">标识</label>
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
        <div className="help">值按标识存，规则里也写它。小写字母开头，可用数字、下划线；发布后别改</div>
      </div>
      <div className="fld">
        <label className="label">类型</label>
        <Select
          style={{ width: "100%" }}
          value={f.type}
          onChange={(t: FieldType) => onChange(changeType(form, f.key, t))}
          options={(Object.keys(FIELD_TYPES) as FieldType[]).map((t) => ({ value: t, label: FIELD_TYPES[t].name }))}
        />
        <div className="help">换类型会清掉选项、单位这类专有设置</div>
      </div>
      <div className="fld">
        <label className="label">填写说明</label>
        <Input value={f.help ?? ""} placeholder="显示在输入框下面（可选）" onChange={(e) => patch({ help: e.target.value || undefined })} />
      </div>

      {(f.type === "text" || f.type === "textarea") && (
        <div className="fld">
          <label className="label">最多字数</label>
          {num("max_length", f.type === "text" ? "100" : "2000")}
        </div>
      )}
      {f.type === "text" && (
        <div className="fld">
          <label className="label">默认值</label>
          <Input value={(f.default as string) ?? ""} placeholder="不预填" onChange={(e) => patch({ default: e.target.value || undefined })} />
        </div>
      )}
      {f.type === "number" && (
        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: "0 10px" }}>
          <div className="fld">
            <label className="label">单位</label>
            <Input value={f.unit ?? ""} placeholder="如 人天、元" onChange={(e) => patch({ unit: e.target.value })} />
          </div>
          <div className="fld">
            <label className="label">小数位</label>
            <Select
              style={{ width: "100%" }}
              value={f.precision ?? 0}
              onChange={(v: number) => patch({ precision: v })}
              options={[0, 1, 2].map((p) => ({ value: p, label: p ? `${p} 位` : "整数" }))}
            />
          </div>
          <div className="fld">
            <label className="label">最小值</label>
            {num("min")}
          </div>
          <div className="fld">
            <label className="label">最大值</label>
            {num("max")}
          </div>
          <div className="fld" style={{ gridColumn: "1 / -1" }}>
            <label className="label">默认值</label>
            <InputNumber style={{ width: "100%" }} value={(f.default as number) ?? null} placeholder="不预填" onChange={(v) => patch({ default: v ?? undefined })} />
          </div>
        </div>
      )}
      {(f.type === "select" || f.type === "multiselect") && (
        <Options f={f} onChange={(options, d) => patch({ options, ...(d !== undefined ? { default: d } : {}) })} />
      )}
      {f.type === "select" && (
        <div className="fld">
          <label className="label">默认值</label>
          <Select
            style={{ width: "100%" }}
            allowClear
            placeholder="不预选"
            value={(f.default as string) ?? undefined}
            onChange={(v) => patch({ default: v ?? undefined })}
            options={(f.options ?? []).filter(Boolean).map((o) => ({ value: o, label: o }))}
          />
        </div>
      )}
      {f.type === "boolean" && (
        <div className="fld">
          <label className="label">默认值</label>
          <Select
            style={{ width: "100%" }}
            value={f.default === undefined ? "" : f.default ? "yes" : "no"}
            onChange={(v) => patch({ default: v === "" ? undefined : v === "yes" })}
            options={[
              { value: "", label: "不预选（必填时必须明确选）" },
              { value: "yes", label: "是" },
              { value: "no", label: "否" },
            ]}
          />
        </div>
      )}
      {(f.type === "member" || f.type === "file") && (
        <div className="fld">
          <label className="label">可选</label>
          <Checkbox checked={!!f.multiple} onChange={(e) => patch({ multiple: e.target.checked })}>
            {f.type === "member" ? "可以选多个人" : "可以选多个文件"}
          </Checkbox>
          <div className="help">{f.type === "member" ? "候选人是这个团队的成员" : "从这条流程的文件里选，值是文件路径"}</div>
        </div>
      )}

      <div className="divider" />
      <label className="label">
        <Icon name="shield" size={14} />
        规则里用到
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
        <div className="sm muted">没有规则用到它：哪一步都不必填，什么时候都能改</div>
      )}
      <div className="help">
        必填、可改都在<a onClick={onRules}>「规则」</a>里按阶段配。{f.type === "file" && "文件字段不能发起时必填：那时流程里还没有文件。"}
      </div>
    </>
  );
}

function Options({ f, onChange }: { f: FormField; onChange: (options: string[], dflt?: string | undefined) => void }) {
  const opts = f.options ?? [];
  return (
    <div className="fld">
      <label className="label">选项</label>
      {opts.map((o, i) => (
        <div key={i} className="optrow">
          <Input
            size="small"
            value={o}
            onChange={(e) => {
              const next = [...opts];
              next[i] = e.target.value;
              // 改了默认值那个选项的文字：默认值跟着改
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
          while (opts.includes(`选项 ${n}`)) n++;
          onChange([...opts, `选项 ${n}`]);
        }}
      >
        + 添加选项
      </a>
      <div className="help">选项只存文字；改了文字，已经在跑的流程不受影响（它们用发起时的版本）</div>
    </div>
  );
}
