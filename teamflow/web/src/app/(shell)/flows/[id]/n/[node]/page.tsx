"use client";

import { usePathParams } from "@atlas/site";
import { errorText, Rich } from "@atlas/ui";
import { useQueryClient } from "@tanstack/react-query";
import { App, Button, Drawer, Input } from "antd";
import Link from "next/link";
import { useCallback, useMemo, useRef, useState, type ReactNode } from "react";

import { AtlasChatTheme, ThreadConversation, type ConversationStreamState, type Message, type SubmitRun } from "@atlas/chat-ui";
import { ApiError } from "@atlas/web-core";

import { t } from "@/i18n";
import { Decide, Delivered, History, Submit, Workspace, type PanelProps } from "@/components/NodePanel";
import { AgentChip, Empty, Icon, type IconName, LoadError, Loading, NodeStatusTag, StepNo, Who } from "@/components/ui";
import { api } from "@/lib/api";
import { STAGE } from "@/lib/format";
import { useFlow } from "@/lib/flow";
import { useNode } from "@/lib/queries";
import { isRoot, nodeIds, stepNos } from "@/lib/structure";
import type { NodeDetail, ProcessDetail, ProcessNode } from "@/lib/types";

type DrawerKey = "submit" | "out" | "space" | "history";
const DRAWER: Record<DrawerKey, string> = { submit: t("node.submitReview"), out: t("node.deliver"), space: t("node.space"), history: t("node.reviews") };

export default function StepPage() {
  const { id, node: nid } = usePathParams("/flows/[id]/n/[node]");
  const { proc, events, nameOf, agentOf } = useFlow(id);
  const detail = useNode(id, nid);
  const qc = useQueryClient();
  const [drawer, setDrawer] = useState<DrawerKey>("space");
  const [opened, setOpened] = useState(false);
  const show = (k: DrawerKey) => {
    setDrawer(k);
    setOpened(true);
  };

  if (proc.error) return <LoadError error={proc.error} />;
  if (!proc.data) return <Loading />;
  const p = proc.data;
  const node = p.nodes.find((n) => n.id === nid);
  if (!node) return <LoadError error={new ApiError(404, "NOT_FOUND", t("node.missing"))} />;
  const s = p.structure;
  const no = stepNos(s);
  const agent = agentOf(node);
  const lastReturn = [...(events.data ?? [])].reverse().find((e) => e.node_id === nid && (e.type === "node.returned" || e.type === "node.started"));
  const canSubmit = node.i_am_executor && p.status === "running" && node.status === "working";
  const review = node.open_review;
  const panel: PanelProps = { process: p, node, detail: detail.data, nameOf, agent };
  const nReviews = detail.data?.reviews.length ?? 0;
  const tool = (k: DrawerKey, icon: IconName, extra?: ReactNode) => (
    <Button size="small" type="text" icon={<Icon name={icon} size={14} />} onClick={() => show(k)}>
      {DRAWER[k]}
      {extra}
    </Button>
  );

  return (
    <div className="steppage">
      <div className="stephead">
        <div className="row" style={{ gap: 12, minWidth: 0 }}>
          <Link href={`/flows/${p.id}`} className="row sm" style={{ gap: 4, whiteSpace: "nowrap" }}>
            <Icon name="left" size={14} />
            {p.title}
          </Link>
          <span className="faint">|</span>
          <nav className="stepper" aria-label={t("node.steps")}>
            {nodeIds(s).map((x, i) => {
              const n = p.nodes.find((y) => y.id === x);
              return (
                <span key={x} className="row" style={{ gap: 6 }}>
                  {i > 0 && <span className="ln" />}
                  <Link href={`/flows/${p.id}/n/${x}`} className="s" aria-current={x === nid ? "step" : undefined}>
                    <StepNo n={no[x]} status={n?.status} />
                    {s.nodes[x]!.name}
                  </Link>
                </span>
              );
            })}
          </nav>
        </div>
        <div className="row" style={{ marginTop: 10, flexWrap: "wrap" }}>
          <h2 style={{ whiteSpace: "nowrap" }}>{node.name}</h2>
          <NodeStatusTag status={node.status} />
          {node.round > 1 && <span className="rtag">{t("node.round", { round: node.round })}</span>}
          <span className="sm muted row" style={{ gap: 6, marginLeft: 6 }}>
            {t("node.owners")}
            {node.executors.map((u) => (
              <Who key={u} name={nameOf(u)} size={18} />
            ))}
            {!node.executors.length && <span className="faint">{t("node.noOwner")}</span>}
            {agent && (
              <>
                +
                <AgentChip name={agent} size={18} />
              </>
            )}
          </span>
          <span className="sp" />
          {tool("space", "folder")}
          {!canSubmit && tool("out", "file")}
          {tool("history", "clock", !!nReviews && <span className="badge">{nReviews}</span>)}
          {canSubmit && (
            <Button size="small" type="primary" icon={<Icon name="send" size={13} />} onClick={() => show("submit")}>
              {t("node.submitReview")}
            </Button>
          )}
        </div>
        {lastReturn?.type === "node.returned" && node.status === "working" && (
          <div className="banner danger" style={{ marginTop: 10 }}>
            <Icon name="retry" size={15} />
            <div>
              <Rich>{t.rich("node.returnedBanner", { b: (said) => <b>{said}</b>, actor: nameOf(lastReturn.actor), name: s.nodes[String(lastReturn.data.by)]?.name })}</Rich>
              {String(lastReturn.data.comment ?? "")}
            </div>
          </div>
        )}
        {node.session.state === "taken_over" && node.status === "working" && <Paused process={p} node={node} nameOf={nameOf} agent={agent} />}
      </div>
      {review && !review.i_can_vote && (
        <div className="ready wait">
          <Icon name="clock" size={15} />
          {t("node.reviewing", { stage: STAGE[review.stage], names: review.reviewers.map(nameOf).join(t("common.listSeparator")) || t("panel.reviewers") })}
          {review.stage === "exit" && t("node.reviewingPaused")}
        </div>
      )}
      {review?.i_can_vote && (
        <div className="reviewdock">
          <Decide {...panel} stage={review.stage} />
        </div>
      )}
      <div className="nodechat">
        <Conversation process={p} node={node} detail={detail.data} agent={agent} nameOf={nameOf} />
      </div>
      <Drawer
        open={opened}
        onClose={() => setOpened(false)}
        title={DRAWER[drawer]}
        width={drawer === "history" ? 460 : 520}
        destroyOnHidden
        extra={
          drawer === "space" ? (
            <span className="row" style={{ gap: 8 }}>
              <Link href={`/flows/${p.id}/space`} className="row sm" style={{ gap: 4 }}>
                <Icon name="folder" size={14} />
                {t("node.openInFiles")}
              </Link>
              <Button size="small" type="text" aria-label={t("common.refresh")} icon={<Icon name="refresh" size={14} />} onClick={() => void qc.invalidateQueries({ queryKey: ["process", p.id, "space"] })} />
            </span>
          ) : drawer === "submit" && node.round > 1 ? (
            <span className="rtag">{t("node.round", { round: node.round })}</span>
          ) : null
        }
      >
        {drawer === "submit" && <Submit {...panel} onDone={() => setOpened(false)} />}
        {drawer === "out" && <Delivered {...panel} />}
        {drawer === "space" && <Workspace {...panel} />}
        {drawer === "history" && <History {...panel} />}
      </Drawer>
    </div>
  );
}

