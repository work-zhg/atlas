import { Pressable, StyleSheet, Text, View } from "react-native";

import { useRunTrace } from "@atlas/chat-ui/src/api/runs";
import type { Message } from "@atlas/chat-ui/src/api/types";
import { chartLabel, chartTitle } from "@atlas/chat-ui/src/lib/chart";
import { awaitsConfirm, orderOf, textOf, timelineEntries, type Said } from "@atlas/chat-ui/src/lib/conversation";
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

function SpokenText({ said }: { said: Said[] }) {
  return said.map((one, i) =>
    one.kind === "input" ? (
      <Interjected key={one.message.id} content={one.message.content} />
    ) : (
      <Markdown key={i} aside={i < said.length - 1}>
        {one.text}
      </Markdown>
    ),
  );
}

function Interjected({ content }: { content: Message["content"] }) {
  return (
    <View style={s.userRow}>
      <Text selectable style={s.bubble}>
        {textOf(content)}
      </Text>
    </View>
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
    case "input": {
      const taken = live.inputs[item.id];
      return taken ? <Interjected content={taken.content as unknown as Message["content"]} /> : null;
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
      const held = streaming && run.status === "running" && awaitsConfirm(run.runId, live, root);
      return <SubAgentCard run={run} subId={subId} sub={subId ? root.subRuns[subId] : undefined} root={root} held={held} />;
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
        <ApprovalCard approval={approval} waiting={waiting} order={orderOf(approval, live, root)} />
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

export function TurnEnd({ state, onSay }: { state: RunState; onSay?: (text: string) => void }) {
  const { unmet } = state;
  if (state.status === "failed" && state.error) {
    return (
      <View style={s.err}>
        <Icon name="alert" size={18} color={C.dangerInk} />
        <Text style={s.errText}>{state.error.message || t("chat.turnIncomplete")}</Text>
      </View>
    );
  }
  if (state.status === "cancelled") return <Text style={s.note}>{t("common.canceled")}</Text>;
  if (unmet) {
    return (
      <View style={[s.err, { backgroundColor: C.warningWeak }]}>
        <Icon name="alert" size={18} color={C.warningInk} />
        <Text style={[s.errText, { color: C.warningInk }]}>{t("chat.unmet", { reason: unmet })}</Text>
        {onSay && (
          <Pressable hitSlop={8} accessibilityRole="button" onPress={() => onSay(t("chat.goOnWith", { reason: unmet }))}>
            <Text style={s.goOn}>{t("chat.goOn")}</Text>
          </Pressable>
        )}
      </View>
    );
  }
  return null;
}

export function AssistantTurnBody({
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
  onSay?: (text: string) => void;
}) {
  const traceQ = useRunTrace(message.run_id ?? undefined, traceEnabled);
  const state = (traceEnabled ? traceQ.data : undefined) ?? fallback;
  if (!state || state.timeline.length === 0) return <SpokenText said={said} />;
  const settled: RunState = { ...state, pendingApprovals: [] };
  const hasText = state.timeline.some((t) => t.kind === "text");
  return (
    <>
      <TurnTimeline state={settled} streaming={false} />
      {!hasText && <SpokenText said={said.filter((one) => one.kind === "text")} />}
      <TurnEnd state={state} onSay={onSay} />
    </>
  );
}

const s = StyleSheet.create({
  userRow: { alignItems: "flex-end", marginTop: 4, marginBottom: 14 },
  bubble: {
    backgroundColor: C.bubble,
    paddingHorizontal: 14,
    paddingVertical: 10,
    borderRadius: 20,
    borderBottomRightRadius: 6,
    maxWidth: "86%",
    fontSize: F.body,
    lineHeight: 23,
    color: C.ink,
  },
  err: { flexDirection: "row", gap: 10, alignItems: "flex-start", backgroundColor: C.dangerWeak, borderRadius: 14, padding: 12, marginBottom: 12 },
  errText: { flex: 1, color: C.dangerInk, fontSize: F.md, lineHeight: 21 },
  goOn: { fontSize: F.md, lineHeight: 21, fontWeight: "600", color: C.primary },
  note: { fontSize: F.sm, color: C.ink3, marginBottom: 12 },
  chart: { flexDirection: "row", gap: 8, alignItems: "center", borderWidth: 1, borderColor: C.line, borderRadius: 14, padding: 12, marginBottom: 12 },
  chartText: { flex: 1, fontSize: F.sm, color: C.ink2 },
});
