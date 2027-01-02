"use client";

import { copyText, errorText, Icon, Rich } from "@atlas/ui";
import type { ChatRef } from "@atlas/web-core";
import { Alert, App, Button, Skeleton, Tag } from "antd";
import { Fragment, useContext, useEffect, useRef, type ReactNode } from "react";

import { t } from "../i18n";
import { useRunTrace } from "../api/runs";
import type { Message } from "../api/types";
import { Markdown } from "../components/Markdown";
import { relativeTime } from "../lib/format";
import { awaitsConfirm, endedWithoutAnswer, orderOf, planConversation, refsOf, textOf, timelineEntries, type ConversationEntry, type Said } from "../lib/conversation";
import type { AgentModeData, ApprovalMode, TaskDraft } from "../lib/events";
import { byTurn, LIVE_TURN } from "../lib/turns";
import { APPROVAL_MODE_LABEL, cliModeLabel, mcpDriftText } from "../lib/labels";
import {
  isStreamDone,
  type Notice,
  type RunState,
  type SubagentRun,
  type TimelineItem,
  type ToolCall,
} from "../lib/run-reducer";
import { loadedLabels, progressOf, type Progress } from "../lib/progress";
import { avatarBackground, avatarLetter } from "../lib/avatar";
import { ReferenceChip } from "../references/ReferenceChip";
import refStyles from "../references/references.module.css";
import { ApprovalCard } from "./ApprovalCard";
import { ChartCard } from "./chart/ChartCard";
import { CompactionDivider } from "./CompactionDivider";
import styles from "./chat.module.css";
import { QuestionCard } from "./QuestionCard";
import { TakeoverCard } from "./TakeoverCard";
import { SubAgentCard } from "./SubAgentCard";
import { MessageActions } from "./MessageActions";
import { Steps } from "./Steps";
import { TaskDraftCard } from "./taskDraft";
import { TaskNoticeCard } from "./TaskNoticeCard";
import { ProgressLine, ThinkingBlock } from "./ThinkingBlock";
import { TodoCard } from "./TodoCard";

interface Props {
  messages: Message[];
  loading: boolean;
  hasMore: boolean;
  loadingMore: boolean;
  onLoadMore: () => void;
  live?: RunState;
  liveRunId?: string;
  agentName: string;
  agentAvatarKey: string;
  agentId?: string;
  reconnecting: boolean;
  streamError: Error | null;
  threadId: string;
  feedback?: boolean;
  onRegenerate?: () => void;
  onSay?: OnSay;
  onReuse?: (text: string, refs: ChatRef[]) => void;
  failureHint?: ReactNode;
  renderUserMessage?: (message: Message, text: string, runId: string | null) => ReactNode | undefined;
  slowStart?: boolean;
  queued?: Progress;
  asked?: Message;
  attached?: AttachedCard[];
}

type OnSay = (text: string) => void;

export interface AttachedCard {
  key: string;
  at: string;
  card: ReactNode;
}

const NOTHING_ATTACHED: AttachedCard[] = [];

function Attached({ cards }: { cards: AttachedCard[] | undefined }) {
  return cards?.map(({ key, card }) => <Fragment key={key}>{card}</Fragment>);
}

function startedRuns(entries: ConversationEntry[], showLive: boolean, liveRunId: string | undefined): Map<string, string> {
  const out = new Map<string, string>();
  entries.forEach((e, i) => {
    if (e.kind !== "user") return;
    const next = entries[i + 1];
    const run = next ? (next.kind === "assistant" ? next.message.run_id : null) : showLive ? liveRunId : null;
    if (run) out.set(e.message.id, run);
  });
  return out;
}

function SpokenText({ said }: { said: Said[] }) {
  return said.map((one, i) =>
    one.kind === "input" ? (
      <Interjected key={one.message.id} content={one.message.content} />
    ) : (
      // eslint-disable-next-line react/no-array-index-key -- 段序即身份，段不会重排
      <Markdown key={i} className={i === said.length - 1 ? styles.prose : `${styles.prose} ${styles.proseAside}`}>
        {one.text}
      </Markdown>
    ),
  );
}

