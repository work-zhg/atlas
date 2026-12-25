"use client";

/**
 * 流程 · 概览：给打开这条流程的人看「这件事现在怎样」—— 流程图（每一步现在怎样、轮到谁、还要填什么，
 * 写在那一步的卡片上，按状态着色），下面是这件事的详情（流程表单）和参与的人。
 *
 * ★ 交付的文件、历史记录不在这里重复：在「文件」「记录」页签。
 * ★ 发起后各步骤都未开始：第一步的负责人先把资料传进来，再点「开始第一步」，数字员工才动手（开始引导在流程图上面）。
 * ★ 详情放在流程图下面、占满整行：流程可能很长，流程图要整行的宽度。
 */
import { usePathParams } from "@atlas/site";
import { errorText } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Upload } from "antd";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState, type ReactNode } from "react";

import { FlowGraph, type NodeState } from "@/components/FlowGraph";
import { FlowHeader } from "@/components/FlowHeader";
import { FormCard, useProcessForm } from "@/components/FormCard";
import { AgentChip, FileChip, Icon, LoadError, Loading, Page, StepNo, Who } from "@/components/ui";
import { api } from "@/lib/api";
import { MATERIALS_DIR, NODE_STATUS, STAGE } from "@/lib/format";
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
          <b className="sm">参与的人</b>
          {Object.entries(s.roles).map(([rk, rn]) => {
            const agent = agentOf({ atlas_agent_id: null, exec_role: rk });
            return (
              <span key={rk} className="row sm" style={{ gap: 6 }}>
                <span className="muted">{rn}</span>
                {(p.roles[rk] ?? []).map((u) => (
                  <Who key={u} name={nameOf(u)} size={18} />
                ))}
                {!(p.roles[rk] ?? []).length && <span className="faint">没配人</span>}
                {agent && <AgentChip name={agent} size={18} />}
              </span>
            );
          })}
          <span className="sp" />
          {can.configFlow && (
            <Link className="sm" href={`/projects/${p.project_id}/config`}>
              去项目配置
            </Link>
          )}
        </div>
      </div>
    </Page>
  );
}

type Flow = ReturnType<typeof useFlow>;

/**
 * 流程图卡片下半截：这一步现在怎样。轮到我做（还要填哪几项）、等我评审的高亮；
 * 别人的只说等谁、谁暂停了；未开始、已完成的卡片上不写。
 */
function nodeNow(n: ProcessNode, mine: Todo[], need: string[], flow: Flow): { now?: ReactNode; mine?: boolean } {
  const { nameOf } = flow;
  const todo = mine.find((t) => t.node_id === n.id);
  if (todo)
    return {
      mine: true,
      now: (
        <>
          <b className="mine-t">等你{STAGE[todo.kind]}评审</b>
          <span className="go">去评审 →</span>
        </>
      ),
    };
  if (n.status === "working") {
    if (n.session.state === "taken_over") return { now: `${nameOf(n.session.taken_by)} 暂停了数字员工，正在自己改` };
    if (!n.i_am_executor) return {};
    return {
      mine: true,
      now: (
        <>
          <b className="mine-t">轮到你</b>
          <div className="faint">{need.length ? `提交评审前还要填 ${need.length} 项：` : "做完提交评审"}</div>
          {!!need.length && (
            <div className="need">
              {need.map((x) => (
                <span key={x}>{x}</span>
              ))}
            </div>
          )}
          <span className="go">去处理 →</span>
        </>
      ),
    };
  }
  if (n.status === "exit_review" || n.status === "admit_review") return { now: `等 ${(n.open_review?.reviewers ?? []).map(nameOf).join("、") || "评审人"} 评审` };
  if (n.status === "exited" || n.status === "returned") return { now: NODE_STATUS[n.status].hint };
  return {};
}

/** 流程级的状态：已结束；刚发起、第一步还没开始时的开始引导 */
function Status({ process: p, flow }: { process: ProcessDetail; flow: Flow }) {
  const s = p.structure;
  const byId = Object.fromEntries(p.nodes.map((n) => [n.id, n]));
  if (p.status !== "running") {
    const done = p.status === "completed";
    return (
      <div className={`now ${done ? "done" : "off"}`}>
        <Icon name={done ? "check" : "stop"} size={18} />
        <div className="grow">
          <b>{done ? "流程完成了" : "流程已终止"}</b>
          <div className="sm muted">文件和记录都保留，只能看不能改</div>
        </div>
      </div>
    );
  }
  const roots = nodeIds(s).filter((n) => isRoot(s, n) && byId[n]?.status === "pending");
  return roots.length ? <StartGuide process={p} roots={roots.map((n) => byId[n]!)} flow={flow} /> : null;
}

/** 刚发起的流程：① 传资料（放进「资料」文件夹）② 开始第一步。不是第一步负责人的看到「等谁开始」 */
function StartGuide({ process: p, roots, flow }: { process: ProcessDetail; roots: ProcessNode[]; flow: Flow }) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const router = useRouter();
  const { nameOf, agentOf } = flow;
  const upload = useUpload(p.id);
  const materials = useSpace(p.id, MATERIALS_DIR);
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
          <b>还没开始</b>
          <div className="sm muted">
            等 {[...new Set(roots.flatMap((n) => n.executors))].map(nameOf).join("、") || "第一步的负责人"} 上传资料、开始第一步
            {p.can_run && "；你也可以先把手上的资料传到「文件」里"}
          </div>
        </div>
      </div>
    );

  return (
    <div className="guide">
      <b style={{ fontSize: 15 }}>开始第一步{roots.length === 1 ? `「${roots[0]!.name}」` : ""}</b>
      <div className="gstep">
        <StepNo n={1} />
        <div className="grow">
          <b>上传参考资料</b>
          <span className="sm muted">　需求文档、现状说明、截图都行，数字员工会先读这些；没有也可以直接开始</span>
          <Upload.Dragger
            multiple
            showUploadList={false}
            style={{ marginTop: 8, background: "var(--bg-1)" }}
            customRequest={({ file, onSuccess }) => void upload(file as File, MATERIALS_DIR).then(() => onSuccess?.({}))}
          >
            <div className="sm muted" style={{ padding: "4px 0" }}>
              把文件拖到这里，或 <a>选择文件</a>
              {!!materials.data?.upload_max_bytes && (
                <div className="xs faint">单个文件不超过 {Math.floor(materials.data.upload_max_bytes / 1024 / 1024)} MB</div>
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
            <b>开始「{n.name}」</b>
            <div className="sm muted">
              {agentOf(n) ?? "数字员工"}会按工作说明开始做；有不清楚的地方会在对话里问你
            </div>
          </div>
          <Button type="primary" loading={busy === n.id} onClick={() => void begin(n.id)}>
            开始第一步
          </Button>
        </div>
      ))}
    </div>
  );
}
