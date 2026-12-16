"use client";

/**
 * 流程表单在流程里的两处：流程概览的「详情」卡片（全部字段，点一项就地改），步骤页「提交评审」里的
 * 「这一步要填的信息」（按这一步的规则：要填的、能改的，改完就存）。页面上不叫「表单」：那是配置时的说法。
 *
 * ★ 发起时锁定的版本的表单；模板后来改的不影响这条流程。
 * ★ 改表单按字段名称传、只交改了的字段（后端按字段合并）；按表单规则查，不过就整次不改，
 *   违规按字段名称回来（422 FORM_INVALID）。流程概览上改不属于某个阶段，步骤页改带上这一步。
 * ★ 规则（哪个阶段必填、交过不能清空）不在页面上标：还要填的由流程图上那一步的卡片告诉负责人，
 *   「不能清空」等真有人清空时由后端的违规说明告诉他。
 * ★ 数字员工也能改（MCP 工具，执行人在对话里确认）：改完有实时事件，这里跟着刷新。
 */
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { App, Button } from "antd";
import { useState, type MouseEvent } from "react";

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

/** 这一步要填的字段、其中还空着的（步骤页的提示条、提交评审都用） */
export function useStepNeeds(processId: string, node: string) {
  const v = useProcessForm(processId, node).data;
  const required = v?.stage ? v.fields.filter((f) => v.stage!.required.includes(f.key)) : [];
  return { required, missing: required.filter((f) => emptyValue(f.input)) };
}

/** 流程概览的「详情」卡片：一项一项就地改（有权限、流程进行中） */
export function FormCard({ process: p }: { process: ProcessDetail }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const view = useProcessForm(p.id);
  const members = useMemberOptions(p.team_id);
  const [editing, setEditing] = useState<string | null>(null);
  const [draft, setDraft] = useState<unknown>(null);
  const [err, setErr] = useState<string>();
  const [busy, setBusy] = useState(false);
  const fields = view.data?.fields ?? [];
  if (!fields.length) return null;
  const v = view.data!;
  const canEdit = p.can_run && p.status === "running";
  const pendingAt = (key: string) => Object.entries(v.missing).find(([, keys]) => keys.includes(key))?.[0];

  const open = (f: FormFieldView, e: MouseEvent) => {
    // 值里的文件、链接照常打开，不进编辑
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
      message.success(`已保存：${f.label}`);
      setEditing(null);
    } catch (e) {
      const bad = violationsOf(e);
      setErr(bad ? (bad[f.label] ?? Object.values(bad).join("；")) : errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="card pad" style={{ marginTop: 14 }}>
      <div className="row" style={{ marginBottom: 4 }}>
        <h2 className="row" style={{ gap: 6 }}>
          <Icon name="list" size={16} />
          详情
        </h2>
        <span className="sp" />
        {canEdit && <span className="xs faint">点一项就能改</span>}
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
                      取消
                    </Button>
                    <Button size="small" type="primary" loading={busy} onClick={() => void save(f)}>
                      保存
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
                title={at ? `「${p.structure.nodes[at]?.name ?? at}」提交评审前要填` : canEdit ? "点击修改" : undefined}
                onClick={(e) => open(f, e)}
              >
                {emptyValue(f.value) ? at ? <span className="warn-text">待填</span> : <span className="faint">—</span> : <FieldText field={f} processId={p.id} />}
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

/** 步骤页「提交评审」里：这一步要填的信息（按这一步的规则），改完就存 */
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
    <div className="dsec">
      <h4>
        <Icon name="list" size={14} />
        这一步要填的信息
        <span className="sp" />
        {!!required.length && <span className={`xs ${filled === required.length ? "ok-text" : "faint"}`}>{filled}/{required.length}</span>}
      </h4>
      {required.map((f) => block(f, true))}
      {!!more.length && (
        <>
          <div className="xs muted" style={{ margin: "4px 0 8px" }}>
            这一步还能改：
          </div>
          {more.map((f) => block(f, false))}
        </>
      )}
      <div className="xs faint">填了就存，流程里的人马上能看到；数字员工也能填，对话里会请你确认</div>
    </div>
  );
}
