"use client";

import { usePathParams } from "@atlas/site";
import { CountFilter, DataTable, ListToolbar, PageHead, SearchInput, useDebounced, usePaging } from "@atlas/ui";
import { Button, Checkbox, Select } from "antd";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { t } from "@/i18n";
import { StartFlowModal } from "@/components/StartFlowModal";
import {
  AgentChip,
  Empty,
  Icon,
  LoadError,
  Loading,
  NodeStatusTag,
  Page,
  ProcessStatusTag,
  ProgressBar,
  useNameOf,
  Who,
} from "@/components/ui";
import { dt, since, STAGE_INLINE } from "@/lib/format";
import { useProcesses, useProject, useTeamAgents, type ProcessFilter } from "@/lib/queries";
import { useCan, useFollowTeam } from "@/lib/team";
import type { ProcessRow } from "@/lib/types";

const DONE = new Set(["pending", "passed"]);

export default function ProjectFlows() {
  const { id } = usePathParams("/projects/[id]");
  const router = useRouter();
  const project = useProject(id);
  useFollowTeam(project.data?.team_id);
  const can = useCan();
  const [status, setStatus] = useState("running");
  const [tpl, setTpl] = useState<string>("all");
  const [mineOnly, setMineOnly] = useState(false);
  const [keyword, setKeyword] = useState("");
  const q = useDebounced(keyword.trim(), 300);
  const filter: ProcessFilter = {
    status: status === "all" ? undefined : status,
    template_id: tpl === "all" ? undefined : tpl,
    mine: mineOnly || undefined,
    q,
  };
  const { page, pagination } = usePaging(JSON.stringify(filter));
  const rows = useProcesses(id, filter, page);
  const agents = useTeamAgents(project.data?.team_id);
  const [starting, setStarting] = useState(false);
  const list = rows.data?.data ?? [];
  const nameOf = useNameOf(list.flatMap((r) => [r.started_by, ...r.nodes.flatMap((n) => n.executors)]));

  if (project.error) return <LoadError error={project.error} onRetry={() => void project.refetch()} />;
  if (!project.data) return <Loading />;
  const p = project.data;
  const tplName = Object.fromEntries(p.bindings.map((b) => [b.template.id, b.template.name]));
  const agentName = Object.fromEntries((agents.data ?? []).map((a) => [a.atlas_agent_id, a.name]));
  const current = (r: ProcessRow) => {
    const act = r.nodes.filter((n) => !DONE.has(n.status));
    return act.length ? act : r.nodes.slice(0, 1);
  };

  const columns = [
    {
      title: t("flow.flow"),
      width: 300,
      render: (_: unknown, r: ProcessRow) => (
        <>
          <span className="mono muted">{r.code}</span> <b>{r.title}</b>
          <div className="row" style={{ gap: 6, marginTop: 3, flexWrap: "wrap" }}>
            {r.todos.map((todo) => (
              <span key={todo.node_id + todo.kind} className="rtag exit">
                {t("project.waitYouReview", { stage: STAGE_INLINE[todo.kind] })}
              </span>
            ))}
            <span className="xs faint">
              {t("project.startedBy", { user: nameOf(r.started_by), template: tplName[r.template_id] ?? "—" })}
            </span>
          </div>
        </>
      ),
    },
    {
      title: t("project.progress"),
      render: (_: unknown, r: ProcessRow) => {
        if (r.status !== "running") return <ProcessStatusTag status={r.status} />;
        const passed = r.nodes.filter((n) => n.status === "passed").length;
        const cur = current(r);
        if (cur.every((n) => n.status === "pending"))
          return (
            <span className="row" style={{ gap: 6 }}>
              <NodeStatusTag status="pending" />
              <span className="sm muted">{t("project.waitFirst")}</span>
            </span>
          );
        return (
          <span className="row" style={{ flexWrap: "wrap", gap: 8 }}>
            {cur
              .filter((n) => n.status !== "pending")
              .map((n) => (
                <span key={n.id} className="row" style={{ gap: 4 }}>
                  <span className="sm">{n.name}</span>
                  <NodeStatusTag status={n.status} />
                </span>
              ))}
            <span className="xs muted">
              {passed} / {r.nodes.length}
            </span>
            <ProgressBar nodes={r.nodes} />
          </span>
        );
      },
    },
    {
      title: t("project.owners"),
      width: 220,
      render: (_: unknown, r: ProcessRow) => {
        if (r.status !== "running") return <span className="faint sm">—</span>;
        const cur = current(r);
        const people = [...new Set(cur.flatMap((n) => n.executors))];
        const bots = [...new Set(cur.map((n) => (n.atlas_agent_id ? agentName[n.atlas_agent_id] : undefined)).filter((x): x is string => !!x))];
        return (
          <span className="row sm" style={{ flexWrap: "wrap", gap: 6 }}>
            {people.map((u) => (
              <Who key={u} name={nameOf(u)} size={18} />
            ))}
            {bots.map((b) => (
              <AgentChip key={b} name={b} size={18} />
            ))}
          </span>
        );
      },
    },
    {
      title: t("project.updated"),
      width: 100,
      render: (_: unknown, r: ProcessRow) => (
        <span className="xs muted" title={dt(r.updated_at ?? r.started_at)}>
          {since(r.updated_at ?? r.started_at)}
        </span>
      ),
    },
  ];

  return (
    <Page>
      <PageHead
        title={p.name}
        sub={p.description ?? undefined}
        extra={
          can.run && (
            <Button type="primary" icon={<Icon name="plus" size={14} />} onClick={() => setStarting(true)}>
              {t("flow.new")}
            </Button>
          )
        }
      />
      <ListToolbar>
        <SearchInput value={keyword} onChange={setKeyword} placeholder={t("flow.searchTitle")} />
        <CountFilter
          value={status}
          onChange={setStatus}
          options={[
            { value: "running", label: t("common.inProgress") },
            { value: "completed", label: t("common.completed") },
            { value: "terminated", label: t("flow.isTerminated") },
            { value: "all", label: t("common.all") },
          ]}
        />
        {p.bindings.length > 1 && (
          <Select
            style={{ width: 180 }}
            value={tpl}
            onChange={setTpl}
            options={[{ value: "all", label: t("flow.allTemplates") }, ...p.bindings.map((b) => ({ value: b.template.id, label: b.template.name }))]}
          />
        )}
        <Checkbox checked={mineOnly} onChange={(e) => setMineOnly(e.target.checked)}>
          {t("flow.mineOnly")}
        </Checkbox>
      </ListToolbar>
      {rows.error ? (
        <LoadError error={rows.error} onRetry={() => void rows.refetch()} />
      ) : rows.data && !list.length ? (
        <div className="card">
          <Empty icon="share" title={q ? t("flow.noTitleMatch") : mineOnly ? t("flow.noneMine") : t("flow.noneOfKind")}>
            {p.bindings.length ? (
              can.run ? (
                <Button type="primary" style={{ marginTop: 8 }} onClick={() => setStarting(true)}>
                  {t("flow.new")}
                </Button>
              ) : (
                t("flow.writersCanStart")
              )
            ) : can.configFlow ? (
              <Button style={{ marginTop: 8 }} onClick={() => router.push(`/projects/${p.id}/config`)}>
                {t("project.goLink")}
              </Button>
            ) : (
              t("project.waitTemplates")
            )}
          </Empty>
        </div>
      ) : (
        <DataTable
          rowKey="id"
          loading={rows.isPending}
          columns={columns}
          dataSource={list}
          pagination={pagination(rows.data?.total)}
          rowClassName={(r) => (r.todos.length ? "row-todo" : "")}
          onOpen={(r) => router.push(`/flows/${r.id}`)}
        />
      )}
      {starting && <StartFlowModal project={p} onClose={() => setStarting(false)} />}
    </Page>
  );
}
