"use client";

import { usePathParams } from "@atlas/site";
import { DataTable, errorText, PageHead, Rich, RowActions } from "@atlas/ui";
import { atLeast } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Input, Modal, Select } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

import { t } from "@/i18n";
import { Empty, Icon, LoadError, Loading, Page } from "@/components/ui";
import { api } from "@/lib/api";
import { LEVEL } from "@/lib/format";
import { useProject, useTeamAgents, useTeamMembers, useTemplates } from "@/lib/queries";
import { roleDuties } from "@/lib/structure";
import { useCan, useFollowTeam } from "@/lib/team";
import type { Binding, ProjectDetail, TeamAgent, TeamMember } from "@/lib/types";

export default function ProjectConfig() {
  const { id } = usePathParams("/projects/[id]/config");
  const project = useProject(id);
  useFollowTeam(project.data?.team_id);
  const can = useCan();
  const members = useTeamMembers(project.data?.team_id);
  const agents = useTeamAgents(project.data?.team_id);
  const [binding, setBinding] = useState(false);

  if (project.error) return <LoadError error={project.error} onRetry={() => void project.refetch()} />;
  if (!project.data) return <Loading />;
  const p = project.data;
  const adm = can.configFlow;

  return (
    <Page>
      <PageHead back={`/projects/${p.id}`} title={t("config.title", { name: p.name })} sub={adm ? undefined : t("config.adminOnly")} />
      <BasicInfo project={p} editable={adm} />
      <div className="row" style={{ margin: "18px 0 10px" }}>
        <h2>{t("template.title")}</h2>
        <span className="sp" />
        {adm && (
          <Button icon={<Icon name="plus" size={14} />} onClick={() => setBinding(true)}>
            {t("config.bind")}
          </Button>
        )}
      </div>
      {p.bindings.length ? (
        p.bindings.map((b) => (
          <BindCard key={b.template.id} project={p} binding={b} editable={adm} members={members.data?.members ?? []} agents={agents.data ?? []} />
        ))
      ) : (
        <div className="card">
          <Empty icon="share" title={t("config.none")}>
            {t("config.bindNote")}
          </Empty>
        </div>
      )}
      {binding && <BindModal project={p} onClose={() => setBinding(false)} />}
    </Page>
  );
}

function BasicInfo({ project, editable }: { project: ProjectDetail; editable: boolean }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [edit, setEdit] = useState(false);
  const [name, setName] = useState(project.name);
  const [desc, setDesc] = useState(project.description ?? "");
  const save = async () => {
    try {
      await api.patch(`/projects/${project.id}`, { name: name.trim(), description: desc.trim() });
      await qc.invalidateQueries({ queryKey: ["project", project.id] });
      await qc.invalidateQueries({ queryKey: ["team", project.team_id, "projects"] });
      setEdit(false);
    } catch (e) {
      message.error(errorText(e));
    }
  };
  return (
    <div className="card pad">
      <div className="row" style={{ marginBottom: 10 }}>
        <h2>{t("common.basicInfo")}</h2>
        <span className="sp" />
        {editable && !edit && (
          <Button size="small" onClick={() => setEdit(true)}>
            {t("common.edit")}
          </Button>
        )}
      </div>
      {edit ? (
        <div className="col" style={{ maxWidth: 520, gap: 10 }}>
          <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={64} />
          <Input.TextArea value={desc} onChange={(e) => setDesc(e.target.value)} maxLength={200} autoSize={{ minRows: 2 }} placeholder={t("common.notes")} />
          <div className="row">
            <span className="sp" />
            <Button onClick={() => setEdit(false)}>{t("common.cancel")}</Button>
            <Button type="primary" onClick={() => void save()} disabled={!name.trim()}>
              {t("common.save")}
            </Button>
          </div>
        </div>
      ) : (
        <dl className="kv">
          <dt>{t("common.name")}</dt>
          <dd>{project.name}</dd>
          <dt>{t("common.notes")}</dt>
          <dd>{project.description || "—"}</dd>
        </dl>
      )}
    </div>
  );
}

interface Assigned {
  members: string[];
  agent: string | null;
}