function useNodeAction(process: ProcessDetail, node: ProcessNode) {
  const { message } = App.useApp();
  const qc = useQueryClient();
  const [busy, setBusy] = useState(false);
  const act = async (fn: () => Promise<unknown>) => {
    setBusy(true);
    try {
      await fn();
      await qc.invalidateQueries({ queryKey: ["process", process.id] });
      await qc.invalidateQueries({ queryKey: ["node", process.id, node.id] });
    } catch (e) {
      message.error(errorText(e));
    } finally {
      setBusy(false);
    }
  };
  return { busy, act };
}

function Paused({ process: p, node, nameOf, agent }: { process: ProcessDetail; node: ProcessNode; nameOf: (id: string | null | undefined) => string; agent: string | null }) {
  const { busy, act } = useNodeAction(p, node);
  const [note, setNote] = useState("");
  return (
    <div className="banner warn" style={{ marginTop: 10 }}>
      <Icon name="stop" size={15} />
      <div className="grow">
        <b>{t("node.paused", { who: nameOf(node.session.taken_by), agent: agent ?? t("common.digitalEmployee") })}</b>
        {node.i_am_executor ? (
          <>
            <Rich>{t.rich("node.pausedMine", { a: (said) => <Link href={`/flows/${p.id}/space?dir=${encodeURIComponent(node.name)}`}>{said}</Link> })}</Rich>
            <div className="row" style={{ marginTop: 8 }}>
              <Input
                size="small"
                value={note}
                onChange={(e) => setNote(e.target.value)}
                maxLength={2000}
                placeholder={t("node.handbackHint")}
              />
              <Button
                size="small"
                type="primary"
                icon={<Icon name="play" size={13} />}
                loading={busy}
                onClick={() => void act(() => api.post(`/processes/${p.id}/nodes/${node.id}/handback`, { note }).then(() => setNote("")))}
              >
                {t("node.handback")}
              </Button>
            </div>
          </>
        ) : (
          t("node.pausedOther")
        )}
      </div>
    </div>
  );
}

function RoundLine({ round, note }: { round: number; note: string | null }) {
  return (
    <div className="syscard">
      <div className="row" style={{ gap: 6 }}>
        <Icon name="retry" size={13} />
        <b>{t("node.round", { round })}</b>
        {note ? <span className="grow">{t("node.returnNote", { note })}</span> : <span className="faint">{t("node.redoNote")}</span>}
      </div>
    </div>
  );
}

