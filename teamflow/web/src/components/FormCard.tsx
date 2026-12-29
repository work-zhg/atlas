"use client";

import { errorText } from "@atlas/ui";
import { clauses } from "@atlas/web-core";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button } from "antd";
import { useState, type MouseEvent, type ReactNode } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { emptyValue, sameValue, violationsOf } from "@/lib/form";
import { useTeamMembers } from "@/lib/queries";
import type { FormFieldView, ProcessDetail } from "@/lib/types";

import { FieldInput, FieldText, isTyping, type MemberOption } from "./FormFields";
import { Icon } from "./ui";

export function useProcessForm(processId: string, node?: string) {
  return useQuery({
    queryKey: ["process", processId, "form", node ?? ""],
    queryFn: () => api.get(`/processes/${processId}/form`, node ? { node } : undefined),
  });
}

function useMemberOptions(teamId: string): MemberOption[] {
  const members = useTeamMembers(teamId);
  return (members.data?.members ?? []).map((m) => ({ account: m.account, name: m.name }));
}

export function useStepNeeds(processId: string, node: string) {
  const v = useProcessForm(processId, node).data;
  const required = v?.stage ? v.fields.filter((f) => v.stage!.required.includes(f.key)) : [];
  return { required, missing: required.filter((f) => emptyValue(f.input)) };
}

export function FormCard({ process: p }: { process: ProcessDetail }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const view = useProcessForm(p.id);
  const members = useMemberOptions(p.team_id);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState<unknown>(null);
  const [err, setErr] = useState<ReactNode>();
  const [busy, setBusy] = useState(false);
  const fields = view.data?.fields ?? [];
  if (!fields.length) return null;
  const v = view.data!;
  const canEdit = p.can_run && p.status === "running";
  const pendingAt = (key: string) => Object.entries(v.missing).find(([, keys]) => keys.includes(key))?.[0];

  const open = (f: FormFieldView, e: MouseEvent) => {
    if (!canEdit || (e.target as HTMLElement).closest("a")) return;
    setEditing(f.key);
    setDraft(f.input);
    setErr(undefined);
  };
  const save = async (f: FormFieldView) => {
    if (sameValue(draft, f.input)) {
      setEditing(null);
      return;
    }
    setBusy(true);
    try {
      await api.patch(`/processes/${p.id}/form`, { changes: { [f.label]: emptyValue(draft) ? null : draft } });
      await qc.invalidateQueries({ queryKey: ["process", p.id, "form"] });
      message.success(t("form.savedField", { label: f.label }));
      setEditing(null);
    } catch (e) {
      const bad = violationsOf(e);
      setErr(bad ? (bad[f.label] ?? clauses(Object.values(bad))) : errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card pad" style={{ marginTop: 14 }}>
      <div className="row" style={{ marginBottom: 4 }}>
        <h2 className="row" style={{ gap: 6 }}>
          <Icon name="list" size={16} />
          {t("form.details")}
        </h2>
      </div>
      <div className="fform">
        {fields.map((f) => {
          const wide = f.type === "textarea" ? "wide" : "";
          if (editing === f.key)
            return (
              <div key={f.key} className={`frow edit ${wide}`}>
                <div className="fk">{f.label}</div>
                <div className="fvv">
                  <FieldInput field={f} value={draft} members={members} processId={p.id} invalid={!!err} onChange={setDraft} />
                  {err ? <div className="ferr">{err}</div> : f.help && <div className="fhelp">{f.help}</div>}
                  <div className="row" style={{ marginTop: 8 }}>
                    <Button size="small" onClick={() => setEditing(null)}>
                      {t("common.cancel")}
                    </Button>
                    <Button size="small" type="primary" loading={busy} onClick={() => void save(f)}>
                      {t("common.save")}
                    </Button>
                  </div>
                </div>
              </div>
            );
          const at = emptyValue(f.value) ? pendingAt(f.key) : undefined;
          return (
            <div key={f.key} className={`frow ${wide}`}>
              <div className="fk">{f.label}</div>
              <div
                className={`fvv ${canEdit ? "can" : ""}`}
                title={at ? t("form.beforeSubmit", { name: p.structure.nodes[at]?.name ?? at }) : canEdit ? t("form.clickToEdit") : undefined}
                onClick={(e) => open(f, e)}
              >
                {emptyValue(f.value) ? at ? <span className="warn-text">{t("form.toFill")}</span> : <span className="faint">—</span> : <FieldText field={f} processId={p.id} />}
                {canEdit && (
                  <span className="pen">
                    <Icon name="pencil" size={12} />
                  </span>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export function StepForm({ process: p, node }: { process: ProcessDetail; node: string }) {
  const qc = useQueryClient();
  const view = useProcessForm(p.id, node);
  const members = useMemberOptions(p.team_id);
  const [draft, setDraft] = useState<Record<string, unknown>>({});
  const [errs, setErrs] = useState<Record<string, ReactNode>>({});
  const v = view.data;
  if (!v?.stage) return null;
  const required = v.fields.filter((f) => v.stage!.required.includes(f.key));
  const more = v.stage.editable ? v.fields.filter((f) => v.stage!.editable!.includes(f.key) && !v.stage!.required.includes(f.key)) : [];
  if (!required.length && !more.length) return null;
  const filled = required.filter((f) => !emptyValue(f.input)).length;

  const commit = async (f: FormFieldView, x: unknown) => {
    if (sameValue(x, f.input)) return;
    try {
      await api.patch(`/processes/${p.id}/form`, { changes: { [f.label]: emptyValue(x) ? null : x }, node });
      setErrs(({ [f.label]: _, ...rest }) => rest);
      setDraft(({ [f.label]: _, ...rest }) => rest);
      await qc.invalidateQueries({ queryKey: ["process", p.id, "form"] });
    } catch (e) {
      setErrs((x2) => ({ ...x2, [f.label]: violationsOf(e)?.[f.label] ?? errorText(e) }));
    }
  };
  const block = (f: FormFieldView, star: boolean) => {
    const value = f.label in draft ? draft[f.label] : f.input;
    return (
      <div key={f.key} className="ffield">
        <div className="flabel">
          {star && <span className="star">*</span>}
          {f.label}
          {star && !emptyValue(f.input) && <Icon name="check" size={13} />}
        </div>
        <FieldInput
          field={f}
          value={value}
          members={members}
          processId={p.id}
          invalid={!!errs[f.label]}
          onChange={(x) => setDraft((d) => ({ ...d, [f.label]: x }))}
          onDone={(x) => void commit(f, isTyping(f.type) ? value : x)}
        />
        {errs[f.label] ? <div className="ferr">{errs[f.label]}</div> : f.help && <div className="fhelp">{f.help}</div>}
      </div>
    );
  };
  return (
    <div className="dsec">
      <h4>
        {t("form.info")}
        <span className="sp" />
        {!!required.length && <span className={`xs ${filled === required.length ? "ok-text" : "faint"}`}>{filled}/{required.length}</span>}
      </h4>
      {required.map((f) => block(f, true))}
      {more.map((f) => block(f, false))}
    </div>
  );
}