const MISSING: Record<string, string> = { no_member: t("config.lackMember"), no_agent: t("config.lackAgent") };
const DUTIES = [
  ["exec", t("config.does")],
  ["admit", t("stage.admit")],
  ["exit", t("stage.exit")],
] as const;

function BindCard({
  project,
  binding: b,
  editable,
  members,
  agents,
}: {
  project: ProjectDetail;
  binding: Binding;
  editable: boolean;
  members: TeamMember[];
  agents: TeamAgent[];
}) {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const router = useRouter();
  const one = b.template;
  const writers = members.filter((m) => atLeast(m.level, "WRITE"));
  const nameOf = (uid: string) => members.find((m) => m.id === uid)?.name ?? `${uid.slice(0, 6)}…`;

  const [picked, setPicked] = useState<Record<string, Partial<Assigned>>>({});
  const saving = useRef({ last: Promise.resolve(), waiting: 0 });
  const save = async (role: string, change: Partial<Assigned>) => {
    try {
      const r = await api.patch(`/projects/${project.id}/templates/${one.id}/roles/${role}`, change);
      if (r.warnings.length) for (const w of r.warnings) message.warning(w);
      else message.success(t("common.saved"));
    } catch (e) {
      message.error(errorText(e));
    }
    saving.current.waiting -= 1;
    if (saving.current.waiting > 0) return;
    await qc.invalidateQueries({ queryKey: ["project", project.id] });
    if (saving.current.waiting === 0) setPicked({});
  };
  const assign = (role: string, change: Partial<Assigned>) => {
    setPicked((all) => ({ ...all, [role]: { ...all[role], ...change } }));
    saving.current.waiting += 1;
    saving.current.last = saving.current.last.then(() => save(role, change));
  };
  const unbind = () =>
    modal.confirm({
      title: t("config.confirmUnbind", { name: one.name }),
      content: b.running
        ? t("config.stillRunning", { count: b.running })
        : t("config.unbindEffect"),
      okText: t("config.unbind"),
      okButtonProps: { danger: true, disabled: b.running > 0 },
      onOk: async () => {
        try {
          await api.del(`/projects/${project.id}/templates/${one.id}`);
          await qc.invalidateQueries({ queryKey: ["project", project.id] });
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });

  const missingOf = (role: string) => b.missing.filter((m) => m.role === role).map((m) => m.what);
  return (
    <div className="card" style={{ marginBottom: 14 }}>
      <div className="row" style={{ padding: "12px 16px", borderBottom: "1px solid var(--tf-line-soft)" }}>
        <span className="ic2" style={{ background: "var(--primary)", width: 30, height: 30, borderRadius: 8 }}>
          <Icon name="share" size={15} />
        </span>
        <div className="grow">
          <b>{one.name}</b> {!!b.version_no && <span className="xs faint">v{b.version_no}</span>}
        </div>
        {b.ready ? (
          <span className="rtag" style={{ background: "var(--success-soft)", color: "var(--success)" }}>
            {t("config.ready")}
          </span>
        ) : (
          <span className="rtag" style={{ background: "var(--warning-soft)", color: "var(--warning)" }}>
            {b.version_no ? t("config.rolesLeft", { count: new Set(b.missing.map((m) => m.role)).size }) : t("config.notPublished")}
          </span>
        )}
        {editable && (
          <RowActions
            items={[
              { key: "open", label: t("config.viewTemplate"), primary: true, onClick: () => router.push(`/team/templates/${one.id}`) },
              { key: "unbind", label: t("config.unbind"), danger: true, onClick: unbind },
            ]}
          />
        )}
      </div>
      <DataTable
        inset
        rowKey="key"
        dataSource={Object.entries(b.roles_of_template).map(([key, name]) => ({
          key,
          name,
          duty: b.structure ? roleDuties(b.structure, key) : { exec: [], admit: [], exit: [] },
          executes: b.exec_roles.includes(key),
          assigned: { ...(b.assignments[key] ?? { members: [], agent: null }), ...picked[key] },
          missing: missingOf(key),
        }))}
        rowClassName={(x) => (x.missing.length ? "row-todo" : "")}
        columns={[
          {
            title: t("common.role"),
            width: 120,
            render: (_, x) => (
              <>
                <b>{x.name}</b>
                {!!x.missing.length && (
                  <div className="xs warn-text">
                    {x.missing
                      .map((w) => MISSING[w])
                      .filter(Boolean)
                      .join(t("common.listSeparator"))}
                  </div>
                )}
              </>
            ),
          },
          {
            title: t("config.rolesSteps"),
            render: (_, x) => (
              <span className="sm">
                {DUTIES.map(([kind, label]) =>
                  x.duty[kind].length ? (
                    <div key={kind} style={{ marginTop: 3 }}>
                      <span className={`rtag ${kind}`}>{label}</span> {x.duty[kind].join(t("common.listSeparator"))}
                    </div>
                  ) : null,
                )}
              </span>
            ),
          },
          {
            title: t("common.members"),
            width: 320,
            render: (_, x) =>
              editable ? (
                <Select
                  mode="multiple"
                  style={{ width: "100%" }}
                  placeholder={t("config.pickMember")}
                  value={x.assigned.members}
                  status={x.missing.includes("no_member") ? "warning" : undefined}
                  options={writers.map((m) => ({ value: m.id, label: m.name }))}
                  onChange={(v: string[]) => assign(x.key, { members: v })}
                  optionFilterProp="label"
                  notFoundContent={<span className="xs faint">{t("config.noCandidates", { label: LEVEL.WRITE.label })}</span>}
                />
              ) : x.assigned.members.length ? (
                <span className="sm">{x.assigned.members.map(nameOf).join(t("common.listSeparator"))}</span>
              ) : (
                <span className="sm warn-text">{t("config.unassigned")}</span>
              ),
          },
          {
            title: t("common.digitalEmployee"),
            width: 230,
            render: (_, x) =>
              !x.executes ? (
                <span className="faint sm">{t("config.reviewOnly")}</span>
              ) : editable ? (
                <Select
                  style={{ width: "100%" }}
                  placeholder={t("config.unassigned")}
                  allowClear
                  value={x.assigned.agent ?? undefined}
                  status={x.missing.includes("no_agent") ? "warning" : undefined}
                  options={agents.filter((a) => a.available).map((a) => ({ value: a.id, label: a.name }))}
                  onChange={(v?: string) => assign(x.key, { agent: v ?? null })}
                />
              ) : x.assigned.agent ? (
                <span className="sm">{agents.find((a) => a.id === x.assigned.agent)?.name ?? "—"}</span>
              ) : (
                <span className="sm warn-text">{t("config.unassigned")}</span>
              ),
          },
        ]}
      />
    </div>
  );
}

function BindModal({ project, onClose }: { project: ProjectDetail; onClose: () => void }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const templates = useTemplates(project.team_id);
  const bound = new Set(project.bindings.map((b) => b.template.id));
  const cand = (templates.data ?? []).filter((t) => t.status === "active" && t.latest_version_no > 0 && !bound.has(t.id));
  const bind = async (tid: string) => {
    try {
      await api.post(`/projects/${project.id}/templates`, { template_id: tid });
      await qc.invalidateQueries({ queryKey: ["project", project.id] });
      onClose();
    } catch (e) {
      message.error(errorText(e));
    }
  };
  return (
    <Modal open title={t("config.bindTo", { name: project.name })} onCancel={onClose} footer={null} width={560}>
      {templates.isPending ? (
        <Loading />
      ) : cand.length ? (
        <div className="col" style={{ gap: 8 }}>
          <div className="sm muted">{t("config.bindAbout")}</div>
          {cand.map((t) => (
            <div key={t.id} className="radio-card" onClick={() => void bind(t.id)}>
              <Icon name="share" size={16} />
              <div className="grow">
                <b className="sm">{t.name}</b> <span className="xs faint">v{t.latest_version_no}</span>
                {t.description && <div className="xs muted">{t.description}</div>}
              </div>
            </div>
          ))}
        </div>
      ) : (
        <Empty title={t("config.allBound")}>
          <Rich>{t.rich("config.needNew", { a: (said) => <Link href="/team/templates">{said}</Link> })}</Rich>
        </Empty>
      )}
    </Modal>
  );
}
