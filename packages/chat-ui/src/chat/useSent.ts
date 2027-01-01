"use client";

import { useCallback, useEffect, useState } from "react";

import type { Message, RunAccepted, Thread } from "../api/types";
import type { Progress } from "../lib/progress";

const NOT_OVER = new Set(["queued", "running"]);
const NOT_SAVED = "sending";

export interface Sent {
  threadId: string;
  content: Message["content"];
  after: string | undefined;
  atMs: number;
  runId?: string;
}

export interface SentState {
  queued: Progress | undefined;
  asked: Message | undefined;
  sending: boolean;
  onSend: (content: Message["content"]) => void;
  onAccepted: (accepted: RunAccepted) => void;
  onFailed: () => void;
}

function isOver(sent: Sent, lastRun: Thread["last_run"] | undefined): boolean {
  return Boolean(sent.runId) && lastRun?.id === sent.runId && !NOT_OVER.has(lastRun!.status);
}

export function queuedOf(
  sent: Sent | undefined,
  lastRun: Thread["last_run"] | undefined,
  liveRunId: string | undefined,
  askedAtMs: number,
): Progress | undefined {
  if (sent) {
    if (!sent.runId) return { kind: "send", sinceMs: sent.atMs };
    return isOver(sent, lastRun) || sent.runId === liveRunId ? undefined : { kind: "queue", sinceMs: sent.atMs };
  }
  if (lastRun?.status !== "queued" || lastRun.id === liveRunId) return undefined;
  return { kind: "queue", sinceMs: askedAtMs };
}

export function askedOf(sent: Sent | undefined, messages: Message[]): Message | undefined {
  if (!sent) return undefined;
  const since = messages.findIndex((m) => m.id === sent.after) + 1;
  if (messages.slice(since).some((m) => m.role === "user")) return undefined;
  return {
    id: NOT_SAVED,
    thread_id: sent.threadId,
    run_id: null,
    role: "user",
    content: sent.content,
    created_at: new Date(sent.atMs).toISOString(),
  };
}

export function useSent(thread: Thread | undefined, threadId: string, messages: Message[], liveRunId: string | undefined): SentState {
  const [kept, setKept] = useState<Sent>();
  const sent = kept?.threadId === threadId ? kept : undefined;
  const asked = askedOf(sent, messages);
  const settled = Boolean(sent?.runId) && !asked && (sent!.runId === liveRunId || isOver(sent!, thread?.last_run));
  useEffect(() => {
    if (settled) setKept(undefined);
  }, [settled]);

  const newest = messages.at(-1)?.id;
  const onSend = useCallback(
    (content: Message["content"]) => setKept({ threadId, content, after: newest, atMs: Date.now() }),
    [threadId, newest],
  );
  const onAccepted = useCallback((accepted: RunAccepted) => setKept((now) => now && { ...now, runId: accepted.run_id }), []);
  const onFailed = useCallback(() => setKept(undefined), []);

  const last = [...messages].reverse().find((m) => m.role === "user");
  return {
    queued: queuedOf(sent, thread?.last_run, liveRunId, last ? Date.parse(last.created_at) : Date.now()),
    asked,
    sending: Boolean(sent) && !sent?.runId,
    onSend,
    onAccepted,
    onFailed,
  };
}