function Interjected({ content }: { content: Message["content"] }) {
  return (
    <div className={styles.interjected}>
      <UserBubble text={textOf(content)} refs={refsOf(content)} />
    </div>
  );
}

function LiveItem({
  turn,
  item,
  live,
  root,
  isLast,
  streaming,
}: {
  turn: string;
  item: TimelineItem;
  live: RunState;
  root: RunState;
  isLast: boolean;
  streaming: boolean;
}) {
  switch (item.kind) {
    case "text": {
      const text = live.blocks[item.block] ?? "";
      if (!text) return null;
      return (
        <Markdown className={isLast ? styles.prose : `${styles.prose} ${styles.proseAside}`}>
          {text}
        </Markdown>
      );
    }
    case "input": {
      const taken = live.inputs[item.id];
      return taken ? <Interjected content={taken.content as unknown as Message["content"]} /> : null;
    }
    case "thinking": {
      const block = live.thinking[item.block];
      return block ? <ThinkingBlock id={`${turn}/thinking:${item.block}`} block={block} live={streaming} /> : null;
    }
    case "tool":
      return null;
    case "subagent": {
      const run = live.subagents.find((s) => s.runId === item.runId);
      if (!run) return null;
      const subId = live.subRunOf[run.runId];
      const held = streaming && run.status === "running" && awaitsConfirm(run.runId, live, root);
      return <SubRun run={run} sub={subId ? root.subRuns[subId] : undefined} root={root} streaming={streaming} held={held} />;
    }
    case "approval": {
      const approval = live.approvals.find((a) => a.approvalId === item.approvalId);
      if (!approval) return null;
      const waiting = root.pendingApprovals.some((a) => a.approvalId === item.approvalId);
      if (approval.kind === "question") {
        return (
          <QuestionCard
            approval={approval}
            waiting={waiting}
            answered={live.answers[approval.approvalId]}
          />
        );
      }
      if (approval.kind === "takeover") {
        return (
          <TakeoverCard
            approval={approval}
            waiting={waiting}
            settled={live.takeovers[approval.approvalId]}
          />
        );
      }
      return <ApprovalCard approval={approval} waiting={waiting} order={orderOf(approval, live, root)} />;
    }
    case "todos":
      return live.todos.length > 0 ? <TodoCard todos={live.todos} /> : null;
    case "compaction": {
      const mark = live.compactions.find((c) => c.seq === item.seq);
      return mark ? <CompactionDivider mark={mark} /> : null;
    }
    case "mode": {
      const mode = live.modes[item.runId];
      return mode ? <ModeBadge mode={mode} /> : null;
    }
    case "notice": {
      const notice = live.notices.find((n) => n.seq === item.seq);
      return notice ? <NoticeRow notice={notice} /> : null;
    }
  }
}

interface Who {
  name: string;
  avatarKey: string;
  agentId?: string;
}

function TurnHead({ name, avatarKey, agentId, children }: Who & { children?: ReactNode }) {
  return (
    <div className={styles.msgHead}>
      <span className={styles.agentAvatar} style={{ background: avatarBackground(avatarKey, agentId) }} aria-hidden="true">
        {avatarLetter(name)}
      </span>
      <span className={styles.msgName}>{name}</span>
      {children}
    </div>
  );
}

