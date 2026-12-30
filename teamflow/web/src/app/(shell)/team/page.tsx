"use client";

import {
  CardGrid,
  DataTable,
  errorText,
  ItemCard,
  LOCAL_PAGING,
  PageHead,
  PersonAvatar,
  Rich,
  RowActions,
  SearchInput,
  useDebounced,
} from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Checkbox, Modal, Select, Spin, Tag, TreeSelect } from "antd";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useState } from "react";

import { t } from "@/i18n";
import { AgentChip, Empty, Icon, LoadError, Loading, Page } from "@/components/ui";
import { api, ATLAS_UI_BASE } from "@/lib/api";
import { LEVEL, levelOptions } from "@/lib/format";
import { useAgentCandidates, useAgentCards, useDepts, useTeam, useTeamAgents, useTeamMembers } from "@/lib/queries";
import { useCan, useCurrentTeam, useFollowTeam } from "@/lib/team";
import type { Dept, Person, Team, TeamAgent, TeamGrant, TeamLevel, TeamMember } from "@/lib/types";

export default function TeamPage() {
  const { team, loading, error, retry } = useCurrentTeam();
  const router = useRouter();
  const wanted = useSearchParams().get("team") ?? undefined;
  const asked = useTeam(wanted);
  useFollowTeam(wanted);
  const there = !!wanted && team?.id === wanted;
  useEffect(() => {
    if (there) router.replace("/team");
  }, [there, router]);
  const can = useCan();
  const agents = useTeamAgents(team?.id);
  const cards = useAgentCards(team?.id).data ?? {};
  const members = useTeamMembers(team?.id);
  const [adding, setAdding] = useState<"member" | "agent" | null>(null);

  if (asked.error) return <LoadError error={asked.error} onRetry={() => void asked.refetch()} />;
  if (loading || (wanted && !there && (asked.isPending || asked.data?.status === "active"))) return <Loading />;
  if (error) return <LoadError error={error} onRetry={retry} />;
  if (!team) return <Page><div className="card"><Empty icon="users" title={t("team.notInAny")} /></div></Page>;
  const adm = can.configTeam;

  return (
    <Page>
      <PageHead
        title={t("team.membersTitle", { name: team.name })}
        sub={
          adm
            ? undefined
            : t("team.adminOnlyNote", { label: LEVEL[team.my_level ?? "NONE"].label })
        }
        extra={
          adm && (
            <>
              <Button icon={<Icon name="plus" size={14} />} onClick={() => setAdding("member")}>
                {t("team.addMember")}
              </Button>
              <Button type="primary" icon={<Icon name="bot" size={14} />} onClick={() => setAdding("agent")}>
                {t("team.connectAgent")}
              </Button>
            </>
          )
        }
      />
      <h2 style={{ marginBottom: 10 }}>{t("common.digitalEmployees")}</h2>
      {agents.error ? (
        <LoadError error={agents.error} onRetry={() => void agents.refetch()} />
      ) : agents.data && !agents.data.length ? (
        <div className="card">
          <Empty icon="bot" title={t("team.noAgents")}>
            {adm ? t("team.noAgentsNote") : t("team.waitAgents")}
          </Empty>
        </div>
      ) : (
        <CardGrid>
          {(agents.data ?? []).map((a) => (
            <AgentCardView
              key={a.id}
              team={team}
              agent={{ ...a, name: cards[a.id]?.name ?? a.name }}
              skills={cards[a.id]?.skills ?? []}
              admin={adm}
            />
          ))}
        </CardGrid>
      )}
      <div className="sec">
        <h2>{t("common.members")}</h2>
        {members.error ? (
          <LoadError error={members.error} onRetry={() => void members.refetch()} />
        ) : !members.data ? (
          <Spin />
        ) : (
          <Members team={team} grants={members.data.grants} people={members.data.members} admin={adm} />
        )}
      </div>
      {adding === "member" && <AddMembers team={team} onClose={() => setAdding(null)} />}
      {adding === "agent" && <AddAgent team={team} onClose={() => setAdding(null)} />}
    </Page>
  );
}

