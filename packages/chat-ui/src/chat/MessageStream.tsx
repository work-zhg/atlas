"use client";

import { copyText, errorText, Icon } from "@atlas/ui";
import type { ChatRef } from "@atlas/web-core";
import { Alert, App, Button, Skeleton, Tag } from "antd";
import { Fragment, useEffect, useRef, type ReactNode } from "react";

import { useRunTrace } from "../api/runs";
import type { Message } from "../api/types";
import { Markdown } from "../components/Markdown";
import { relativeTime } from "../lib/format";
import { endedWithoutAnswer, planConversation, timelineEntries, waitingSince, type ConversationEntry } from "../lib/conversation";
import type { AgentModeData, ApprovalMode } from "../lib/events";
import { byTurn, LIVE_TURN } from "../lib/turns";
import { APPROVAL_MODE_LABEL, cliModeLabel, mcpDriftText } from "../lib/labels";
import {
  isStreamDone,
  type Notice,
  type RunState,
  type SubagentRun,
  type TimelineItem,
} from "../lib/run-reducer";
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
import { ThinkingBlock, ThinkingWait } from "./ThinkingBlock";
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
  onRetry?: () => void;
  onReuse?: (text: string, refs: ChatRef[]) => void;
  failureHint?: ReactNode;
  renderUserMessage?: (message: Message, text: string, runId: string | null) => ReactNode | undefined;
  slowStart?: boolean;
  attached?: AttachedCard[];
}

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

function AssistantText({ blocks }: { blocks: string[] }) {
  if (blocks.length === 0) return null;
  const answer = blocks[blocks.length - 1] ?? "";
  const aside = blocks.slice(0, -1);
  return (
    <>
      {aside.map((t, i) => (
        // eslint-disable-next-line react/no-array-index-key -- 段序即身份，段不会重排
        <Markdown key={i} className={`${styles.prose} ${styles.proseAside}`}>{t}</Markdown>
      ))}
      <Markdown className={styles.prose}>{answer}</Markdown>
    </>
  );
}