function NoticeRow({ notice }: { notice: Notice }) {
  if (notice.type === "stage.completed") {
    return (
      <div className={styles.modeBadge}>
        <Icon name="spark" size={13} />
        {t("notice.loaded")}
        {loadedLabels(notice.data).map((label) => (
          <Tag key={label} style={{ marginInlineEnd: 0 }}>{label}</Tag>
        ))}
      </div>
    );
  }
  if (notice.type === "skill.loaded") {
    return (
      <div className={styles.modeBadge}>
        <Icon name="spark" size={13} />
        {t("notice.loadSkill")} <Tag style={{ marginInlineEnd: 0 }}>{notice.data.slug}</Tag>
        <span className={styles.modeHint}>v{notice.data.version}</span>
      </div>
    );
  }
  if (notice.type === "skill.skipped") {
    return (
      <div className={styles.modeBadge}>
        <Icon name="warn" size={13} />
        {t("common.skill")} <Tag color="error" style={{ marginInlineEnd: 0 }}>{notice.data.slug} v{notice.data.version}</Tag>
        <span className={styles.modeHint}>
          {notice.data.reason === "revoked" ? t("notice.skillRevoked") : t("notice.skillNotLoaded", { reason: notice.data.reason })}
        </span>
      </div>
    );
  }
  if (notice.type === "knowledge.skipped") {
    const [what, skipped] = notice.data.set_ids
      ? [t("notice.knowledgeCollection"), notice.data.set_ids]
      : [t("common.knowledgeBase"), notice.data.dataset_ids ?? []];
    return (
      <div className={styles.modeBadge}>
        <Icon name="book" size={13} />
        {skipped.length > 0 && (
          <>
            {what} <Tag color="warning" style={{ marginInlineEnd: 0 }}>{t("notice.skipped", { count: skipped.length })}</Tag>
          </>
        )}
        <span className={styles.modeHint}>{notice.data.message}</span>
      </div>
    );
  }
  if (notice.type === "memory.skipped") {
    return (
      <div className={styles.modeBadge}>
        <Icon name="warn" size={13} />
        {t("notice.memorySkipped")}
        <span className={styles.modeHint}>{notice.data.message}</span>
      </div>
    );
  }
  if (notice.type === "mcp.tool_skipped") {
    return (
      <div className={styles.modeBadge}>
        <Icon name="plug" size={13} />
        MCP <Tag color="error" style={{ marginInlineEnd: 0 }}>{notice.data.server}</Tag>
        <span className={styles.modeHint}>{notice.data.message}</span>
      </div>
    );
  }
  const used = notice.data.action === "used";
  return (
    <div className={styles.modeBadge}>
      <Icon name="plug" size={13} />
      MCP <Tag color={used ? "warning" : "error"} style={{ marginInlineEnd: 0 }}>{notice.data.tool}</Tag>
      <span className={styles.modeHint}>{mcpDriftText(notice.data.action)}</span>
    </div>
  );
}

function ModeBadge({ mode }: { mode: AgentModeData }) {
  if (mode.source === "plan_approved") {
    return (
      <div className={styles.modeBadge}>
        <Rich>{t.rich("notice.planApproved", { mode: <Tag color="processing" style={{ marginInlineEnd: 0 }}>
          {APPROVAL_MODE_LABEL[mode.effective as ApprovalMode] ?? mode.effective}
        </Tag> })}</Rich>
      </div>
    );
  }
  if (!mode.degraded) {
    return (
      <div className={styles.modeBadge}>
        {t("notice.cliMode")}<Tag style={{ marginInlineEnd: 0 }}>{cliModeLabel(mode.effective)}</Tag>
      </div>
    );
  }
  return (
    <div className={styles.modeBadge}>
      {t("notice.cliMode")}
      <Tag color="warning" style={{ marginInlineEnd: 0 }}>
        {cliModeLabel(mode.requested)} → {cliModeLabel(mode.effective)}
      </Tag>
      <span className={styles.modeHint}>
        {mode.effective
          ? t("notice.cliModeDegraded")
          : t("notice.cliModeUnsupported")}
      </span>
    </div>
  );
}

function SubRun({
  run,
  sub,
  root,
  streaming,
  held = false,
}: {
  run: SubagentRun;
  sub?: RunState;
  root: RunState;
  streaming: boolean;
  held?: boolean;
}) {
  return (
    <SubAgentCard run={run} sub={sub} held={held}>
      {sub && <TurnTimeline turn={run.runId} state={sub} root={root} streaming={streaming} />}
    </SubAgentCard>
  );
}

