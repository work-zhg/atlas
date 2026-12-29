"use client";

import { usePathParams } from "@atlas/site";
import { errorText, Rich } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Upload } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";

import { t } from "@/i18n";
import { FlowGraph, type NodeState } from "@/components/FlowGraph";
import { FlowHeader } from "@/components/FlowHeader";
import { FormCard, useProcessForm } from "@/components/FormCard";
import { AgentChip, FileChip, Icon, LoadError, Loading, Page, StepNo, Who } from "@/components/ui";
import { api } from "@/lib/api";
import { NODE_STATUS, STAGE_INLINE } from "@/lib/format";
import { useFlow, useUpload } from "@/lib/flow";
import { useSpace, useTodos } from "@/lib/queries";
import { isRoot, nodeIds } from "@/lib/structure";
import { useCan } from "@/lib/team";
import type { ProcessDetail, ProcessNode, Todo } from "@/lib/types";

export default function FlowOverview() {
  const { id } = usePathParams("/flows/[id]");
  const flow = useFlow(id);
  const { proc, nameOf, agentOf, version } = flow;
  const todos = useTodos();
  const form = useProcessForm(id);
  const can = useCan();

  if (proc.error) return <LoadError error={proc.error} onRetry={() => void proc.refetch()} />;
  if (!proc.data) return <Loading />;
  const p = proc.data;
  const s = p.structure;
  const mine = (todos.data ?? []).filter((t) => t.process_id === p.id);
  const labelOf = (key: string) => form.data?.fields.find((f) => f.key === key)?.label ?? key;
  const states: Record<string, NodeState> = Object.fromEntries(
    p.nodes.map((n) => {
      const now = p.status === "running" ? nodeNow(n, mine, (form.data?.missing[n.id] ?? []).map(labelOf), flow) : {};
      return [n.id, { status: n.status, round: n.round, agent: agentOf(n), people: n.executors.map((u) => ({ id: u, name: nameOf(u) })), ...now }];
    }),
  );

  return (
    <Page>
      <FlowHeader process={p} tab="overview" version={version} nameOf={nameOf} />

      <Status process={p} flow={flow} />

      <div className="card" style={{ marginTop: 14 }}>
        <FlowGraph structure={s} states={states} href={(nid) => `/flows/${p.id}/n/${nid}`} />
      </div>

      <FormCard process={p} />

      <div className="card pad" style={{ marginTop: 14 }}>
        <div className="row" style={{ flexWrap: "wrap", gap: "6px 18px" }}>
          <b className="sm">{t("flow.people")}</b>
          {Object.entries(s.roles).map(([rk, rn]) => {
            const agent = agentOf({ atlas_agent_id: null, exec_role: rk });
            return (
              <span key={rk} className="row sm" style={{ gap: 6 }}>
                <span className="muted">{rn}</span>
                {(p.roles[rk] ?? []).map((u) => (
                  <Who key={u} name={nameOf(u)} size={18} />
                ))}
                {!(p.roles[rk] ?? []).length && <span className="faint">{t("node.noOwner")}</span>}
                {agent && <AgentChip name={agent} size={18} />}
              </span>
            );
          })}
          <span className="sp" />
          {can.configFlow && (
            <Link className="sm" href={`/projects/${p.project_id}/config`}>
              {t("project.goConfig")}
            </Link>
          )}
        </div>
      </div>
    </Page>
  );
}

type Flow = ReturnType<typeof useFlow>;

function nodeNow(n: ProcessNode, mine: Todo[], need: string[], flow: Flow): { now?: ReactNode; mine?: boolean } {
  const { nameOf } = flow;
  const todo = mine.find((t) => t.node_id === n.id);
  if (todo)
    return {
      mine: true,
      now: (
        <>
          <b className="mine-t">{t("flow.waitYouReview", { stage: STAGE_INLINE[todo.kind] })}</b>
          <span className="go">{t("flow.goReview")}</span>
        </>
      ),
    };
  if (n.status === "working") {
    if (n.session.state === "taken_over") return { now: t("flow.pausedEditing", { who: nameOf(n.session.taken_by) }) };
    if (!n.i_am_executor) return {};
    return {
      mine: true,
      now: (
        <>
          <b className="mine-t">{t("flow.yourTurn")}</b>
          <div className="faint">{need.length ? t("flow.toFill", { count: need.length }) : t("flow.submitWhenDone")}</div>
          {!!need.length && (
            <div className="need">
              {need.map((x) => (
                <span key={x}>{x}</span>
              ))}
            </div>
          )}
          <span className="go">{t("flow.goHandle")}</span>
        </>
      ),
    };
  }
  if (n.status === "exit_review" || n.status === "admit_review") return { now: t("flow.waitReview", { names: (n.open_review?.reviewers ?? []).map(nameOf).join(t("common.listSeparator")) || t("panel.reviewers") }) };
  if (n.status === "exited" || n.status === "returned") return { now: NODE_STATUS[n.status].hint };
  return {};
}