function LiveItem({
  item,
  live,
  root,
  isLast,
  streaming,
}: {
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
    case "thinking": {
      const block = live.thinking[item.block];
      return block ? <ThinkingBlock block={block} live={streaming} /> : null;
    }
    case "tool":
      return null;
    case "subagent": {
      const run = live.subagents.find((s) => s.runId === item.runId);
      if (!run) return null;
      const subId = live.subRunOf[run.runId];
      return <SubRun run={run} sub={subId ? root.subRuns[subId] : undefined} root={root} streaming={streaming} />;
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
      return <ApprovalCard approval={approval} waiting={waiting} />;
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

function NoticeRow({ notice }: { notice: Notice }) {
  if (notice.type === "skill.loaded") {
    return (
      <div className={styles.modeBadge}>
        <Icon name="spark" size={13} />
        加载技能 <Tag style={{ marginInlineEnd: 0 }}>{notice.data.slug}</Tag>
        <span className={styles.modeHint}>v{notice.data.version}</span>
      </div>
    );
  }
  if (notice.type === "skill.skipped") {
    return (
      <div className={styles.modeBadge}>
        <Icon name="warn" size={13} />
        技能 <Tag color="error" style={{ marginInlineEnd: 0 }}>{notice.data.slug} v{notice.data.version}</Tag>
        <span className={styles.modeHint}>
          {notice.data.reason === "revoked" ? "已被紧急下架，本轮未装载" : `未装载（${notice.data.reason}）`}
        </span>
      </div>
    );
  }
  if (notice.type === "knowledge.skipped") {
    const [what, skipped] = notice.data.set_ids
      ? ["知识集", notice.data.set_ids]
      : ["知识库", notice.data.dataset_ids ?? []];
    return (
      <div className={styles.modeBadge}>
        <Icon name="book" size={13} />
        {skipped.length > 0 && (
          <>
            {what} <Tag color="warning" style={{ marginInlineEnd: 0 }}>跳过 {skipped.length} 个</Tag>
          </>
        )}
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
        计划已批准，以
        <Tag color="processing" style={{ marginInlineEnd: 0 }}>
          {APPROVAL_MODE_LABEL[mode.effective as ApprovalMode] ?? mode.effective}
        </Tag>
        模式执行
      </div>
    );
  }
  if (!mode.degraded) {
    return (
      <div className={styles.modeBadge}>
        CLI 权限模式：<Tag style={{ marginInlineEnd: 0 }}>{cliModeLabel(mode.effective)}</Tag>
      </div>
    );
  }
  return (
    <div className={styles.modeBadge}>
      CLI 权限模式：
      <Tag color="warning" style={{ marginInlineEnd: 0 }}>
        {cliModeLabel(mode.requested)} → {cliModeLabel(mode.effective)}
      </Tag>
      <span className={styles.modeHint}>
        {mode.effective
          ? "要求的模式未能生效，以实际模式运行"
          : "CLI 不支持权限模式，按它的默认行为运行"}
      </span>
    </div>
  );
}

function SubRun({
  run,
  sub,
  root,
  streaming,
}: {
  run: SubagentRun;
  sub?: RunState;
  root: RunState;
  streaming: boolean;
}) {
  return (
    <SubAgentCard run={run} sub={sub}>
      {sub && <TurnTimeline state={sub} root={root} streaming={streaming} />}
    </SubAgentCard>
  );
}

function TurnTimeline({
  state,
  root = state,
  streaming,
}: {
  state: RunState;
  root?: RunState;
  streaming: boolean;
}) {
  return (
    <>
      {timelineEntries(state, root).map((e): ReactNode => {
        if (e.kind === "steps") return <Steps key={e.key} calls={e.calls} live={streaming} />;
        if (e.kind === "chart") return <ChartCard key={e.key} chart={e.chart} />;
        if (e.kind === "orphan") return <SubRun key={e.key} run={e.run} sub={e.sub} root={root} streaming={streaming} />;
        return <LiveItem key={e.key} item={e.item} live={state} root={root} isLast={e.isLast} streaming={streaming} />;
      })}
    </>
  );
}

function AssistantTurnBody({
  message,
  blocks,
  traceEnabled,
  fallback,
  onRetry,
}: {
  message: Message;
  blocks: string[];
  traceEnabled: boolean;
  fallback?: RunState;
  onRetry?: () => void;
}) {
  const traceQ = useRunTrace(message.run_id ?? undefined, traceEnabled);
  const state = (traceEnabled ? traceQ.data : undefined) ?? fallback;
  if (!state || state.timeline.length === 0) return <AssistantText blocks={blocks} />;
  const settled: RunState = { ...state, pendingApprovals: [] };
  const hasText = state.timeline.some((t) => t.kind === "text");
  return (
    <>
      <TurnTimeline state={settled} streaming={false} />
      {!hasText && <AssistantText blocks={blocks} />}
      {state.status === "failed" && state.error && (
        <Alert
          type="error"
          showIcon
          style={{ marginTop: "var(--s-3)" }}
          message="这一轮没有完成"
          description={state.error.message}
        />
      )}
      {state.status === "cancelled" && (
        <Alert type="info" showIcon style={{ marginTop: "var(--s-3)" }} message="已取消" />
      )}
      {blocks.length === 0 && endedWithoutAnswer(state) && <NoAnswer onRetry={onRetry} />}
    </>
  );
}

function NoAnswer({ onRetry }: { onRetry?: () => void }) {
  return (
    <Alert
      type="warning"
      showIcon
      style={{ marginTop: "var(--s-3)" }}
      message="这一轮做完了，但没有写出回答"
      description="上面的步骤已经执行过。可以让它接着说，或者换一种问法。"
      action={
        onRetry && (
          <Button size="small" onClick={onRetry}>
            重试
          </Button>
        )
      }
    />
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
      <div className={styles.userMsg}>
        {refs.length > 0 && (
          <div className={refStyles.sent}>
            {refs.map((r) => (
              <ReferenceChip key={`${r.system}|${r.item}|${r.quote ?? ""}`} value={r} />
            ))}
          </div>
        )}
        <div className={styles.bubble}>{text}</div>
        <div className={styles.userActions}>
          <button
            type="button"
            className={styles.iconBtn}
            title="复制"
            aria-label="复制这条消息"
            onClick={() => void copyText(text).then((ok) => ok && message.success("已复制"))}
          >
            <Icon name="copy" size={14} />
          </button>
          {onReuse && (
            <button type="button" className={styles.iconBtn} title="改了再发" aria-label="改了再发" onClick={() => onReuse(text, refs)}>
              <Icon name="pencil" size={14} />
            </button>
          )}
        </div>
      </div>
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
  onRetry,
  onReuse,
  failureHint,
  renderUserMessage,
  slowStart = false,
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
            加载更早的消息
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
            <div className={styles.msgHead}>
              <span
                className={styles.agentAvatar}
                style={{ background: avatarBackground(agentAvatarKey, agentId) }}
                aria-hidden="true"
              >
                {avatarLetter(agentName)}
              </span>
              <span className={styles.msgName}>{agentName}</span>
              <span className={styles.msgMeta}>{relativeTime(e.message.created_at)}</span>
            </div>
            <AssistantTurnBody
              message={e.message}
              blocks={e.blocks}
              traceEnabled={e.traceEnabled}
              fallback={e.useLiveFallback ? live : undefined}
              onRetry={e.canRegenerate ? onRetry : undefined}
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

      {showLive && live && (
        <div className={styles.msg}>
          <div className={styles.msgHead}>
            <span
              className={styles.agentAvatar}
              style={{ background: avatarBackground(agentAvatarKey, agentId) }}
              aria-hidden="true"
            >
              {avatarLetter(agentName)}
            </span>
            <span className={styles.msgName}>{agentName}</span>
            {reconnecting && (
              <Tag color="warning" style={{ marginInlineEnd: 0 }}>
                重新连接中…
              </Tag>
            )}
          </div>

          {live.meta?.unsupported_tools && live.meta.unsupported_tools.length > 0 && (
            <Alert
              type="warning"
              showIcon
              style={{ marginBottom: "var(--s-4)" }}
              message={`以下工具本期未接入，本轮不会被调用：${live.meta.unsupported_tools.join("、")}`}
            />
          )}

          <TurnTimeline state={live} streaming={!isStreamDone(live.status)} />
          <Attached cards={cards.get(LIVE_TURN)} />

          {live.status === "running" &&
            (waitingSince(live) !== undefined ? (
              <ThinkingWait sinceMs={waitingSince(live)!} thinkingOff={live.meta?.thinking === "off"} />
            ) : (
              !live.thinking.some((b) => b.active) && <span className={styles.cursor} aria-hidden="true" />
            ))}

          {preparing && (
            <Alert
              type="info"
              showIcon
              style={{ marginTop: "var(--s-3)" }}
              message="第一轮要准备运行环境，通常要一到两分钟"
              description="正在启动命令行工具、读取项目说明。可以先离开，做完会保留在这个对话里；后面几轮会快很多。"
            />
          )}

          {live.status === "suspended" && live.pendingApprovals.length === 0 && (
            <Alert
              type="info"
              showIcon
              style={{ marginTop: "var(--s-3)" }}
              message="正在等待子智能体完成，这一轮还没结束"
            />
          )}

          {live.status === "failed" && live.error && (
            <Alert
              type="error"
              showIcon
              style={{ marginTop: "var(--s-3)" }}
              message="这一轮没有完成"
              description={
                <>
                  {live.error.message}
                  {failureHint && <div style={{ marginTop: 4, color: "var(--fg-3)" }}>{failureHint}</div>}
                </>
              }
              action={
                onRetry && (
                  <Button size="small" onClick={onRetry}>
                    重试
                  </Button>
                )
              }
            />
          )}

          {endedWithoutAnswer(live) && <NoAnswer onRetry={onRetry} />}

          {live.status === "cancelled" && (
            <Alert type="info" showIcon style={{ marginTop: "var(--s-3)" }} message="已取消" />
          )}
        </div>
      )}

      {streamError && (
        <div className={styles.msg}>
          <Alert
            type="error"
            showIcon
            icon={<Icon name="warn" size={16} />}
            message="事件流连接失败"
            description={errorText(streamError)}
          />
        </div>
      )}

      <div ref={bottomRef} style={{ height: 1 }} />
    </div>
  );
}