function Conversation({
  process: p,
  node,
  detail,
  agent,
  nameOf,
}: {
  process: ProcessDetail;
  node: ProcessNode;
  detail: NodeDetail | undefined;
  agent: string | null;
  nameOf: (id: string | null | undefined) => string;
}) {
  const { busy, act } = useNodeAction(p, node);
  const qc = useQueryClient();
  const thread = node.session.thread_id;
  const mine = node.i_am_executor;

  const seen = useRef({ running: false, files: 0 });
  const onStreamState = useCallback(
    (st: ConversationStreamState) => {
      const prev = seen.current;
      if (st.filesWritten !== prev.files || (prev.running && !st.running))
        void qc.invalidateQueries({ queryKey: ["process", p.id, "space"] });
      seen.current = { running: st.running, files: st.filesWritten };
    },
    [qc, p.id],
  );

  const submitRun = useMemo<SubmitRun>(
    () => async (input) => {
      const r = await api.post(`/processes/${p.id}/nodes/${node.id}/messages`, {
        content: input.content,
        idempotency_key: input.idempotencyKey,
      });
      return { run_id: r.run_id, message_id: "", status: "queued" };
    },
    [p.id, node.id],
  );

  const instructions = detail?.instructions;
  const renderUserMessage = useMemo(() => {
    const byRun = new Map((instructions ?? []).filter((i) => i.run_id).map((i) => [i.run_id!, i]));
    return (_m: Message, _text: string, runId: string | null): ReactNode | undefined => {
      const ins = runId ? byRun.get(runId) : undefined;
      if (ins?.kind === "kickoff") return null;
      if (ins?.kind === "revise") return <RoundLine round={ins.round} note={ins.note} />;
      return undefined;
    };
  }, [instructions]);

  const reviewers = (node.open_review?.reviewers ?? []).map(nameOf).join(t("common.listSeparator"));
  const hint = (() => {
    if (p.status !== "running") return t("chat.closed", { state: p.status === "completed" ? t("common.completed") : t("flow.isTerminated") });
    if (node.status === "exit_review") return t("node.waitReview", { reviewers: reviewers || t("panel.reviewers") });
    if (node.status === "exited" || node.status === "passed") return t("node.done");
    if (node.status === "returned") return t("node.waitRedo");
    if (node.session.state === "taken_over") return t("node.pausedByNote", { who: nameOf(node.session.taken_by) });
    if (!mine) return t("node.viewOnly", { names: node.executors.map(nameOf).join(t("common.listSeparator")) || "—" });
    return undefined;
  })();

  if (thread)
    return (
      <AtlasChatTheme style={{ flex: 1, minHeight: 0, borderRadius: 0 }}>
        <ThreadConversation
          key={thread}
          threadId={thread}
          hideHeader
          hideModePicker
          readOnly={!node.session.can_send}
          readOnlyHint={hint}
          submitRun={submitRun}
          renderUserMessage={renderUserMessage}
          onStreamState={onStreamState}
          placeholder={t("chat.placeholder", { agent: agent ?? t("common.digitalEmployee") })}
          denied={
            <Empty icon="lock" title={t("chat.noAccess")}>
              {t("chat.noAccessNote")}
            </Empty>
          }
          failureHint={t("chat.modelNote")}
        />
      </AtlasChatTheme>
    );
  if (node.status === "pending") {
    if (!isRoot(p.structure, node.id))
      return <Empty icon="clock" title={t("node.notStarted")}>{t("node.startsAfter", { extra: p.structure.nodes[node.id]?.admit ? t("node.andYouApproved") : "", agent: agent ?? t("common.digitalEmployee") })}</Empty>;
    return (
      <Empty icon="play" title={t("node.notStarted")}>
        <Rich>{t.rich("node.uploadFirst", { a: (said) => <Link href={`/flows/${p.id}/space?dir=${encodeURIComponent(p.materials_dir)}`}>{said}</Link>, agent: agent ?? t("common.digitalEmployee") })}</Rich>
        {mine && p.status === "running" ? (
          <div style={{ marginTop: 12 }}>
            <Button type="primary" loading={busy} onClick={() => void act(() => api.post(`/processes/${p.id}/nodes/${node.id}/begin`))}>
              {t("node.start")}
            </Button>
          </div>
        ) : (
          <div style={{ marginTop: 8 }}>{t("node.waitStart", { names: node.executors.map(nameOf).join(t("common.listSeparator")) || t("node.theOwner") })}</div>
        )}
      </Empty>
    );
  }
  if (node.status === "admit_review") return <Empty icon="shield" title={t("node.waitEntry")}>{t("node.startsAfterEntry")}</Empty>;
  return <Empty icon="chat" title={t("chat.none")} />;
}
