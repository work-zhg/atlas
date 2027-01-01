"use client";

import { useCallback, useEffect, useState } from "react";

import type { Message, RunAccepted, Thread } from "../api/types";
import type { Progress } from "../lib/progress";

const NOT_OVER = new Set(["queued", "running"]);

interface Sent {
  threadId: string;
  runId: string;
  atMs: number;
}

export interface Queued {
  queued: Progress | undefined;
  onSent: (accepted: RunAccepted) => void;
}

export function queuedOf(
  sent: Sent | undefined,
  lastRun: Thread["last_run"] | undefined,
  liveRunId: string | undefined,
  askedAtMs: number,
): Progress | undefined {
  if (sent) {
    const over = lastRun?.id === sent.runId && !NOT_OVER.has(lastRun.status);
    return over || sent.runId === liveRunId ? undefined : { kind: "queue", sinceMs: sent.atMs };
  }
  if (lastRun?.status !== "queued" || lastRun.id === liveRunId) return undefined;
  return { kind: "queue", sinceMs: askedAtMs };
}

export function useQueued(thread: Thread | undefined, threadId: string, messages: Message[], liveRunId: string | undefined): Queued {
  const [sent, setSent] = useState<Sent>();
  useEffect(() => {
    if (sent && sent.runId === liveRunId) setSent(undefined);
  }, [sent, liveRunId]);
  const asked = [...messages].reverse().find((m) => m.role === "user");
  const onSent = useCallback(
    (accepted: RunAccepted) => setSent({ threadId, runId: accepted.run_id, atMs: Date.now() }),
    [threadId],
  );
  return {
    queued: queuedOf(
      sent?.threadId === threadId ? sent : undefined,
      thread?.last_run,
      liveRunId,
      asked ? Date.parse(asked.created_at) : Date.now(),
    ),
    onSent,
  };
}
