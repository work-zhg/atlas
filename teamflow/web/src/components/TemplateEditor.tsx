"use client";

import { errorText, Rich } from "@atlas/ui";
import { App, Button, Input, Modal, Popconfirm, Segmented, Tag, Tooltip } from "antd";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";

import { t } from "@/i18n";
import {
  addNode,
  addTrack,
  appendToTrack,
  isRoot,
  makeParallel,
  moveStep,
  newRoleKey,
  removeNode,
  removeRole,
  stepOf,
  updateNode,
} from "@/lib/structure";
import { dropNodeRules, formOf } from "@/lib/form";
import type { Issue, ReviewRule, Structure } from "@/lib/types";

import { FlowGraph } from "./FlowGraph";
import { FormEditor } from "./FormEditor";
import { Icon } from "./ui";

export interface EditorProps {
  title: string;
  backHref: string;
  tags?: ReactNode;
  structure: Structure;
  nextVersion: number;
  save: (s: Structure) => Promise<{ errors: Issue[]; warnings: Issue[] }>;
  publish: (note: string) => Promise<void>;
  publishHint: ReactNode;
  roleHint: string;
  onEdit?: () => void;
  takeNewer?: () => Structure | null;
}

export function TemplateEditor(p: EditorProps) {
  const { message } = App.useApp();
  const [s, setS] = useState<Structure>(p.structure);
  const [sel, setSel] = useState<string | undefined>(Object.keys(p.structure.nodes)[0]);
  const [issues, setIssues] = useState<{ errors: Issue[]; warnings: Issue[] } | null>(null);
  const [showIssues, setShowIssues] = useState(false);
  const [saveState, setSaveState] = useState<"saved" | "dirty" | "saving" | "error">("saved");
  const [justSaved, setJustSaved] = useState(false);
  const [saveError, setSaveError] = useState<ReactNode>("");
  const [roles, setRoles] = useState(false);
  const [tab, setTab] = useState<"steps" | "form">("steps");
  const [formSel, setFormSel] = useState<string | undefined>(p.structure.form?.fields?.[0]?.key);
  const [publishing, setPublishing] = useState(false);
  const [note, setNote] = useState("");
  const latest = useRef(s);
  const inflight = useRef(false);
  const saveFn = useRef(p.save);
  saveFn.current = p.save;
  const takeNewer = useRef(p.takeNewer);
  takeNewer.current = p.takeNewer;

  const change = (next: Structure) => {
    setS(next);
    latest.current = next;
    setSaveState("dirty");
    p.onEdit?.();
  };
  const save = useCallback(async (): Promise<{ errors: Issue[]; warnings: Issue[] } | null> => {
    if (inflight.current) return null;
    inflight.current = true;
    const cur = latest.current;
    setSaveState("saving");
    try {
      const r = await saveFn.current(cur);
      setIssues(r);
      setSaveState(latest.current === cur ? "saved" : "dirty");
      setJustSaved(true);
      return r;
    } catch (e) {
      setSaveError(errorText(e));
      setSaveState("error");
      return null;
    } finally {
      inflight.current = false;
    }
  }, []);
  useEffect(() => {
    if (saveState !== "saved") return;
    const next = takeNewer.current?.();
    if (!next) return;
    latest.current = next;
    setS(next);
    setSel((cur) => (cur && next.nodes[cur] ? cur : Object.keys(next.nodes)[0]));
    setIssues(null);
    setShowIssues(false);
    setPublishing(false);
  }, [p.structure, saveState]);
  useEffect(() => {
    if (saveState !== "dirty") return;
    const t = setTimeout(() => void save(), 1000);
    return () => clearTimeout(t);
  }, [s, saveState, save]);
  useEffect(() => {
    if (!justSaved) return;
    const t = setTimeout(() => setJustSaved(false), 3000);
    return () => clearTimeout(t);
  }, [justSaved]);
  useEffect(() => {
    if (saveState === "saved") return;
    const h = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [saveState]);

  const check = async () => {
    const r = await save();
    if (r) setShowIssues(true);
    return r;
  };
  const startPublish = async () => {
    const r = await check();
    if (r) setPublishing(true);
  };
  const doPublish = async () => {
    try {
      await p.publish(note.trim());
      message.success(t("editor.publishedVersion", { version: p.nextVersion }));
      setPublishing(false);
      setNote("");
    } catch (e) {
      message.error(errorText(e));
    }
  };

  const bad = new Set(showIssues ? (issues?.errors ?? []).map((i) => i.node).filter((x): x is string => !!x) : []);
  const goIssue = (i: Issue) => {
    if (i.field === "form") {
      setTab("form");
      if (i.form_field) setFormSel(i.form_field);
    } else if (i.node) {
      setTab("steps");
      setSel(i.node);
    }
  };
  const formIssues = showIssues && issues ? [...issues.errors, ...issues.warnings].filter((i) => i.field === "form") : null;
  const add = (r: [Structure, string]) => {
    change(r[0]);
    if (r[1]) setSel(r[1]);
  };
  const at = sel ? stepOf(s, sel) : s.flow.length - 1;
  const addStep = () => add(addNode(s, at < 0 ? s.flow.length - 1 : at));
  const addParallel = () => {
    const i = at < 0 ? s.flow.length - 1 : at;
    add(s.flow[i]?.type === "parallel" ? addTrack(s, i) : makeParallel(s, i));
  };
  const status = {
    saved: justSaved ? <span className="xs faint">{t("editor.autosaved")}</span> : null,
    dirty: <span className="xs faint">{t("editor.savingSoon")}</span>,
    saving: <span className="xs faint">{t("editor.saving")}</span>,
    error: <Tag color="error">{t("editor.notSaved")}</Tag>,
  }[saveState];
  const problems = (issues?.errors.length ?? 0) + (issues?.warnings.length ?? 0);

  return (
    <div style={{ display: "flex", flexDirection: "column", flex: 1, minWidth: 0, minHeight: 0 }}>
      <div className="edtop">
        <Link className="row" href={p.backHref} title={t("common.back")}>
          <Icon name="left" size={16} />
        </Link>
        <b>{p.title}</b>
        {p.tags}
        {status}
        <span className="sp" />
        <Segmented
          size="small"
          value={tab}
          onChange={(v) => setTab(v as "steps" | "form")}
          options={[
            { value: "steps", label: t("editor.stepsCount", { count: Object.keys(s.nodes).length }) },
            { value: "form", label: t("editor.formCount", { count: formOf(s).fields.length }) },
          ]}
        />
        <span className="sp" />
        <Button size="small" icon={<Icon name="users" size={13} />} onClick={() => setRoles(true)}>
          {t("editor.rolesCount", { count: Object.keys(s.roles).length })}
        </Button>
        <Button size="small" onClick={() => void check()}>
          {t("editor.check", { count: issues && problems ? t("editor.problemCount", { count: problems }) : "" })}
        </Button>
        <Button size="small" type="primary" onClick={() => void startPublish()}>
          {t("editor.publish", { version: p.nextVersion })}
        </Button>
      </div>
      {saveState === "error" && (
        <div className="banner danger" style={{ margin: "10px 18px" }} role="alert">
          <Icon name="alert" size={15} />
          <div className="grow"><Rich>{t.rich("editor.saveFailed", { error: saveError })}</Rich></div>
          <Button size="small" onClick={() => void save()}>
            {t("common.retry")}
          </Button>
        </div>
      )}
      {tab === "form" ? (
        <FormEditor s={s} onChange={change} issues={formIssues} sel={formSel} onSel={setFormSel} />
      ) : (
      <div className="editor">
        <div className="canvas">
          <FlowGraph structure={s} selected={sel} onSelect={setSel} bad={bad} />
          <div className="row" style={{ position: "absolute", left: 18, bottom: 14 }}>
            <Button icon={<Icon name="plus" size={13} />} onClick={addStep}>
              {t("editor.addStep")}
            </Button>
            <Button icon={<Icon name="layers" size={13} />} onClick={addParallel}>
              {t("editor.addParallel")}
            </Button>
          </div>
        </div>
        <div className="inspector">
          {showIssues && issues && (
            <div className="col" style={{ gap: 6, marginBottom: 14 }}>
              {issues.errors.map((issue, i) => (
                <div key={`e${i}`} className="banner danger" style={{ cursor: issue.node || issue.field === "form" ? "pointer" : undefined }} onClick={() => goIssue(issue)}>
                  <Icon name="alert" size={14} />
                  <div className="sm">{issue.message}</div>
                </div>
              ))}
              {issues.warnings.map((w, i) => (
                <div key={`w${i}`} className="banner warn" style={{ cursor: w.node || w.field === "form" ? "pointer" : undefined }} onClick={() => goIssue(w)}>
                  <Icon name="warn" size={14} />
                  <div className="sm">{w.message}</div>
                </div>
              ))}
              {!problems && (
                <div className="banner info">
                  <Icon name="check" size={14} />
                  <div className="sm">{t("editor.noProblems")}</div>
                </div>
              )}
            </div>
          )}
          {sel && s.nodes[sel] ? (
            <Inspector
              key={sel}
              s={s}
              id={sel}
              onChange={change}
              onAppend={(r) => add(r)}
              onRemove={() => {
                change(dropNodeRules(removeNode(s, sel), sel));
                setSel(undefined);
              }}
            />
          ) : (
            <div className="sm muted">{t("editor.pickStep")}</div>
          )}
        </div>
      </div>
      )}
      {roles && <RolesModal s={s} hint={p.roleHint} onChange={change} onClose={() => setRoles(false)} />}
      <Modal open={publishing} title={t("editor.publish", { version: p.nextVersion })} onCancel={() => setPublishing(false)} onOk={() => void doPublish()} okText={t("common.publish")} okButtonProps={{ disabled: !!issues?.errors.length }}>
        {issues?.errors.length ? (
          <div className="banner danger">
            <Icon name="alert" size={15} />
            <div>{t("editor.problems", { count: issues.errors.length })}</div>
          </div>
        ) : (
          <div className="col" style={{ gap: 10 }}>
            {!!issues?.warnings.length && (
              <div className="banner warn">
                <Icon name="warn" size={15} />
                <div>{t("editor.reminders", { count: issues.warnings.length })}</div>
              </div>
            )}
            <div className="sm muted">{p.publishHint}</div>
            <Input value={note} onChange={(e) => setNote(e.target.value)} maxLength={200} placeholder={t("editor.versionNote")} />
          </div>
        )}
      </Modal>
    </div>
  );
}

function RoleChips({ s, value, onChange, multi }: { s: Structure; value: string[]; onChange: (v: string[]) => void; multi: boolean }) {
  return (
    <div className="row" style={{ flexWrap: "wrap", gap: 6 }}>
      {Object.entries(s.roles).map(([k, v]) => {
        const on = value.includes(k);
        return (
          <Tag.CheckableTag
            key={k}
            checked={on}
            onChange={() => onChange(multi ? (on ? value.filter((x) => x !== k) : [...value, k]) : [k])}
            style={{ border: "1px solid var(--line)", padding: "2px 10px" }}
          >
            {v}
          </Tag.CheckableTag>
        );
      })}
      {!Object.keys(s.roles).length && <span className="xs warn-text">{t("editor.addRolesFirst")}</span>}
    </div>
  );
}

function Inspector({
  s,
  id,
  onChange,
  onAppend,
  onRemove,
}: {
  s: Structure;
  id: string;
  onChange: (s: Structure) => void;
  onAppend: (r: [Structure, string]) => void;
  onRemove: () => void;
}) {
  const n = s.nodes[id]!;
  const root = isRoot(s, id);
  const set = (patch: Partial<typeof n>) => onChange(updateNode(s, id, patch));
  const total = Object.keys(s.nodes).length;
  const i = stepOf(s, id);
  const step = s.flow[i];
  const track = step?.type === "parallel" ? step.tracks.findIndex((t) => t.nodes.includes(id)) : -1;
  return (
    <>
      <div className="row" style={{ marginBottom: 12 }}>
        <h2 className="grow ellipsis">{n.name || t("graph.unnamed")}</h2>
        <Button size="small" type="text" disabled={i === 0} onClick={() => onChange(moveStep(s, i, -1))}>
          {t("editor.moveEarlier")}
        </Button>
        <Button size="small" type="text" disabled={i === s.flow.length - 1} onClick={() => onChange(moveStep(s, i, 1))}>
          {t("editor.moveLater")}
        </Button>
        {track >= 0 && (
          <Button size="small" type="text" onClick={() => onAppend(appendToTrack(s, i, track))} title={t("editor.appendNote")}>
            {t("editor.append")}
          </Button>
        )}
        {/* 未保存：编辑器里删局部内容，点保存才生效 */}
        <Popconfirm title={t("editor.confirmDeleteStep")} onConfirm={onRemove} disabled={total <= 1}>
          <Button size="small" type="text" danger disabled={total <= 1} title={total <= 1 ? t("editor.keepOne") : undefined}>
            {t("common.delete")}
          </Button>
        </Popconfirm>
      </div>
      <div className="fld">
        <label className="label">{t("common.name")}</label>
        <Input value={n.name} onChange={(e) => set({ name: e.target.value })} maxLength={32} status={n.name.includes("/") ? "error" : undefined} />
        {n.name.includes("/") && <div className="help warn-text">{t("editor.noSlash")}</div>}
      </div>
      <div className="fld">
        <label className="label">
          <Tooltip title={t("editor.instructionsNote")}>{t("template.instructions")}</Tooltip>
        </label>
        <Input.TextArea value={n.instructions} onChange={(e) => set({ instructions: e.target.value })} autoSize={{ minRows: 4, maxRows: 12 }} maxLength={4000} />
      </div>
      <div className="fld">
        <label className="label">{t("template.whoDoes")}</label>
        <RoleChips s={s} value={n.exec_role ? [n.exec_role] : []} onChange={(v) => set({ exec_role: v[0] ?? "" })} multi={false} />
      </div>
      {!root && (
        <div className="fld">
          <label className="label">
            <Tooltip title={t("editor.admitNote")}>{t("editor.admitReview")}</Tooltip>
          </label>
          <RoleChips
            s={s}
            value={n.admit?.roles ?? []}
            onChange={(v) => set({ admit: v.length ? { roles: v, rule: n.admit?.rule ?? "any" } : null })}
            multi
          />
          {n.admit && <RuleSeg value={n.admit.rule} onChange={(r) => set({ admit: { ...n.admit!, rule: r } })} />}
        </div>
      )}
      <div className="fld">
        <label className="label">
          <Tooltip title={t("editor.exitNote")}>{t("editor.exitReview")}</Tooltip>
        </label>
        <RoleChips s={s} value={n.exit.roles} onChange={(v) => set({ exit: { ...n.exit, roles: v } })} multi />
        <RuleSeg value={n.exit.rule} onChange={(r) => set({ exit: { ...n.exit, rule: r } })} />
      </div>
    </>
  );
}

function RuleSeg({ value, onChange }: { value: ReviewRule; onChange: (r: ReviewRule) => void }) {
  return (
    <div className="row" style={{ marginTop: 8 }}>
      <span className="sm muted">{t("editor.passRule")}</span>
      <Segmented
        size="small"
        value={value}
        onChange={(v) => onChange(v as ReviewRule)}
        options={[
          { value: "any", label: t("rule.any") },
          { value: "all", label: t("rule.all") },
        ]}
      />
    </div>
  );
}

function RolesModal({ s, hint, onChange, onClose }: { s: Structure; hint: string; onChange: (s: Structure) => void; onClose: () => void }) {
  const [name, setName] = useState("");
  const used = (k: string) =>
    Object.values(s.nodes).some((n) => n.exec_role === k || n.admit?.roles.includes(k) || n.exit.roles.includes(k));
  const add = () => {
    const v = name.trim();
    if (!v || Object.values(s.roles).includes(v)) return;
    onChange({ ...s, roles: { ...s.roles, [newRoleKey(s)]: v } });
    setName("");
  };
  return (
    <Modal open title={t("editor.roles")} onCancel={onClose} footer={<Button onClick={onClose}>{t("text.done")}</Button>}>
      <div className="sm muted" style={{ marginBottom: 10 }}>
        {t("editor.rolesNote", { hint })}
      </div>
      <div className="col" style={{ gap: 6 }}>
        {Object.entries(s.roles).map(([k, v]) => (
          <div key={k} className="row">
            <Input
              value={v}
              maxLength={32}
              onChange={(e) => onChange({ ...s, roles: { ...s.roles, [k]: e.target.value } })}
              style={{ flex: 1 }}
            />
            {/* 未保存：编辑器里删局部内容，点保存才生效 */}
            <Popconfirm
              title={t("editor.confirmDeleteRole", { name: v })}
              description={used(k) ? t("editor.deleteRoleEffect") : undefined}
              onConfirm={() => onChange(removeRole(s, k))}
            >
              <Button type="text" icon={<Icon name="trash" size={14} />} />
            </Popconfirm>
          </div>
        ))}
        <div className="row" style={{ marginTop: 6 }}>
          <Input value={name} onChange={(e) => setName(e.target.value)} onPressEnter={add} maxLength={32} placeholder={t("editor.newRoleHint")} />
          <Button onClick={add} disabled={!name.trim()}>
            {t("common.add")}
          </Button>
        </div>
      </div>
    </Modal>
  );
}