function DraftSlot({ id, draft, call }: { id: string; draft: TaskDraft; call: ToolCall }) {
  const render = useContext(TaskDraftCard);
  return render ? render(draft) : <Steps id={id} calls={[call]} live={false} />;
}

function TurnTimeline({
  turn,
  state,
  root = state,
  streaming,
}: {
  turn: string;
  state: RunState;
  root?: RunState;
  streaming: boolean;
}) {
  return (
    <>
      {timelineEntries(state, root).map((e): ReactNode => {
        if (e.kind === "steps") return <Steps key={e.key} id={`${turn}/${e.key}`} calls={e.calls} live={streaming} />;
        if (e.kind === "chart") return <ChartCard key={e.key} chart={e.chart} />;
        if (e.kind === "taskNotice") return <TaskNoticeCard key={e.key} notice={e.notice} />;
        if (e.kind === "taskDraft") return <DraftSlot key={e.key} id={`${turn}/${e.key}`} draft={e.draft} call={e.call} />;
        if (e.kind === "orphan") return <SubRun key={e.key} run={e.run} sub={e.sub} root={root} streaming={streaming} />;
        return <LiveItem key={e.key} turn={turn} item={e.item} live={state} root={root} isLast={e.isLast} streaming={streaming} />;
      })}
    </>
  );
}

function AssistantTurnBody({
  message,
  said,
  traceEnabled,
  fallback,
  onSay,
}: {
  message: Message;
  said: Said[];
  traceEnabled: boolean;
  fallback?: RunState;
  onSay?: OnSay;
}) {
  const traceQ = useRunTrace(message.run_id ?? undefined, traceEnabled);
  const state = (traceEnabled ? traceQ.data : undefined) ?? fallback;
  const spoken = said.filter((one) => one.kind === "text");
  if (!state || state.timeline.length === 0) return <SpokenText said={said} />;
  const settled: RunState = { ...state, pendingApprovals: [] };
  const hasText = state.timeline.some((t) => t.kind === "text");
  return (
    <>
      <TurnTimeline turn={message.run_id ?? message.id} state={settled} streaming={false} />
      {!hasText && <SpokenText said={spoken} />}
      {state.status === "failed" && state.error && (
        <Alert
          type="error"
          showIcon
          style={{ marginTop: "var(--s-3)" }}
          message={t("turn.incomplete")}
          description={state.error.message}
        />
      )}
      {state.status === "cancelled" && (
        <Alert type="info" showIcon style={{ marginTop: "var(--s-3)" }} message={t("common.canceled")} />
      )}
      {spoken.length === 0 && endedWithoutAnswer(state) && <NoAnswer onSay={onSay} />}
      <Unmet reason={state.unmet} onSay={onSay} />
    </>
  );
}

function Unmet({ reason, onSay }: { reason: string | undefined; onSay?: OnSay }) {
  if (!reason) return null;
  return (
    <Alert
      type="warning"
      showIcon
      style={{ marginTop: "var(--s-3)" }}
      message={t("turn.unmet")}
      description={reason}
      action={
        onSay && (
          <Button size="small" onClick={() => onSay(t("turn.goOnWith", { reason }))}>
            {t("turn.goOn")}
          </Button>
        )
      }
    />
  );
}

function NoAnswer({ onSay }: { onSay?: OnSay }) {
  return (
    <Alert
      type="warning"
      showIcon
      style={{ marginTop: "var(--s-3)" }}
      message={t("turn.noAnswer")}
      description={t("turn.incompleteHint")}
      action={
        onSay && (
          <Button size="small" onClick={() => onSay(t("chat.continue"))}>
            {t("common.retry")}
          </Button>
        )
      }
    />
  );
}

function UserBubble({ text, refs, children }: { text: string; refs: ChatRef[]; children?: ReactNode }) {
  return (
    <div className={styles.userMsg}>
      {refs.length > 0 && (
        <div className={refStyles.sent}>
          {refs.map((r) => (
            <ReferenceChip key={`${r.system}|${r.item}|${r.quote ?? ""}`} value={r} />
          ))}
        </div>
      )}
      <div className={styles.bubble}>{text}</div>
      {children}
    </div>
  );
}

