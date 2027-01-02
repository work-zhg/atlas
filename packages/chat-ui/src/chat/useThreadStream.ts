"use client";

import { useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";

import { qk } from "../api/keys";
import { useAtlasClient } from "../client";
import { EventType, type AnyTraceEvent } from "../lib/events";
import { applyEvent, initialRunState, resumeCursor, type RunState } from "../lib/run-reducer";
import { streamThreadEvents } from "../lib/sse";

export interface UseThreadStreamOptions {
  threadId: string | undefined;
  onTurnEnd?: (state: RunState) => void;
}

export interface UseThreadStreamResult {
  state: RunState;
  reconnecting: boolean;
  streamError: Error | null;
  reset: () => void;
}

function staleAfter(event: AnyTraceEvent, threadId: string): readonly (readonly string[])[] {
  if (event.depth > 0) return [];
  switch (event.type) {
    case EventType.InputTaken:
      return [qk.threads.inputs(threadId), qk.threads.messages(threadId)];
    case EventType.TitleGenerated:
      return [qk.threads.all];
    default:
      return [];
  }
}

export function useThreadStream({
  threadId,
  onTurnEnd,
}: UseThreadStreamOptions): UseThreadStreamResult {
  const qc = useQueryClient();
  const client = useAtlasClient();
  const [state, setState] = useState<RunState>(initialRunState);
  const [reconnecting, setReconnecting] = useState(false);
  const [streamError, setStreamError] = useState<Error | null>(null);

  const lastSeqRef = useRef(0);
  const stateRef = useRef<RunState>(initialRunState);
  const onTurnEndRef = useRef(onTurnEnd);
  onTurnEndRef.current = onTurnEnd;

  const reset = useCallback(() => {
    lastSeqRef.current = 0;
    stateRef.current = initialRunState;
    setState(initialRunState);
    setStreamError(null);
    setReconnecting(false);
  }, []);

  useEffect(() => {
    if (!threadId) return;

    lastSeqRef.current = 0;
    stateRef.current = initialRunState;
    setState(initialRunState);

    const ctrl = new AbortController();
    setStreamError(null);
    setReconnecting(true);

    void streamThreadEvents({
      client,
      threadId,
      lastSeq: lastSeqRef.current,
      signal: ctrl.signal,
      onOpen: () => setReconnecting(false),
      onDisconnect: () => setReconnecting(true),
      cursor: () => resumeCursor(stateRef.current),
      onEvent: (event) => {
        const next = applyEvent(stateRef.current, event);
        lastSeqRef.current = next.lastSeq;
        stateRef.current = next;
        setState(next);
        for (const key of staleAfter(event, threadId)) void qc.invalidateQueries({ queryKey: key });
      },
      onError: (err) => {
        setReconnecting(false);
        setStreamError(err);
      },
      onTurnEnd: (runId) => {
        void qc.invalidateQueries({ queryKey: qk.runs.detail(runId) });
        void qc.invalidateQueries({ queryKey: qk.threads.messages(threadId) });
        void qc.resetQueries({ queryKey: qk.runs.trace(runId) });
        void qc.invalidateQueries({ queryKey: qk.threads.all });
        onTurnEndRef.current?.(stateRef.current);
      },
    });

    return () => ctrl.abort();
  }, [threadId, qc, client]);

  return { state, reconnecting, streamError, reset };
}
