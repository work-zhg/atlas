import { StyleSheet, Text, View } from "react-native";

import { useRunTrace } from "@atlas/chat-ui/src/api/runs";
import type { Message } from "@atlas/chat-ui/src/api/types";
import { chartLabel, chartTitle } from "@atlas/chat-ui/src/lib/chart";
import { timelineEntries } from "@atlas/chat-ui/src/lib/conversation";
import type { ChartSnapshot } from "@atlas/chat-ui/src/lib/events";
import type { RunState, TimelineItem } from "@atlas/chat-ui/src/lib/run-reducer";
import { t } from "@/i18n";
import { Markdown } from "@/components/Markdown";
import { Icon } from "@/components/ui";
import { C, F } from "@/theme";
import {
  ApprovalCard,
  CompactionDivider,
  ModeBadge,
  NoticeRow,
  QuestionCard,
  SubAgentCard,
  TakeoverCard,
  TodoCard,
} from "./cards";
import { Steps } from "./Steps";
import { ThinkingBlock } from "./ThinkingBlock";

export function AssistantText({ blocks }: { blocks: string[] }) {
  if (blocks.length === 0) return null;
  return (
    <>
      {blocks.slice(0, -1).map((t, i) => (
        <Markdown key={i} aside>
          {t}
        </Markdown>
      ))}
      <Markdown>{blocks[blocks.length - 1] ?? ""}</Markdown>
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
      return text ? <Markdown aside={!isLast}>{text}</Markdown> : null;
    }
    case "thinking": {
      const block = live.thinking[item.block];
      return block ? <ThinkingBlock block={block} live={streaming} /> : null;
    }
    case "tool":
      return null;
    case "subagent": {
      const run = live.subagents.find((x) => x.runId === item.runId);
      if (!run) return null;
      const subId = live.subRunOf[run.runId];
      return <SubAgentCard run={run} subId={subId} sub={subId ? root.subRuns[subId] : undefined} root={root} />;
    }
    case "approval": {
      const approval = live.approvals.find((a) => a.approvalId === item.approvalId);
      if (!approval) return null;
      const waiting = root.pendingApprovals.some((a) => a.approvalId === item.approvalId);
      if (approval.kind === "takeover") {
        return <TakeoverCard approval={approval} waiting={waiting} settled={live.takeovers[approval.approvalId]} />;
      }
      return approval.kind === "question" ? (
        <QuestionCard approval={approval} waiting={waiting} answered={live.answers[approval.approvalId]} />
      ) : (
        <ApprovalCard approval={approval} waiting={waiting} />
      );
    }
    case "todos":
      return <TodoCard todos={live.todos} />;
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

function ChartRow({ chart }: { chart: ChartSnapshot }) {
  return (
    <View style={s.chart}>
      <Icon name="chart" size={16} color={C.ink3} />
      <Text style={s.chartText} numberOfLines={2}>
        {t("chat.chartNote", { chart: chartLabel(chart), title: chartTitle(chart) })}
      </Text>
    </View>
  );
}

export function TurnTimeline({ state, root = state, streaming }: { state: RunState; root?: RunState; streaming: boolean }) {
  return (
    <>
      {timelineEntries(state, root).map((e) => {
        if (e.kind === "steps") return <Steps key={e.key} calls={e.calls} live={streaming} />;
        if (e.kind === "chart") return <ChartRow key={e.key} chart={e.chart} />;
        if (e.kind === "taskNotice" || e.kind === "taskDraft") return <Steps key={e.key} calls={[e.call]} live={false} />;
        if (e.kind === "orphan") return <SubAgentCard key={e.key} run={e.run} subId={e.run.runId} sub={e.sub} root={root} />;
        return <LiveItem key={e.key} item={e.item} live={state} root={root} isLast={e.isLast} streaming={streaming} />;
      })}
    </>
  );
}

export function TurnEnd({ state }: { state: RunState }) {
  if (state.status === "failed" && state.error) {
    return (
      <View style={s.err}>
        <Icon name="alert" size={18} color={C.dangerInk} />
        <Text style={s.errText}>{state.error.message || t("chat.turnIncomplete")}</Text>
      </View>
    );
  }
  if (state.status === "cancelled") return <Text style={s.note}>{t("common.canceled")}</Text>;
  return null;
}

export function AssistantTurnBody({
  message,
  blocks,
  traceEnabled,
  fallback,
}: {
  message: Message;
  blocks: string[];
  traceEnabled: boolean;
  fallback?: RunState;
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
      <TurnEnd state={state} />
    </>
  );
}

const s = StyleSheet.create({
  err: { flexDirection: "row", gap: 10, alignItems: "flex-start", backgroundColor: C.dangerWeak, borderRadius: 14, padding: 12, marginBottom: 12 },
  errText: { flex: 1, color: C.dangerInk, fontSize: F.md, lineHeight: 21 },
  note: { fontSize: F.sm, color: C.ink3, marginBottom: 12 },
  chart: { flexDirection: "row", gap: 8, alignItems: "center", borderWidth: 1, borderColor: C.line, borderRadius: 14, padding: 12, marginBottom: 12 },
  chartText: { flex: 1, fontSize: F.sm, color: C.ink2 },
});