function UserMessage({
  text,
  refs,
  custom,
  onReuse,
}: {
  text: string;
  refs: ChatRef[];
  custom: ReactNode | undefined;
  onReuse?: (text: string, refs: ChatRef[]) => void;
}) {
  const { message } = App.useApp();
  if (custom === null) return null;
  if (custom !== undefined) return <div className={`${styles.msg} ${styles.msgUser}`}>{custom}</div>;
  return (
    <div className={`${styles.msg} ${styles.msgUser}`}>
      <UserBubble text={text} refs={refs}>
        <div className={styles.userActions}>
          <button
            type="button"
            className={styles.iconBtn}
            title={t("common.copy")}
            aria-label={t("message.copy")}
            onClick={() => void copyText(text).then((ok) => ok && message.success(t("common.copied")))}
          >
            <Icon name="copy" size={14} />
          </button>
          {onReuse && (
            <button type="button" className={styles.iconBtn} title={t("message.editAndResend")} aria-label={t("message.editAndResend")} onClick={() => onReuse(text, refs)}>
              <Icon name="pencil" size={14} />
            </button>
          )}
        </div>
      </UserBubble>
    </div>
  );
}

export function MessageStream({
  messages,
  loading,
  hasMore,
  loadingMore,
  onLoadMore,
  live,
  liveRunId,
  agentName,
  agentAvatarKey,
  agentId,
  reconnecting,
  streamError,
  threadId,
  feedback = false,
  onRegenerate,
  onSay,
  onReuse,
  failureHint,
  renderUserMessage,
  slowStart = false,
  queued,
  asked,
  attached = NOTHING_ATTACHED,
}: Props) {
  const bottomRef = useRef<HTMLDivElement>(null);

  const bodyRef = useRef<HTMLDivElement>(null);
  const stick = useRef(true);
  useEffect(() => {
    const el = bodyRef.current;
    if (!el) return;
    const onScroll = () => {
      stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 160;
    };
    const follow = new MutationObserver(() => {
      if (stick.current) el.scrollTop = el.scrollHeight;
    });
    el.addEventListener("scroll", onScroll, { passive: true });
    follow.observe(el, { childList: true, subtree: true, characterData: true });
    return () => {
      el.removeEventListener("scroll", onScroll);
      follow.disconnect();
    };
  }, []);

  const plan = planConversation(messages, live, liveRunId);
  const { entries, showLive } = plan;
  const cards = byTurn(attached, plan, hasMore);
  const preparing =
    slowStart &&
    live?.status === "running" &&
    !entries.some((e) => e.kind === "assistant") &&
    !live.timeline.some((t) => t.kind !== "mode" && t.kind !== "notice");
  const waiting = live && progressOf(live);
  const progress = waiting && preparing ? { ...waiting, kind: "sandbox" } : waiting;
  const who: Who = { name: agentName, avatarKey: agentAvatarKey, agentId };
  const askedText = asked && textOf(asked.content);
  const justAsked = asked && (
    <UserMessage text={askedText!} refs={refsOf(asked.content)} custom={renderUserMessage?.(asked, askedText!, null)} />
  );
  const runOfUser = renderUserMessage ? startedRuns(entries, showLive, liveRunId) : undefined;

  return (
    <div className={styles.paneBody} ref={bodyRef}>
      {loading && (
        <div style={{ maxWidth: 820, margin: "0 auto", padding: "var(--s-6)" }}>
          <Skeleton active paragraph={{ rows: 4 }} />
        </div>
      )}

      {hasMore && (
        <div style={{ display: "flex", justifyContent: "center", padding: "var(--s-4)" }}>
          <Button size="small" loading={loadingMore} onClick={onLoadMore}>
            {t("stream.loadEarlier")}
          </Button>
        </div>
      )}

      {entries.map((e) =>
        e.kind === "user" ? (
          <Fragment key={e.message.id}>
            <UserMessage
              text={e.text}
              refs={e.refs}
              custom={renderUserMessage?.(e.message, e.text, runOfUser?.get(e.message.id) ?? null)}
              onReuse={onReuse}
            />
            {cards.has(e.message.id) && (
              <div className={styles.msg}>
                <Attached cards={cards.get(e.message.id)} />
              </div>
            )}
          </Fragment>
        ) : (
          <div key={e.message.id} className={styles.msg}>
            <TurnHead {...who}>
              <span className={styles.msgMeta}>{relativeTime(e.message.created_at)}</span>
            </TurnHead>
            <AssistantTurnBody
              message={e.message}
              said={e.said}
              traceEnabled={e.traceEnabled}
              fallback={e.useLiveFallback ? live : undefined}
              onSay={e.canRegenerate ? onSay : undefined}
            />
            <Attached cards={cards.get(e.message.id)} />
            <MessageActions
              threadId={threadId}
              messageId={e.feedbackMessageId}
              text={e.blocks.join("\n\n")}
              feedback={feedback}
              onRegenerate={e.canRegenerate ? onRegenerate : undefined}
            />
          </div>
        ),
      )}

      {!queued && justAsked}

      {showLive && live && (
        <div className={styles.msg}>
          <TurnHead {...who}>
            {reconnecting && (
              <Tag color="warning" style={{ marginInlineEnd: 0 }}>
                {t("stream.reconnecting")}
              </Tag>
            )}
          </TurnHead>

          {live.meta?.unsupported_tools && live.meta.unsupported_tools.length > 0 && (
            <Alert
              type="warning"
              showIcon
              style={{ marginBottom: "var(--s-4)" }}
              message={t("stream.unsupportedTools", { tools: live.meta.unsupported_tools.join(t("common.listSeparator")) })}
            />
          )}

          <TurnTimeline turn={liveRunId ?? ""} state={live} streaming={!isStreamDone(live.status)} />
          <Attached cards={cards.get(LIVE_TURN)} />

          {live.status === "running" &&
            (progress ? (
              <ProgressLine progress={progress} />
            ) : (
              !live.thinking.some((b) => b.active) && <span className={styles.cursor} aria-hidden="true" />
            ))}

          {preparing && (
            <Alert
              type="info"
              showIcon
              style={{ marginTop: "var(--s-3)" }}
              message={t("stream.firstTurn")}
              description={t("stream.firstTurnHint")}
            />
          )}

          {live.status === "suspended" && live.pendingApprovals.length === 0 && (
            <Alert
              type="info"
              showIcon
              style={{ marginTop: "var(--s-3)" }}
              message={t("stream.waitingSubAgents")}
            />
          )}

          {live.status === "failed" && live.error && (
            <Alert
              type="error"
              showIcon
              style={{ marginTop: "var(--s-3)" }}
              message={t("turn.incomplete")}
              description={
                <>
                  {live.error.message}
                  {failureHint && <div style={{ marginTop: 4, color: "var(--fg-3)" }}>{failureHint}</div>}
                </>
              }
              action={
                onSay && (
                  <Button size="small" onClick={() => onSay(t("chat.continue"))}>
                    {t("common.retry")}
                  </Button>
                )
              }
            />
          )}

          {endedWithoutAnswer(live) && <NoAnswer onSay={onSay} />}
          <Unmet reason={live.unmet} onSay={onSay} />

          {live.status === "cancelled" && (
            <Alert type="info" showIcon style={{ marginTop: "var(--s-3)" }} message={t("common.canceled")} />
          )}
        </div>
      )}

      {queued && justAsked}
      {queued && (
        <div className={styles.msg}>
          <TurnHead {...who} />
          <ProgressLine progress={queued} />
        </div>
      )}

      {streamError && (
        <div className={styles.msg}>
          <Alert
            type="error"
            showIcon
            icon={<Icon name="warn" size={16} />}
            message={t("stream.connectFailed")}
            description={errorText(streamError)}
          />
        </div>
      )}

      <div ref={bottomRef} style={{ height: 1 }} />
    </div>
  );
}
