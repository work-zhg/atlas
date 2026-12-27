"use client";

import {
  CardGrid,
  DataTable,
  errorText,
  ItemCard,
  LOCAL_PAGING,
  PageHead,
  PersonAvatar,
  RowActions,
  SearchInput,
  useDebounced,
} from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Checkbox, Modal, Select, Spin, Tag, TreeSelect } from "antd";
import { useMemo, useState } from "react";

import { AgentChip, Empty, Icon, LoadError, Loading, Page } from "@/components/ui";
import { api, ATLAS_UI_BASE } from "@/lib/api";
import { LEVEL, levelOptions } from "@/lib/format";
import { useAgentCandidates, useAgentCards, useDepts, useTeamAgents, useTeamMembers } from "@/lib/queries";
import { useCan, useCurrentTeam } from "@/lib/team";
import type { Dept, Person, Team, TeamAgent, TeamGrant, TeamLevel, TeamMember } from "@/lib/types";

export default function TeamPage() {
  const { team, loading, error, retry } = useCurrentTeam();
  const can = useCan();
  const agents = useTeamAgents(team?.id);
  const cards = useAgentCards(team?.id).data ?? {};
  const members = useTeamMembers(team?.id);
  const [adding, setAdding] = useState<"member" | "agent" | null>(null);

  if (loading) return <Loading />;
  if (error) return <LoadError error={error} onRetry={retry} />;
  if (!team) return <Page><div className="card"><Empty icon="users" title="你还不在任何团队里" /></div></Page>;
  const adm = can.configTeam;

  return (
    <Page>
      <PageHead
        title={`成员与数字员工 · ${team.name}`}
        sub={
          adm
            ? undefined
            : `加人、改权限、接入数字员工只有团队管理员能做；你在这个团队是${LEVEL[team.my_level ?? "NONE"].label}成员`
        }
        extra={
          adm && (
            <>
              <Button icon={<Icon name="plus" size={14} />} onClick={() => setAdding("member")}>
                添加成员
              </Button>
              <Button type="primary" icon={<Icon name="bot" size={14} />} onClick={() => setAdding("agent")}>
                接入数字员工
              </Button>
            </>
          )
        }
      />
      <h2 style={{ marginBottom: 10 }}>数字员工</h2>
      {agents.error ? (
        <LoadError error={agents.error} onRetry={() => void agents.refetch()} />
      ) : agents.data && !agents.data.length ? (
        <div className="card">
          <Empty icon="bot" title="还没接入数字员工">
            {adm ? "点右上角「接入数字员工」，从你在 Atlas 里建的数字员工中选" : "等团队管理员接入"}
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
        <h2>成员</h2>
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
      title: `从团队移除「${a.name}」？`,
      content: "项目配置里用它的角色要换一个",
      okText: "移除",
      okButtonProps: { danger: true },
      cancelText: "取消",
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
          <Tag color="red">不可用</Tag>
        ) : a.stats.working ? (
          <Tag color="blue">干活中 {a.stats.working}</Tag>
        ) : (
          <Tag>空闲</Tag>
        )
      }
      desc={a.description || undefined}
      foot={
        !!skills.length && (
          <span className="row" style={{ gap: 6, flexWrap: "wrap" }}>
            技能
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
                label: "去 Atlas 编辑",
                onClick: () => window.open(`${ATLAS_UI_BASE}/agents/${a.atlas_agent_id}`, "_blank", "noreferrer"),
              },
              { key: "remove", label: "从团队移除", danger: true, onClick: remove },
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
      title: `把「${g.subject.name ?? g.subject.id}」移出团队？`,
      content: "TA 在项目里担任的角色要换人。至少保留一个团队管理员。",
      okText: "移出",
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
          { title: "成员", render: (_, m) => <span className="who"><PersonAvatar name={m.name} size={22} />{m.name}</span> },
          { title: "账号", dataIndex: "account", render: (v: string) => <span className="sm muted">{v}</span> },
          { title: "团队权限", width: 160, render: (_, m) => <Tag color={LEVEL[m.level].color}>{LEVEL[m.level].label}</Tag> },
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
          title: "成员",
          render: (_, g) => (
            <span className="who">
              {g.subject.type === "DEPT" ? <Icon name="users" size={16} /> : <PersonAvatar name={g.subject.name ?? "?"} size={22} />}
              {g.subject.name ?? g.subject.id}
              {g.subject.type === "DEPT" && <span className="xs faint">（部门{g.include_sub ? "，含下级" : ""}）</span>}
            </span>
          ),
        },
        {
          title: "团队权限",
          width: 200,
          render: (_, g) => (
            <Select
              size="small"
              style={{ width: 150 }}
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
            <RowActions items={[{ key: "remove", label: "移出团队", danger: true, onClick: () => remove(g) }]} />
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
    <Modal open title={`添加成员 · ${team.name}`} onCancel={onClose} onOk={() => void ok()} okText="添加" confirmLoading={busy} okButtonProps={{ disabled: !picked.length && !pickedDepts.length }}>
      <div className="col" style={{ gap: 12 }}>
        <Select
          mode="multiple"
          showSearch
          filterOption={false}
          placeholder="搜本租户的人：姓名或账号"
          searchValue={q}
          onSearch={(v) => void search(v)}
          onFocus={() => !found.length && void search("")}
          value={picked}
          onChange={setPicked}
          options={found.map((u) => ({ value: u.id, label: `${u.name}（${u.account}）` }))}
          notFoundContent={failed ? <span className="xs warn-text">没有取到人员：{errorText(failed)}</span> : undefined}
          style={{ width: "100%" }}
        />
        <TreeSelect
          multiple
          showSearch
          treeNodeFilterProp="title"
          treeDefaultExpandAll
          placeholder="按部门添加：选一个或几个部门"
          loading={depts.isLoading}
          treeData={tree}
          value={pickedDepts}
          onChange={setPickedDepts}
          notFoundContent={depts.error ? <span className="xs warn-text">没有取到部门：{errorText(depts.error)}</span> : undefined}
          style={{ width: "100%" }}
        />
        {pickedDepts.length > 0 && (
          <Checkbox checked={includeSub} onChange={(e) => setIncludeSub(e.target.checked)}>
            包含下级部门；以后调进这些部门的人自动加入团队
          </Checkbox>
        )}
        <div className="row">
          <span className="sm">团队权限</span>
          <Select
            style={{ width: 160 }}
            value={level}
            onChange={setLevel}
            options={(["WRITE", "READ", "OWNER"] as const).map((l) => ({ value: l, label: LEVEL[l].label }))}
          />
        </div>
        <div className="xs faint">只读的人不能在项目里担任角色</div>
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
      message.success("已接入");
    } catch (e) {
      message.error(errorText(e));
    }
  };
  return (
    <Modal open title={`接入数字员工 · ${team.name}`} onCancel={onClose} footer={<Button onClick={onClose}>完成</Button>} width={600}>
      <div className="sm muted" style={{ marginBottom: 10 }}>
        从你在 Atlas 里建的数字员工中选。它会什么（技能、知识库、模型）在 Atlas 里配
      </div>
      <SearchInput value={typed} onChange={setTyped} placeholder="搜索智能体" style={{ width: "100%", marginBottom: 10 }} />
      {cand.isPending ? (
        <Spin />
      ) : cand.error ? (
        <LoadError error={cand.error} />
      ) : !cand.data?.length ? (
        <div className="sm muted">{q ? "没有找到" : "没有可接入的：先在 Atlas 里建一个数字员工"}</div>
      ) : (
        <div className="col" style={{ gap: 8, maxHeight: 380, overflowY: "auto" }}>
          {cand.data.map((c) => (
            <div key={c.atlas_agent_id} className="pickrow" style={{ cursor: "default" }}>
              <AgentChip name={c.name} size={22} />
              <span className="xs faint grow ellipsis">
                {c.description}
              </span>
              {c.added ? (
                <Tag>已接入</Tag>
              ) : (
                <Button size="small" type="primary" onClick={() => void add(c.atlas_agent_id)}>
                  接入
                </Button>
              )}
            </div>
          ))}
        </div>
      )}
    </Modal>
  );
}