function Status({ process: p, flow }: { process: ProcessDetail; flow: Flow }) {
  const s = p.structure;
  const byId = Object.fromEntries(p.nodes.map((n) => [n.id, n]));
  if (p.status !== "running") {
    const done = p.status === "completed";
    return (
      <div className={`now ${done ? "done" : "off"}`}>
        <Icon name={done ? "check" : "stop"} size={18} />
        <div className="grow">
          <b>{done ? t("flow.completed") : t("flow.terminated")}</b>
          <div className="sm muted">{t("flow.keptReadOnly")}</div>
        </div>
      </div>
    );
  }
  const roots = nodeIds(s).filter((n) => isRoot(s, n) && byId[n]?.status === "pending");
  return roots.length ? <StartGuide process={p} roots={roots.map((n) => byId[n]!)} flow={flow} /> : null;
}

function StartGuide({ process: p, roots, flow }: { process: ProcessDetail; roots: ProcessNode[]; flow: Flow }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const router = useRouter();
  const { nameOf, agentOf } = flow;
  const upload = useUpload(p.id);
  const materials = useSpace(p.id, p.materials_dir);
  const files = (materials.data?.entries ?? []).filter((e) => !e.is_dir);
  const [busy, setBusy] = useState<string>();
  const mineRoots = roots.filter((n) => n.i_am_executor);

  const begin = async (nid: string) => {
    setBusy(nid);
    try {
      await api.post(`/processes/${p.id}/nodes/${nid}/begin`);
      await qc.invalidateQueries({ queryKey: ["process", p.id] });
      router.push(`/flows/${p.id}/n/${nid}`);
    } catch (e) {
      message.error(errorText(e));
      setBusy(undefined);
    }
  };

  if (!mineRoots.length)
    return (
      <div className="now">
        <Icon name="clock" size={18} />
        <div className="grow">
          <b>{t("node.notStarted")}</b>
          <div className="sm muted">
            {t("flow.waitFirst", { names: [...new Set(roots.flatMap((n) => n.executors))].map(nameOf).join(t("common.listSeparator")) || t("flow.firstOwner"), more: p.can_run ? t("flow.uploadYours") : "" })}
          </div>
        </div>
      </div>
    );

  return (
    <div className="guide">
      <b style={{ fontSize: 15 }}>{roots.length === 1 ? t("flow.startFirstNamed", { name: t("text.quoted", { name: roots[0]!.name }) }) : t("flow.startFirst")}</b>
      <div className="gstep">
        <StepNo n={1} />
        <div className="grow">
          <b>{t("flow.uploadMaterials")}</b>
          <span className="sm muted">　{t("flow.materialsNote")}</span>
          <Upload.Dragger
            multiple
            showUploadList={false}
            style={{ marginTop: 8, background: "var(--bg-1)" }}
            customRequest={({ file, onSuccess }) => void upload(file as File, p.materials_dir).then(() => onSuccess?.({}))}
          >
            <div className="sm muted" style={{ padding: "4px 0" }}>
              <Rich>{t.rich("flow.dropFiles", { a: (said) => <a>{said}</a> })}</Rich>
              {!!materials.data?.upload_max_bytes && (
                <div className="xs faint">{t("flow.maxSize", { size: Math.floor(materials.data.upload_max_bytes / 1024 / 1024) })}</div>
              )}
            </div>
          </Upload.Dragger>
          {!!files.length && (
            <div style={{ marginTop: 6 }}>
              {files.map((f) => (
                <FileChip key={f.path} processId={p.id} path={f.path} />
              ))}
            </div>
          )}
        </div>
      </div>
      {mineRoots.map((n) => (
        <div key={n.id} className="gstep">
          <StepNo n={2} />
          <div className="grow">
            <b>{t("flow.start", { name: n.name })}</b>
            <div className="sm muted">
              {t("flow.startNote", { agent: agentOf(n) ?? t("common.digitalEmployee") })}
            </div>
          </div>
          <Button type="primary" loading={busy === n.id} onClick={() => void begin(n.id)}>
            {t("flow.startFirst")}
          </Button>
        </div>
      ))}
    </div>
  );
}