function AgentCardView({ team, agent: a, skills, admin }: { team: Team; agent: TeamAgent; skills: string[]; admin: boolean }) {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const remove = () =>
    modal.confirm({
      title: t("team.confirmRemoveAgent", { name: a.name }),
      content: t("team.removeAgentEffect"),
      okText: t("common.remove"),
      okButtonProps: { danger: true },
      cancelText: t("common.cancel"),
      onOk: async () => {
        try {
          await api.del(`/teams/${team.id}/agents/${a.id}`);
          await qc.invalidateQueries({ queryKey: ["team", team.id, "agents"] });
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });
  return (
    <ItemCard
      icon={<PersonAvatar name={a.name} size={36} digital />}
      title={a.name}
      tags={
        !a.available ? (
          <Tag color="red">{t("agent.unavailable")}</Tag>
        ) : a.stats.working ? (
          <Tag color="blue">{t("agent.working", { count: a.stats.working })}</Tag>
        ) : (
          <Tag>{t("agent.idle")}</Tag>
        )
      }
      desc={a.description || undefined}
      foot={
        !!skills.length && (
          <span className="row" style={{ gap: 6, flexWrap: "wrap" }}>
            {t("common.skill")}
            {skills.map((s) => (
              <span key={s} className="rtag">
                {s}
              </span>
            ))}
          </span>
        )
      }
      actions={
        admin && (
          <RowActions
            items={[
              {
                key: "edit",
                label: t("agent.editInAtlas"),
                onClick: () => window.open(`${ATLAS_UI_BASE}/agents/${a.atlas_agent_id}`, "_blank", "noreferrer"),
              },
              { key: "remove", label: t("team.removeAgent"), danger: true, onClick: remove },
            ]}
          />
        )
      }
    />
  );
}

function Members({ team, grants, people, admin }: { team: Team; grants: TeamGrant[]; people: TeamMember[]; admin: boolean }) {
  const { message, modal } = App.useApp();
  const qc = useQueryClient();
  const reload = () => qc.invalidateQueries({ queryKey: ["team", team.id, "members"] });
  const setLevel = async (g: TeamGrant, level: TeamLevel) => {
    try {
      await api.patch(`/teams/${team.id}/members/${g.id}`, { level });
      await reload();
    } catch (e) {
      message.error(errorText(e));
    }
  };
  const remove = (g: TeamGrant) =>
    modal.confirm({
      title: t("team.confirmRemoveMember", { name: g.subject.name ?? g.subject.id }),
      content: t("team.removeMemberEffect"),
      okText: t("team.removeOk"),
      okButtonProps: { danger: true },
      onOk: async () => {
        try {
          await api.del(`/teams/${team.id}/members/${g.id}`);
          await reload();
        } catch (e) {
          message.error(errorText(e));
        }
      },
    });
  const rows = admin ? grants : null;
  if (!rows)
    return (
      <DataTable
        rowKey="id"
        dataSource={people}
        pagination={LOCAL_PAGING}
        columns={[
          { title: t("common.member"), render: (_, m) => <span className="who"><PersonAvatar name={m.name} size={22} />{m.name}</span> },
          { title: t("common.account"), dataIndex: "account", render: (v: string) => <span className="sm muted">{v}</span> },
          { title: t("team.permission"), width: 160, render: (_, m) => <Tag color={LEVEL[m.level].color}>{LEVEL[m.level].label}</Tag> },
        ]}
      />
    );
  return (
    <DataTable
      rowKey="id"
      dataSource={rows}
      pagination={LOCAL_PAGING}
      columns={[
        {
          title: t("common.member"),
          render: (_, g) => (
            <span className="who">
              {g.subject.type === "DEPT" ? <Icon name="users" size={16} /> : <PersonAvatar name={g.subject.name ?? "?"} size={22} />}
              {g.subject.name ?? g.subject.id}
              {g.subject.type === "DEPT" && <span className="xs faint">{t("team.fromDept", { scope: g.include_sub ? t("team.withChildren") : "" })}</span>}
            </span>
          ),
        },
        {
          title: t("team.permission"),
          width: 200,
          render: (_, g) => (
            <Select
              size="small"
              style={{ width: 170 }}
              value={g.permission}
              onChange={(v: TeamLevel) => void setLevel(g, v)}
              options={levelOptions(["OWNER", "WRITE", "READ"])}
              optionRender={(o) => (
                <div>
                  <div>{o.data.label}</div>
                  <div className="xs faint">{o.data.desc}</div>
                </div>
              )}
              popupMatchSelectWidth={false}
            />
          ),
        },
        {
          title: "",
          width: 60,
          render: (_, g) => (
            <RowActions items={[{ key: "remove", label: t("team.removeMember"), danger: true, onClick: () => remove(g) }]} />
          ),
        },
      ]}
    />
  );
}

interface DeptNode {
  title: string;
  value: string;
  children: DeptNode[];
}

function deptTree(rows: Dept[]): DeptNode[] {
  const nodes = new Map(rows.map((d) => [d.id, { title: d.name, value: d.id, children: [] as DeptNode[] }]));
  const roots: DeptNode[] = [];
  for (const d of rows) (nodes.get(d.parent_id ?? "")?.children ?? roots).push(nodes.get(d.id)!);
  return roots;
}

function AddMembers({ team, onClose }: { team: Team; onClose: () => void }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [q, setQ] = useState("");
  const [found, setFound] = useState<Person[]>([]);
  const [failed, setFailed] = useState<unknown>();
  const [picked, setPicked] = useState<string[]>([]);
  const depts = useDepts();
  const tree = useMemo(() => deptTree(depts.data ?? []), [depts.data]);
  const [pickedDepts, setPickedDepts] = useState<string[]>([]);
  const [includeSub, setIncludeSub] = useState(true);
  const [level, setLevel] = useState<TeamLevel>("WRITE");
  const [busy, setBusy] = useState(false);
  const search = async (text: string) => {
    setQ(text);
    try {
      setFound(await api.get(`/people`, { q: text }));
      setFailed(undefined);
    } catch (e) {
      setFound([]);
      setFailed(e);
    }
  };
  const ok = async () => {
    setBusy(true);
    try {
      const subjects = [
        ...pickedDepts.map((id) => ({ type: "DEPT" as const, id, include_sub: includeSub })),
        ...picked.map((id) => ({ type: "USER" as const, id })),
      ];
      await api.post(`/teams/${team.id}/members`, { subjects, level });
      await qc.invalidateQueries({ queryKey: ["team", team.id, "members"] });
      onClose();
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open title={t("team.addMemberTitle", { name: team.name })} onCancel={onClose} onOk={() => void ok()} okText={t("common.add")} confirmLoading={busy} okButtonProps={{ disabled: !picked.length && !pickedDepts.length }}>
      <div className="col" style={{ gap: 12 }}>
        <Select
          mode="multiple"
          showSearch
          filterOption={false}
          placeholder={t("team.searchPeople")}
          searchValue={q}
          onSearch={(v) => void search(v)}
          onFocus={() => !found.length && void search("")}
          value={picked}
          onChange={setPicked}
          options={found.map((u) => ({ value: u.id, label: t("common.nameWithAccount", { name: u.name, account: u.account }) }))}
          notFoundContent={failed ? <span className="xs warn-text"><Rich>{t.rich("team.peopleFailed", { error: errorText(failed) })}</Rich></span> : undefined}
          style={{ width: "100%" }}
        />
        <TreeSelect
          multiple
          showSearch
          treeNodeFilterProp="title"
          treeDefaultExpandAll
          placeholder={t("team.byDept")}
          loading={depts.isLoading}
          treeData={tree}
          value={pickedDepts}
          onChange={setPickedDepts}
          notFoundContent={depts.error ? <span className="xs warn-text"><Rich>{t.rich("team.deptsFailed", { error: errorText(depts.error) })}</Rich></span> : undefined}
          style={{ width: "100%" }}
        />
        {pickedDepts.length > 0 && (
          <Checkbox checked={includeSub} onChange={(e) => setIncludeSub(e.target.checked)}>
            {t("team.deptNote")}
          </Checkbox>
        )}
        <div className="row">
          <span className="sm">{t("team.permission")}</span>
          <Select
            style={{ width: 160 }}
            value={level}
            onChange={setLevel}
            options={(["WRITE", "READ", "OWNER"] as const).map((l) => ({ value: l, label: LEVEL[l].label }))}
          />
        </div>
        <div className="xs faint">{t("team.readersNote")}</div>
      </div>
    </Modal>
  );
}

function AddAgent({ team, onClose }: { team: Team; onClose: () => void }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [typed, setTyped] = useState("");
  const q = useDebounced(typed.trim(), 300);
  const cand = useAgentCandidates(team.id, q, true);
  const add = async (id: string) => {
    try {
      await api.post(`/teams/${team.id}/agents`, { atlas_agent_id: id });
      await qc.invalidateQueries({ queryKey: ["team", team.id, "agents"] });
      await qc.invalidateQueries({ queryKey: ["team", team.id, "candidates"] });
      message.success(t("team.connected"));
    } catch (e) {
      message.error(errorText(e));
    }
  };
  return (
    <Modal open title={t("team.connectTitle", { name: team.name })} onCancel={onClose} footer={<Button onClick={onClose}>{t("text.done")}</Button>} width={600}>
      <div className="sm muted" style={{ marginBottom: 10 }}>
        {t("team.connectNote")}
      </div>
      <SearchInput value={typed} onChange={setTyped} placeholder={t("team.searchAgents")} style={{ width: "100%", marginBottom: 10 }} />
      {cand.isPending ? (
        <Spin />
      ) : cand.error ? (
        <LoadError error={cand.error} />
      ) : !cand.data?.length ? (
        <div className="sm muted">{q ? t("common.nothingFound") : t("team.nothingToConnect")}</div>
      ) : (
        <div className="col" style={{ gap: 8, maxHeight: 380, overflowY: "auto" }}>
          {cand.data.map((c) => (
            <div key={c.atlas_agent_id} className="pickrow" style={{ cursor: "default" }}>
              <AgentChip name={c.name} size={22} />
              <span className="xs faint grow ellipsis">
                {c.description}
              </span>
              {c.added ? (
                <Tag>{t("team.connected")}</Tag>
              ) : (
                <Button size="small" type="primary" onClick={() => void add(c.atlas_agent_id)}>
                  {t("team.connect")}
                </Button>
              )}
            </div>
          ))}
        </div>
      )}
    </Modal>
  );
}
