"use client";

import { usePathParams } from "@atlas/site";
import { DataTable, errorText, PageHead, RowActions } from "@atlas/ui";
import { atLeast } from "@atlas/web-core";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Input, Modal, Select } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";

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
      <PageHead back={`/projects/${p.id}`} title={`${p.name} · 配置`} sub={adm ? undefined : "项目配置只有团队管理员能改"} />
      <BasicInfo project={p} editable={adm} />
      <div className="row" style={{ margin: "18px 0 10px" }}>
        <h2>流程模板</h2>
        <span className="sp" />
        {adm && (
          <Button icon={<Icon name="plus" size={14} />} onClick={() => setBinding(true)}>
            绑定流程模板
          </Button>
        )}
      </div>
      {p.bindings.length ? (
        p.bindings.map((b) => (
          <BindCard key={b.template.id} project={p} binding={b} editable={adm} members={members.data?.members ?? []} agents={agents.data ?? []} />
        ))
      ) : (
        <div className="card">
          <Empty icon="share" title="还没绑定流程模板">
            绑定后给角色分配成员和数字员工，就能在这个项目里发起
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
        <h2>基本信息</h2>
        <span className="sp" />
        {editable && !edit && (
          <Button size="small" onClick={() => setEdit(true)}>
            编辑
          </Button>
        )}
      </div>
      {edit ? (
        <div className="col" style={{ maxWidth: 520, gap: 10 }}>
          <Input value={name} onChange={(e) => setName(e.target.value)} maxLength={64} />
          <Input.TextArea value={desc} onChange={(e) => setDesc(e.target.value)} maxLength={200} autoSize={{ minRows: 2 }} placeholder="说明" />
          <div className="row">
            <span className="sp" />
            <Button onClick={() => setEdit(false)}>取消</Button>
            <Button type="primary" onClick={() => void save()} disabled={!name.trim()}>
              保存
            </Button>
          </div>
        </div>
      ) : (
        <dl className="kv">
          <dt>名称</dt>
          <dd>{project.name}</dd>
          <dt>说明</dt>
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

const MISSING: Record<string, string> = { no_member: "缺成员", no_agent: "缺数字员工" };
const DUTIES = [
  ["exec", "做"],
  ["admit", "准入"],
  ["exit", "准出"],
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
  const t = b.template;
  const writers = members.filter((m) => atLeast(m.level, "WRITE"));
  const nameOf = (uid: string) => members.find((m) => m.id === uid)?.name ?? `${uid.slice(0, 6)}…`;

  const [picked, setPicked] = useState<Record<string, Partial<Assigned>>>({});
  const saving = useRef({ last: Promise.resolve(), waiting: 0 });
  const save = async (role: string, change: Partial<Assigned>) => {
    try {
      const r = await api.patch(`/projects/${project.id}/templates/${t.id}/roles/${role}`, change);
      if (r.warnings.length) for (const w of r.warnings) message.warning(w);
      else message.success("已保存");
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
      title: `解绑「${t.name}」？`,
      content: b.running
        ? `还有 ${b.running} 条用这个模板的流程在跑，等它们跑完才能解绑。`
        : "解绑以后不能再用它在这个项目里发起流程；已经结束的流程不受影响，照样能看。",
      okText: "解绑",
      okButtonProps: { danger: true, disabled: b.running > 0 },
      onOk: async () => {
        try {
          await api.del(`/projects/${project.id}/templates/${t.id}`);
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
          <b>{t.name}</b> {!!b.version_no && <span className="xs faint">v{b.version_no}</span>}
        </div>
        {b.ready ? (
          <span className="rtag" style={{ background: "var(--success-soft)", color: "var(--success)" }}>
            已配齐，可以发起
          </span>
        ) : (
          <span className="rtag" style={{ background: "var(--warning-soft)", color: "var(--warning)" }}>
            {b.version_no ? `还差 ${new Set(b.missing.map((m) => m.role)).size} 个角色没配齐` : "模板还没发布"}
          </span>
        )}
        {editable && (
          <RowActions
            items={[
              { key: "open", label: "看模板", primary: true, onClick: () => router.push(`/team/templates/${t.id}`) },
              { key: "unbind", label: "解绑", danger: true, onClick: unbind },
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
            title: "角色",
            width: 120,
            render: (_, x) => (
              <>
                <b>{x.name}</b>
                {!!x.missing.length && (
                  <div className="xs warn-text">
                    {x.missing
                      .map((w) => MISSING[w])
                      .filter(Boolean)
                      .join("、")}
                  </div>
                )}
              </>
            ),
          },
          {
            title: "负责哪几步",
            render: (_, x) => (
              <span className="sm">
                {DUTIES.map(([kind, label]) =>
                  x.duty[kind].length ? (
                    <div key={kind} style={{ marginTop: 3 }}>
                      <span className={`rtag ${kind}`}>{label}</span> {x.duty[kind].join("、")}
                    </div>
                  ) : null,
                )}
              </span>
            ),
          },
          {
            title: "成员",
            width: 320,
            render: (_, x) =>
              editable ? (
                <Select
                  mode="multiple"
                  style={{ width: "100%" }}
                  placeholder="从读写以上的成员里选"
                  value={x.assigned.members}
                  status={x.missing.includes("no_member") ? "warning" : undefined}
                  options={writers.map((m) => ({ value: m.id, label: m.name }))}
                  onChange={(v: string[]) => assign(x.key, { members: v })}
                  optionFilterProp="label"
                  notFoundContent={<span className="xs faint">没有可选的人：只能选本团队「{LEVEL.WRITE.label}」以上的成员</span>}
                />
              ) : x.assigned.members.length ? (
                <span className="sm">{x.assigned.members.map(nameOf).join("、")}</span>
              ) : (
                <span className="sm warn-text">未分配</span>
              ),
          },
          {
            title: "数字员工",
            width: 230,
            render: (_, x) =>
              !x.executes ? (
                <span className="faint sm">只评审，不用配</span>
              ) : editable ? (
                <Select
                  style={{ width: "100%" }}
                  placeholder="未分配"
                  allowClear
                  value={x.assigned.agent ?? undefined}
                  status={x.missing.includes("no_agent") ? "warning" : undefined}
                  options={agents.filter((a) => a.available).map((a) => ({ value: a.id, label: a.name }))}
                  onChange={(v?: string) => assign(x.key, { agent: v ?? null })}
                />
              ) : x.assigned.agent ? (
                <span className="sm">{agents.find((a) => a.id === x.assigned.agent)?.name ?? "—"}</span>
              ) : (
                <span className="sm warn-text">未分配</span>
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
    <Modal open title={`给「${project.name}」绑定流程模板`} onCancel={onClose} footer={null} width={560}>
      {templates.isPending ? (
        <Loading />
      ) : cand.length ? (
        <div className="col" style={{ gap: 8 }}>
          <div className="sm muted">本团队已发布的流程模板。绑定后给每个角色分配成员和数字员工</div>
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
        <Empty title="本团队已发布的流程模板都绑定了">
          要新的先去 <Link href="/team/templates">团队 → 流程模板</Link> 新建，或从流程市场拷贝
        </Empty>
      )}
    </Modal>
  );
}
