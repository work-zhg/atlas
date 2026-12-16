"use client";

/**
 * 流程表单在流程里的两处：流程概览的「表单」卡片（看全部字段、编辑），步骤页交付页签的「这一步的表单」
 * （按这一步的规则：要填的、能改的，改完就存）。
 *
 * ★ 发起时锁定的版本的表单；模板后来改的不影响这条流程。
 * ★ 改表单按字段名称传、只交改了的字段（后端按字段合并）；按表单规则查，有一条不过整次不改，
 *   违规按字段名称回来（422 FORM_INVALID）。流程概览上改不属于某个阶段，步骤页改带上这一步。
 * ★ 数字员工也能改（MCP 工具，执行人在对话里确认）：改完有实时事件，这里跟着刷新。
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button } from "antd";
import { useState } from "react";

import { api, errorText } from "@/lib/api";
import { emptyValue, sameValue, violationsOf } from "@/lib/form";
import { useTeamMembers } from "@/lib/queries";
import type { FormFieldView, FormView, ProcessDetail } from "@/lib/types";

import { FieldInput, FieldText, isTyping, type MemberOption } from "./FormFields";
import { Icon } from "./ui";

export function useProcessForm(processId: string, node?: string) {
  return useQuery({
    queryKey: ["process", processId, "form", node ?? ""],
    queryFn: () => api.get<FormView>(`/processes/${processId}/form`, node ? { node } : undefined),
  });
}

function useMemberOptions(teamId: string): MemberOption[] {
  const members = useTeamMembers(teamId);
  return (members.data?.members ?? []).filter((m) => m.account).map((m) => ({ account: m.account, name: m.name }));
}

/** 流程概览的「表单」卡片 */
export function FormCard({ process: p, version }: { process: ProcessDetail; version?: number }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const view = useProcessForm(p.id);
  const members = useMemberOptions(p.team_id);
  const [editing, setEditing] = useState(false);
  const [buf, setBuf] = useState<Record<string, unknown>>({});
  const [errs, setErrs] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState(false);
  const fields = view.data?.fields ?? [];
  if (!fields.length) return null;
  const v = view.data!;
  const canEdit = p.can_run && p.status === "running";
  const nodeName = (n: string) => p.structure.nodes[n]?.name ?? n;
  const missFor = (key: string) => Object.entries(v.missing).find(([, keys]) => keys.includes(key))?.[0];

  const start = () => {
    setBuf(Object.fromEntries(fields.map((f) => [f.label, f.input])));
    setErrs({});
    setEditing(true);
  };
  const save = async () => {
    const changes = Object.fromEntries(fields.filter((f) => !sameValue(buf[f.label], f.input)).map((f) => [f.label, emptyValue(buf[f.label]) ? null : buf[f.label]]));
    if (!Object.keys(changes).length) {
      setEditing(false);
      return;
    }
    setBusy(true);
    try {
      await api.patch(`/processes/${p.id}/form`, { changes });
      await qc.invalidateQueries({ queryKey: ["process", p.id, "form"] });
      message.success(`已保存，改了 ${Object.keys(changes).length} 个字段`);
      setEditing(false);
    } catch (e) {
      const bad = violationsOf(e);
      if (bad) setErrs(bad);
      else message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const lockTag = (f: FormFieldView) =>
    v.locked[f.key] ? (
      <span className="xs faint row" style={{ gap: 3 }} title={`「${v.locked[f.key]}」已经提交过：能改，不能清空`}>
        <Icon name="lock" size={11} />
        {v.locked[f.key]}必填
      </span>
    ) : null;

  return (
    <div className="card pad" style={{ marginTop: 14 }}>
      <div className="row" style={{ marginBottom: 8 }}>
        <h2 className="row" style={{ gap: 6 }}>
          <Icon name="list" size={16} />
          表单
        </h2>
        <span className="xs faint">{version ? `模板 v${version} 的表单` : "表单"}（发起时锁定，模板后来改的不影响这条流程）</span>
        <span className="sp" />
        {editing ? (
          <>
            <Button size="small" onClick={() => setEditing(false)}>
              取消
            </Button>
            <Button size="small" type="primary" loading={busy} onClick={() => void save()}>
              保存
            </Button>
          </>
        ) : (
          canEdit && (
            <Button size="small" icon={<Icon name="pencil" size={13} />} onClick={start}>
              编辑
            </Button>
          )
        )}
      </div>
      {!editing &&
        Object.entries(v.missing).map(([n, keys]) => (
          <div key={n} className="banner warn" style={{ marginBottom: 6 }}>
            <Icon name="warn" size={14} />
            <div className="sm">
              「{nodeName(n)}」提交评审前还要填：<b>{keys.map((k) => fields.find((f) => f.key === k)?.label ?? k).join("、")}</b>
            </div>
          </div>
        ))}
      {editing && !!Object.keys(errs).length && (
        <div className="banner danger" style={{ marginBottom: 6 }}>
          <Icon name="alert" size={14} />
          <div className="sm">有 {Object.keys(errs).length} 个字段要改一下，看下面标红的</div>
        </div>
      )}
      <div className="fform">
        {fields.map((f) => {
          const wide = f.type === "textarea" ? "wide" : "";
          if (editing)
            return (
              <div key={f.key} className={`frow edit ${wide}`}>
                <div className="fk">
                  {f.label}
                  {lockTag(f)}
                </div>
                <div className="fvv">
                  <FieldInput
                    field={f}
                    value={buf[f.label]}
                    members={members}
                    processId={p.id}
                    invalid={!!errs[f.label]}
                    onChange={(x) => setBuf((b) => ({ ...b, [f.label]: x }))}
                  />
                  {errs[f.label] && <div className="ferr">{errs[f.label]}</div>}
                </div>
              </div>
            );
          const m = missFor(f.key);
          return (
            <div key={f.key} className={`frow ${wide} ${m ? "miss" : ""}`}>
              <div className="fk">
                {f.label}
                {m ? <span className="rtag" style={{ background: "var(--warning-soft)", color: "#b45309" }}>{nodeName(m)}要填</span> : lockTag(f)}
              </div>
              <div className="fvv">
                <FieldText field={f} processId={p.id} />
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

/** 步骤页交付页签：这一步的表单（按这一步的规则），改完就存 */
export function StepForm({ process: p, node }: { process: ProcessDetail; node: string }) {
  const qc = useQueryClient();
  const view = useProcessForm(p.id, node);
  const members = useMemberOptions(p.team_id);
  const [draft, setDraft] = useState<Record<string, unknown>>({});
  const [errs, setErrs] = useState<Record<string, string>>({});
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
    <div className="pcard" style={{ borderColor: "#e4cffb" }}>
      <h3 className="row" style={{ gap: 6 }}>
        <Icon name="list" size={15} />
        这一步的表单
        <span className="sp" />
        {!!required.length && <span className={`xs ${filled === required.length ? "" : "faint"}`}>必填 {filled}/{required.length}</span>}
      </h3>
      {required.map((f) => block(f, true))}
      {!!more.length && (
        <>
          <div className="xs muted" style={{ margin: "4px 0 8px" }}>
            这一步还能改：
          </div>
          {more.map((f) => block(f, false))}
        </>
      )}
      <div className="xs muted">填了就存，流程里的人马上能看到；数字员工也能填，对话里会出现确认卡片</div>
    </div>
  );
}
