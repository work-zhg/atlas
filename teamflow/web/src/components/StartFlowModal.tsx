"use client";

import { errorText } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Input, Modal } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { api } from "@/lib/api";
import { canEdit, defaultInput, emptyValue, formOf, isRequired, START, violationsOf } from "@/lib/form";
import { useTeamMembers } from "@/lib/queries";
import { summary } from "@/lib/structure";
import type { Binding, FormField, ProjectDetail } from "@/lib/types";

import { FieldInput } from "./FormFields";
import { Icon, useNameOf } from "./ui";

const MISSING = { no_member: t("start.noMember"), no_agent: t("start.noAgent"), not_published: t("start.notPublished") } as Record<string, string>;

export function StartFlowModal({ project, onClose }: { project: ProjectDetail; onClose: () => void }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const router = useRouter();
  const ready = project.bindings.filter((b) => b.ready && b.version_no > 0);
  const [tpl, setTpl] = useState<string | undefined>(ready[0]?.template.id);
  const [title, setTitle] = useState("");
  const [busy, setBusy] = useState(false);
  const [values, setValues] = useState<Record<string, unknown>>({});
  const [errs, setErrs] = useState<Record<string, string>>({});
  const [more, setMore] = useState(false);
  const members = useTeamMembers(project.team_id);
  const picked = project.bindings.find((b) => b.template.id === tpl);
  const nameOf = useNameOf(Object.values(picked?.assignments ?? {}).flatMap((a) => a.members));

  const first = picked?.structure;
  const firstRoles = first ? first.flow.slice(0, 1).flatMap((st) => (st.type === "node" ? [st.id] : st.tracks.map((t) => t.nodes[0]!))).map((n) => first.nodes[n]?.exec_role ?? "") : [];
  const firstOwners = [...new Set(firstRoles.flatMap((r) => picked?.assignments[r]?.members ?? []))].map(nameOf).join(t("common.listSeparator"));

  const form = formOf(first ?? {});
  const required = form.fields.filter((f) => isRequired(form, f.key, START));
  const rest = form.fields.filter((f) => !isRequired(form, f.key, START) && f.type !== "file" && canEdit(form, f.key, START));
  const valueOf = (f: FormField) => (f.label in values ? values[f.label] : defaultInput(f));
  const memberOpts = (members.data?.members ?? []).map((m) => ({ account: m.account, name: m.name }));

  const go = async () => {
    if (!tpl) return;
    setBusy(true);
    const formIn = Object.fromEntries(
      [...required, ...rest].map((f) => [f.label, valueOf(f)] as const).filter(([, v]) => !emptyValue(v)),
    );
    try {
      const proc = await api.post(`/projects/${project.id}/processes`, { template_id: tpl, title: title.trim(), form: formIn });
      await qc.invalidateQueries({ queryKey: ["project", project.id] });
      onClose();
      router.push(`/flows/${proc.id}`);
    } catch (e) {
      const bad = violationsOf(e);
      if (bad) {
        setErrs(bad);
        if (rest.some((f) => bad[f.label])) setMore(true);
      }
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const block = (f: FormField, star: boolean) => (
    <div key={f.key} className="ffield">
      <div className="flabel">
        {star && <span className="star">*</span>}
        {f.label}
      </div>
      <FieldInput
        field={f}
        value={valueOf(f)}
        members={memberOpts}
        invalid={!!errs[f.label]}
        onChange={(v) => {
          setValues((x) => ({ ...x, [f.label]: v }));
          setErrs(({ [f.label]: _, ...x }) => x);
        }}
      />
      {errs[f.label] ? <div className="ferr">{errs[f.label]}</div> : f.help && <div className="fhelp">{f.help}</div>}
    </div>
  );

  const card = (b: Binding) => {
    const off = !b.ready || b.version_no === 0;
    return (
      <div
        key={b.template.id}
        className={`radio-card ${b.template.id === tpl ? "on" : ""} ${off ? "off" : ""}`}
        onClick={() => {
          if (off || b.template.id === tpl) return;
          setTpl(b.template.id);
          setValues({});
          setErrs({});
        }}
      >
        <input type="radio" readOnly checked={b.template.id === tpl} disabled={off} style={{ marginTop: 3 }} />
        <div className="grow">
          <div className="row">
            <b className="sm">{b.template.name}</b>
            <span className="xs faint">{b.version_no ? `v${b.version_no}` : t("template.notPublished")}</span>
          </div>
          {b.structure && <div className="mini">{summary(b.structure)}</div>}
          {!b.ready && (
            <div className="xs warn-text" style={{ marginTop: 6 }}>
              {t("start.missing", { roles: b.missing.map((m) => t("start.missingRole", { role: b.roles_of_template[m.role] ?? m.role, what: MISSING[m.what] ?? m.what })).join(t("common.listSeparator")) })}
              <Link href={`/projects/${project.id}/config`} onClick={onClose}>
                {t("project.goConfig")}
              </Link>
            </div>
          )}
        </div>
      </div>
    );
  };

  return (
    <Modal
      open
      width={620}
      title={t("start.title", { name: project.name })}
      onCancel={onClose}
      onOk={go}
      okText={t("form.stageStart")}
      confirmLoading={busy}
      okButtonProps={{ disabled: !tpl || !title.trim() }}
    >
      <div className="sm" style={{ margin: "4px 0 6px", fontWeight: 600 }}>
        {t("template.title")}
      </div>
      <div className="col" style={{ gap: 8, marginBottom: 14 }}>
        {project.bindings.length ? project.bindings.map(card) : <div className="sm muted">{t("start.noTemplates")}</div>}
      </div>
      <div className="sm" style={{ marginBottom: 6, fontWeight: 600 }}>
        {t("common.title")}
      </div>
      <Input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={120} placeholder={t("start.titleHint")} />
      {!!form.fields.length && (
        <div style={{ marginTop: 16, borderTop: "1px solid var(--tf-line-soft)", paddingTop: 10 }}>
          <div className="sm row" style={{ marginBottom: 8, fontWeight: 600, gap: 8 }}>
            {t("form.info")}
          </div>
          {required.map((f) => block(f, true))}
          {!!rest.length && (
            <a className="sm row" style={{ gap: 4, margin: "4px 0 8px" }} onClick={() => setMore((x) => !x)}>
              <Icon name={more ? "up" : "down"} size={14} />
              {t("start.otherFields", { action: more ? t("common.collapse") : t("panel.expand"), count: rest.length })}
            </a>
          )}
          {more && rest.map((f) => block(f, false))}
        </div>
      )}
      {firstOwners && (
        <div className="xs muted" style={{ marginTop: 10 }}>
          {t("start.after", { names: firstOwners })}
        </div>
      )}
    </Modal>
  );
}
